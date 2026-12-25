r"""model_server.py - Phase 4: the trained assistant model behind a small local web service.

  py -3.14 model_server.py --adapter D:\gold_app\assistant\data\runs\run1\lora
  py -3.14 model_server.py --adapter ... --port 8770
  py -3.14 model_server.py --adapter ... --backend hf        (without Unsloth: transformers + peft + bitsandbytes)

It loads the base model in 4 bits (about 4-5 GB of the 6 GB card) with the adapter trained in Phase 3, and answers
    GET  /health                                     -> {"ok": true, "adapter": ..., "system_mode": ...}
    POST /generate {"messages": [...], "images": ["<base64 jpeg>", ...]}  -> {"text": "..."}
The messages are the plain-text chat the training examples had (system / user / assistant, "<image>" markers in the first user turn);
they are turned into the processor's format by colab_data.build_messages, the same function that built the training data.
Close the Viewer's GPU work (or run the Viewer with its models on the CPU) while this runs: the graphics card is shared.
"""
import argparse
import base64
import io
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

os.environ.setdefault("HF_HOME", str(Path(__file__).resolve().parent / "hf_cache"))   # the C: drive is nearly full; models are downloaded next to the code, on D:
import colab_data as CD

MAX_NEW = 256
MAX_BODY = 40 * 2 ** 20


def to_chat(messages: list[dict], images: list, system_mode: str = "system", max_side: int = 448) -> list[dict]:
    """plain chat -> the processor's chat. `images` are PIL images in the order of the <image> markers."""
    # a follow-up question comes without the photo (it was sent with the first question only): its "<image>" markers are taken out,
    # so the model answers from the records already chosen with the photo
    n_marks = sum(str(m.get("content", "")).count("<image>") for m in messages)
    if n_marks > len(images):
        keep = len(images)
        fixed = []
        for m in messages:
            c = str(m.get("content", ""))
            while "<image>" in c and n_marks > keep:
                i = c.rfind("<image>")
                c = c[:i] + c[i + len("<image>"):]
                n_marks -= 1
            fixed.append({**m, "content": c})
        messages = fixed
    ex = {"id": "live", "messages": messages, "images": [{"i": i} for i in range(len(images))]}
    return CD.build_messages(ex, lambda im: CD.resize_max_side(images[im["i"]], max_side), system_mode)


def decode_images(b64s: list[str]) -> list:
    from PIL import Image
    out = []
    for s in b64s or []:
        out.append(Image.open(io.BytesIO(base64.b64decode(s))).convert("RGB"))
    return out


class _Base:
    """what both ways of loading the model share: the prompt, the generation and the decoding"""

    adapter = ""
    system_mode = "system"
    max_side = 448

    def _settings(self, adapter: str):
        info = Path(adapter).parent / "run_info.json"
        settings = json.loads(info.read_text(encoding="utf-8")).get("settings", {}) if info.exists() else {}
        self.system_mode = settings.get("SYSTEM_MODE", "system")
        self.max_side = int(settings.get("MAX_SIDE", 448))
        self.adapter = adapter
        self.lock = threading.Lock()

    def generate(self, messages: list[dict], images: list, no_adapter: bool = False) -> str:
        import torch
        chat = to_chat(messages, images, self.system_mode, self.max_side)
        with self.lock:
            try:
                inputs = self.processor.apply_chat_template(chat, add_generation_prompt=True, tokenize=True, return_dict=True,
                                                            return_tensors="pt")
            except Exception:
                text = self.processor.apply_chat_template(chat, add_generation_prompt=True, tokenize=False)
                imgs = [p["image"] for m in chat for p in m["content"] if p["type"] == "image"]
                inputs = self.processor(text=text, images=imgs or None, add_special_tokens=False, return_tensors="pt")
            dev = "cuda" if torch.cuda.is_available() else "cpu"            # not model.device: with the embeddings offloaded to RAM the first weight may sit on the CPU
            inputs = inputs.to(dev, dtype=self.dtype) if self.dtype is not None else inputs.to(dev)
            with torch.inference_mode():
                if no_adapter and hasattr(self.model, "disable_adapter"):     # a question the adapter was not trained for (is this photo Egyptian?): the base model answers it
                    with self.model.disable_adapter():
                        out = self.model.generate(**inputs, max_new_tokens=MAX_NEW, do_sample=False, use_cache=True)
                else:
                    out = self.model.generate(**inputs, max_new_tokens=MAX_NEW, do_sample=False, use_cache=True)
            return self.tok.decode(out[0][inputs["input_ids"].shape[1]:], skip_special_tokens=True).strip()


    def embed(self, images: list, soft_tokens: int = 280) -> dict:
        """the photo fingerprint from THIS model's own vision tower (same steps as gemma_vision.VisionEncoder.embed), so the Viewer does not
        have to load a second copy of Gemma's eyes next to this one: {"pre": [d1 floats per image], "post": [d2 floats per image]}"""
        import copy
        import torch
        if not hasattr(self, "_vis"):
            tower = embed = None
            for name, m in self.model.named_modules():
                if tower is None and name.endswith("vision_tower"):
                    tower = m
                if embed is None and name.endswith("embed_vision"):
                    embed = m
            if tower is None or embed is None:
                raise RuntimeError("this model has no vision_tower / embed_vision")
            self._vis = (tower, embed, {})
        tower, embed, ips = self._vis
        if soft_tokens not in ips:
            ip = copy.deepcopy(self.processor.image_processor)
            ip.max_soft_tokens = int(soft_tokens)
            ips[soft_tokens] = ip
        ip = ips[soft_tokens]
        p0 = next(tower.parameters())
        pre, post = [], []
        with self.lock:
            for im in images:
                feats = ip([im.convert("RGB")], return_tensors="pt")
                pv = feats["pixel_values"].to(p0.device, p0.dtype)
                pos = feats["image_position_ids"].to(p0.device)
                with torch.inference_mode():
                    h = tower(pixel_values=pv, pixel_position_ids=pos).last_hidden_state
                    q = embed(inputs_embeds=h.to(next(embed.parameters()).dtype))
                pre.append(h.float().mean(0).cpu().tolist())
                post.append(q.float().mean(0).cpu().tolist())
        return {"pre": pre, "post": post}


class UnslothGenerator(_Base):
    """the model as it was trained (needs torch + unsloth + a GPU); the fastest way on a laptop card"""

    dtype = None

    def __init__(self, adapter: str):
        from unsloth import FastVisionModel, get_chat_template
        self._settings(adapter)
        self.model, self.processor = FastVisionModel.from_pretrained(adapter, load_in_4bit=True)
        self.processor = get_chat_template(self.processor, "gemma-4")
        self.tok = getattr(self.processor, "tokenizer", self.processor)
        FastVisionModel.for_inference(self.model)


CPU_PARTS = ("embed_tokens_per_layer", "audio_tower", "embed_audio")   # the huge per-layer embedding table and the audio part stay in RAM; everything else goes on the card


def device_map_of(skeleton, cpu_parts=CPU_PARTS) -> dict:
    """module name -> 0 (the graphics card) or "cpu", from an (empty) model: only modules whose name holds one of `cpu_parts` go to RAM"""
    names = [n for n, _ in skeleton.named_modules() if n]

    def holds_cpu(n):
        return any(part in x for x in names if x == n or x.startswith(n + ".") for part in cpu_parts)

    dm = {}

    def walk(prefix, mod):
        for pname, _ in mod.named_parameters(recurse=False):
            dm[f"{prefix}.{pname}" if prefix else pname] = 0
        for cname, child in mod.named_children():
            full = f"{prefix}.{cname}" if prefix else cname
            if any(part in full for part in cpu_parts):
                dm[full] = "cpu"
            elif holds_cpu(full):
                walk(full, child)
            else:
                dm[full] = 0

    walk("", skeleton)
    return dm


def build_device_map(base: str, cpu_parts=CPU_PARTS) -> dict:
    """The language model's per-layer embedding table alone is about 5 GB, more than the card has free, and accelerate's automatic map
    would push every layer after it to the CPU too, so the map is made by hand from the empty model."""
    from accelerate import init_empty_weights
    from transformers import AutoConfig, AutoModelForImageTextToText
    import torch
    # torch.device("meta") makes every weight empty from the start; init_empty_weights alone still builds the 5 GB table in RAM for a moment
    with torch.device("meta"), init_empty_weights():
        skeleton = AutoModelForImageTextToText.from_config(AutoConfig.from_pretrained(base))
    return device_map_of(skeleton, cpu_parts)


class HfGenerator(_Base):
    """the same model without Unsloth: transformers + peft + bitsandbytes (4-bit). The processor is read from the adapter folder, where the
    training notebook saved it together with the chat template used in training, so the prompt is the same. adapter="" = the base model alone."""

    def __init__(self, adapter: str = "", base: str = ""):
        import os
        # 7 Dec, laptop: reading the 5.25 GB per-layer table alone works (diag_table.py), but transformers' threaded loader stopped at it with
        # "deallocated bytearray object has exported buffers" + MemoryError on Python 3.14: load one file at a time, in one thread
        os.environ.setdefault("HF_ENABLE_PARALLEL_LOADING", "false")
        os.environ.setdefault("HF_DEACTIVATE_ASYNC_LOAD", "1")
        import torch
        from transformers import AutoConfig, AutoModelForImageTextToText, AutoProcessor, BitsAndBytesConfig
        _patch_big_tensor_reads()
        self._settings(adapter or str(Path("base-only") / "lora"))
        if adapter:
            cfg = json.loads((Path(adapter) / "adapter_config.json").read_text(encoding="utf-8"))
            base = base or cfg["base_model_name_or_path"]
        base = base or "unsloth/gemma-4-E4B-it-unsloth-bnb-4bit"
        self.base = base
        self.dtype = torch.bfloat16 if torch.cuda.is_available() and torch.cuda.is_bf16_supported() else torch.float32
        has_proc = bool(adapter) and ((Path(adapter) / "tokenizer_config.json").exists() or (Path(adapter) / "processor_config.json").exists())
        self.processor = AutoProcessor.from_pretrained(adapter if has_proc else base)
        self.tok = getattr(self.processor, "tokenizer", self.processor)
        dm = build_device_map(base) if torch.cuda.is_available() else "cpu"
        print(f"device map: {sum(1 for v in dm.values() if v == 0)} parts on the card, {sum(1 for v in dm.values() if v == 'cpu')} in RAM" if isinstance(dm, dict) else "no card: everything on the CPU", flush=True)
        bnb = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=self.dtype, bnb_4bit_use_double_quant=True,
                                 llm_int8_enable_fp32_cpu_offload=True)
        cfg = AutoConfig.from_pretrained(base)
        prequant = getattr(cfg, "quantization_config", None) is not None
        variants = []
        if prequant:
            # the checkpoint is already 4-bit: keep ITS quantization settings (which modules stay unquantized) and only add the switch that
            # lets some modules (the per-layer table) sit in RAM; handing it a fresh BitsAndBytesConfig loses that list
            qc = cfg.quantization_config
            if isinstance(qc, dict):
                cfg.quantization_config = {**qc, "llm_int8_enable_fp32_cpu_offload": True}
            else:
                qc.llm_int8_enable_fp32_cpu_offload = True
            variants.append(("checkpoint settings + RAM offload", {"config": cfg}))
        variants.append(("new 4-bit settings", {"quantization_config": bnb}))
        if prequant:
            variants.append(("checkpoint settings as they are", {"config": AutoConfig.from_pretrained(base)}))
        model, last = None, None
        for label, kw in variants:
            try:
                print(f"loading: {label} ...", flush=True)
                model = AutoModelForImageTextToText.from_pretrained(base, device_map=dm, dtype=self.dtype, **kw)
                print(f"loading: {label} worked", flush=True)
                break
            except Exception as e:
                last = e
                print(f"loading '{label}' failed: {type(e).__name__}: {str(e)[:700]}", flush=True)
                if isinstance(e, (MemoryError, SystemError)):
                    import traceback
                    print("".join(traceback.format_exception(e))[-6000:], flush=True)
                if "1455" in str(e) or "paging file" in str(e).lower():
                    print("HINT: Windows ran out of virtual memory (RAM + paging file). Close Chrome and other big programs, and raise the paging file "
                          "(sysdm.cpl > Advanced > Performance Settings > Advanced > Virtual memory > Change: custom size, initial 30000 MB, maximum 40000 MB; restart).", flush=True)
                torch.cuda.empty_cache()
        if model is None:
            raise last
        for m in model.modules():                                           # the checkpoint's own compute type may be float16, which this model cannot use
            if m.__class__.__name__ == "Linear4bit":
                m.compute_dtype = self.dtype
        print("unquantized layers fixed:", _plain_linears(model, self.dtype), flush=True)
        self._keep_table_in_ram(model, base)
        if adapter:
            from peft import PeftConfig, PeftModel
            pcfg = PeftConfig.from_pretrained(adapter)
            # the vision/audio towers hold Gemma4ClippableLinear modules that peft cannot wrap; this assistant answers from text, so the adapter
            # is attached to the language model only (the towers are left as they are)
            pcfg.exclude_modules = r".*(vision_tower|audio_tower|embed_vision|embed_audio).*"
            # without device_map peft re-plans the placement itself and moved the whole model to the CPU (memory on the card 0.00 GB, 4 minutes
            # per answer): hand it the placement the base model was loaded with
            dmap = getattr(model, "hf_device_map", None)
            dmap = {("base_model.model." + k if k else "base_model.model"): v for k, v in dmap.items()} if dmap else None   # peft wraps the model one level down
            model = PeftModel.from_pretrained(model, adapter, config=pcfg, **({"device_map": dmap} if dmap else {}))
        self.model = model.eval()
        if torch.cuda.is_available():
            print(f"loaded. memory on the card: {torch.cuda.memory_allocated() / 2**30:.2f} GB", flush=True)


    def _keep_table_in_ram(self, model, base):
        import gc
        try:
            print("per-layer table:", _install_cpu_table(model, base, self.dtype), flush=True)
        except Exception as e:
            print(f"WARNING: could not move the per-layer table out of accelerate's hands ({type(e).__name__}: {str(e)[:200]}); it may be slow or run out of memory", flush=True)
        gc.collect()


def _plain_linears(model, dtype) -> str:
    """7 Dec, laptop: text answers worked but a photo failed with 'FP4 quantization state not initialized': the vision layers of the 4-bit
    checkpoint are stored unquantized, yet they were built as 4-bit layers without a quantization state. Such a layer is turned back into a
    plain linear layer holding the stored (bf16) weights. Returns a short count."""
    import torch
    fixed, broken = 0, []
    for name, m in list(model.named_modules()):
        if m.__class__.__name__ != "Linear4bit" or getattr(m.weight, "quant_state", None) is not None:
            continue
        w = m.weight.data
        if w.device.type == "meta" or w.dim() != 2 or not w.is_floating_point():
            broken.append(name)
            continue
        new = torch.nn.Linear(w.shape[1], w.shape[0], bias=m.bias is not None, device=w.device, dtype=dtype)
        with torch.no_grad():
            new.weight.copy_(w.to(dtype))
            if m.bias is not None:
                new.bias.copy_(m.bias.data.to(dtype))
        parent = model
        parts = name.split(".")
        for part in parts[:-1]:
            parent = getattr(parent, part)
        setattr(parent, parts[-1], new)
        fixed += 1
    return f"{fixed} turned into plain layers" + (f"; {len(broken)} left as they are (e.g. {broken[0]})" if broken else "")


def _patch_big_tensor_reads():
    """7 Dec, laptop (Python 3.14, safetensors 0.8.0, transformers 5.24): transformers reads every checkpoint tensor with slice[...], and for the
    5.25 GB per-layer table that one read raises MemoryError, although reading the same table in row chunks works (diag_table.py). So when that
    read fails, the table is read in chunks of rows into one tensor and handed back to transformers' own copy step."""
    try:
        import transformers.core_model_loading as CML
    except Exception:
        return
    orig = getattr(CML, "_materialize_copy", None)
    if orig is None or getattr(orig, "_chunked", False):
        return
    import torch

    def chunked(tensor, *args, **kwargs):
        shape = list(tensor.get_shape()) if hasattr(tensor, "get_shape") else None
        if shape and len(shape) == 2 and shape[0] * shape[1] * 2 > 4 * 2**30:
            # the per-layer table: not read at all here (it would take 5-11 GB of memory); _install_cpu_table maps it from the file afterwards
            print(f"skipped reading a {tuple(shape)} tensor: it is mapped from the file after loading", flush=True)
            return torch.empty(shape, dtype=torch.bfloat16, device="meta")
        try:
            return orig(tensor, *args, **kwargs)
        except MemoryError:
            if not hasattr(tensor, "get_shape"):
                raise
            shape = list(tensor.get_shape())
            first = tensor[0:1]
            out = torch.empty(shape, dtype=first.dtype)
            step = 8192
            for i in range(0, shape[0], step):
                out[i:i + step] = tensor[i:i + step]
            print(f"read a {tuple(shape)} tensor in chunks ({out.numel() * out.element_size() / 2**30:.2f} GB)", flush=True)
            return orig(out, *args, **kwargs)

    chunked._chunked = True
    CML._materialize_copy = chunked


def _install_cpu_table(model, base: str, dtype) -> str:
    """accelerate's own CPU offload copies a module's whole weight to the card for every forward: 5 GB for the per-layer table, which does not fit.
    So the table is taken out of accelerate's hands and replaced by a module that keeps it in RAM and fetches only the rows of the tokens at hand
    (what Unsloth's 'offloading embeddings to RAM' does). Returns a short report."""
    import torch

    class CpuEmbedding(torch.nn.Module):
        def __init__(self, weight, scale):
            super().__init__()
            self.table, self.scale, self.dtype = weight, float(scale), dtype          # a plain tensor attribute: .to("cuda") on the model leaves it in RAM

        def forward(self, ids):
            if isinstance(self.table, MappedTable):
                rows = self.table.rows(ids.to("cpu"))
            else:
                rows = torch.nn.functional.embedding(ids.to("cpu"), self.table)
            return (rows * self.scale).to(device=ids.device, dtype=self.dtype)

    target = next(((n, m) for n, m in model.named_modules() if n.endswith("embed_tokens_per_layer")), None)
    if target is None:
        return "no per-layer table found (nothing to do)"
    name, mod = target
    weight = None
    hook = getattr(mod, "_hf_hook", None)
    try:                                                                  # the copy accelerate already holds in RAM
        wm = getattr(hook, "weights_map", None)
        if wm is not None:
            w = wm["weight"]
            weight = w if w.device.type == "cpu" else None
    except Exception:
        weight = None
    if weight is not None and weight.device.type == "meta":
        weight = None
    if weight is None:                                                    # or map it straight from the checkpoint file (no memory taken)
        from huggingface_hub import hf_hub_download
        key = f"{name}.weight"
        try:
            idx = json.loads(Path(hf_hub_download(base, "model.safetensors.index.json")).read_text(encoding="utf-8"))["weight_map"]
            fname = idx[key]
        except Exception:
            fname = "model.safetensors"
        weight = MappedTable(hf_hub_download(base, fname), key)
    scale = None
    try:
        es = getattr(mod, "embed_scale", None)
        if es is not None and getattr(es, "device", None) is not None and es.device.type != "meta":
            scale = float(es)
    except Exception:
        scale = None
    if scale is None:
        tc = getattr(model.config, "text_config", model.config)
        scale = float(getattr(tc, "hidden_size_per_layer_input", 256)) ** 0.5
    try:
        from accelerate.hooks import remove_hook_from_module
        remove_hook_from_module(mod)
    except Exception:
        pass
    parent = model
    parts = name.split(".")
    for part in parts[:-1]:
        parent = getattr(parent, part)
    if isinstance(weight, MappedTable):
        setattr(parent, parts[-1], CpuEmbedding(weight, scale))
        return f"per-layer table mapped from the file (not loaded): {tuple(weight.shape)}, scale {scale:g}"
    setattr(parent, parts[-1], CpuEmbedding(weight.to(dtype), scale))
    return f"per-layer table kept in RAM: {tuple(weight.shape)}, {weight.numel() * 2 / 2**30:.2f} GB, scale {scale:g}"


class MappedTable:
    """a bf16 matrix inside a .safetensors file, read through a memory map: only the rows asked for are read from disk, so the 5.25 GB table
    takes no memory of its own (Windows keeps the pages it touches in its file cache)"""

    def __init__(self, path, key):
        import struct
        import numpy as np
        with open(path, "rb") as f:
            n = struct.unpack("<Q", f.read(8))[0]
            h = json.loads(f.read(n))
        info = h[key]
        if info["dtype"] != "BF16":
            raise ValueError(f"expected BF16, found {info['dtype']}")
        a, _ = info["data_offsets"]
        self.shape = tuple(info["shape"])
        self.mm = np.memmap(path, dtype=np.uint16, mode="r", offset=8 + n + a, shape=self.shape)

    def rows(self, ids):
        import numpy as np
        import torch
        flat = ids.reshape(-1).numpy()
        got = torch.from_numpy(np.ascontiguousarray(self.mm[flat])).view(torch.bfloat16)
        return got.reshape(*ids.shape, self.shape[1])


def pick_backend(backend: str = "auto") -> str:
    """'unsloth' when it can be imported, else 'hf'; an explicit choice is kept"""
    if backend != "auto":
        return backend
    import importlib.util
    return "unsloth" if importlib.util.find_spec("unsloth") else "hf"


def load_generator(adapter: str, backend: str = "auto", base: str = ""):
    b = pick_backend(backend)
    print(f"backend: {b}", flush=True)
    return UnslothGenerator(adapter) if b == "unsloth" else HfGenerator(adapter, base)


def make_handler(gen):
    class H(BaseHTTPRequestHandler):
        def log_message(self, fmt, *a):
            pass

        def _json(self, obj, code=200):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/health":
                return self._json({"ok": True, "adapter": getattr(gen, "adapter", ""), "system_mode": getattr(gen, "system_mode", "")})
            return self._json({"error": "not found"}, 404)

        def do_POST(self):
            if self.path == "/embed":
                try:
                    n = int(self.headers.get("Content-Length", "0"))
                    if n <= 0 or n > MAX_BODY:
                        return self._json({"error": "empty or too large"}, 400)
                    j = json.loads(self.rfile.read(n))
                    return self._json(gen.embed(decode_images(j.get("images")), int(j.get("soft_tokens", 280))))
                except Exception as e:
                    import traceback
                    traceback.print_exc()
                    return self._json({"error": f"{type(e).__name__}: {e}"}, 500)
            if self.path != "/generate":
                return self._json({"error": "not found"}, 404)
            try:
                n = int(self.headers.get("Content-Length", "0"))
                if n <= 0 or n > MAX_BODY:
                    return self._json({"error": "empty or too large"}, 400)
                j = json.loads(self.rfile.read(n))
                text = gen.generate(j["messages"], decode_images(j.get("images")), bool(j.get("no_adapter")))
                return self._json({"text": text})
            except Exception as e:
                import traceback
                traceback.print_exc()                                       # the full reason, in this window
                return self._json({"error": f"{type(e).__name__}: {e}"}, 500)

    return H


def smoke(gen) -> None:
    """one real generation: does it load, how fast is it, how much memory does it use"""
    import time
    msgs = [{"role": "system", "content": "Answer only from the records. If they do not say, say so."},
            {"role": "user", "content": "RECORDS\n[RECORD met:0]\nMuseum: The Metropolitan Museum of Art\nObject number: 00.0.0\nTitle: Test scarab\nMaterial: Faience\nDate: ca. 1550-1295 BCE\n\nQUESTION\nWhat is it made of, and who made it?"}]
    t = time.time()
    text = gen.generate(msgs, [])
    dt = time.time() - t
    n = len(gen.tok(text)["input_ids"]) if text else 0
    print("\nANSWER:", text)
    print(f"\n{n} tokens in {dt:.1f} s ({n / max(dt, 1e-9):.1f} tokens/s)")
    try:
        import torch
        print(f"peak memory on the card: {torch.cuda.max_memory_allocated() / 2**30:.2f} GB")
    except Exception:
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--adapter", default="", help="the folder 'lora' written by the training notebook (empty = the base model alone, to test the set-up)")
    ap.add_argument("--port", type=int, default=8770)
    ap.add_argument("--backend", default="auto", choices=["auto", "unsloth", "hf"], help="unsloth if it is installed, else transformers + peft + bitsandbytes")
    ap.add_argument("--base", default="", help="the base model (default: the one named in the adapter)")
    ap.add_argument("--smoke", action="store_true", help="after loading, answer one question about a made-up record, print the time and the memory, and stop")
    a = ap.parse_args()
    print("loading the model (first start: the base model is downloaded once, several GB) ...", flush=True)
    gen = load_generator(a.adapter, a.backend if a.adapter else "hf", a.base)
    if a.smoke:
        smoke(gen)
        return
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(gen))
    print(f"model server ready on http://127.0.0.1:{a.port}  (Ctrl+C to stop)", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("stopped")


if __name__ == "__main__":
    main()
