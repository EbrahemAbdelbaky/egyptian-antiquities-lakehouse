r"""gemma_vision.py - Gemma's own eyes as a photo fingerprint (replaces DINOv2 / CLIP in the assistant).

Gemma 4 reads a photo with a vision tower (the "eyes") and a small projection into the language model's space. This file loads ONLY those
two parts from the base checkpoint (not the language model, not the 5 GB per-layer table), so it starts in seconds, fits any card and also
runs on the CPU. The fingerprint of a photo is the average of the soft tokens the model sees:
    pre   = average of the vision tower's output           (what the eyes see)
    post  = average of the projected tokens                 (what the language model receives)
The vision tower is NOT touched by the LoRA adapter (it was attached to the language model only), so the fingerprint is the same
with or without the adapter.

  py -3.14 gemma_vision.py --probe                 loads the eyes, embeds 6 photos from the Parquet file, prints shapes, time and a sanity check
  py -3.14 gemma_vision.py --probe --soft 140      same with fewer soft tokens (faster, coarser)

Library use:
  enc = VisionEncoder()                            # base model found in HF_HOME (D:\hf_cache)
  vecs = enc.embed([PIL.Image, ...])               # {"pre": (n, d1) float32, "post": (n, d2) float32}, one row per image
"""
import argparse
import glob
import io
import json
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("HF_HOME", r"D:\hf_cache")
BASE_REPO = "unsloth/gemma-4-E4B-it-unsloth-bnb-4bit"
SKIP_SUFFIXES = (".absmax", ".quant_map", ".nested_absmax", ".nested_quant_map")   # bitsandbytes bookkeeping next to a quantized weight


def find_base(repo: str = BASE_REPO) -> str:
    """the folder of the downloaded base model (the newest snapshot) inside HF_HOME, without touching the internet"""
    hub = Path(os.environ["HF_HOME"]) / "hub" / ("models--" + repo.replace("/", "--")) / "snapshots"
    snaps = sorted(hub.glob("*"), key=lambda p: p.stat().st_mtime, reverse=True)
    snaps = [s for s in snaps if (s / "config.json").exists()]
    if not snaps:
        raise FileNotFoundError(f"base model not found under {hub}. Set HF_HOME to the folder that holds 'hub' (now {os.environ['HF_HOME']}).")
    return str(snaps[0])


class VisionEncoder:
    def __init__(self, base: str = "", soft_tokens: int = 280, device: str = "", dtype: str = ""):
        import torch
        from transformers import AutoConfig, AutoModel, AutoProcessor
        from transformers.models.gemma4.modeling_gemma4 import Gemma4MultimodalEmbedder
        from safetensors import safe_open

        self.base = base or find_base()
        self.torch = torch
        cfg = AutoConfig.from_pretrained(self.base)
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        if dtype:
            self.dtype = getattr(torch, dtype)
        elif self.device == "cuda":
            self.dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float32
        else:
            self.dtype = torch.float32
        self.proc = AutoProcessor.from_pretrained(self.base)
        self.ip = self.proc.image_processor
        self.ip.max_soft_tokens = int(soft_tokens)
        self.soft_tokens = int(soft_tokens)

        self.tower = AutoModel.from_config(cfg.vision_config)
        self.embed_vision = Gemma4MultimodalEmbedder(cfg.vision_config, cfg.text_config)

        # read only the weights of the two parts from the checkpoint files
        sd_tower, sd_embed, skipped, quantized = {}, {}, 0, 0
        files = sorted(glob.glob(os.path.join(self.base, "*.safetensors")))
        if not files:
            raise FileNotFoundError(f"no .safetensors files in {self.base}")
        for f in files:
            with safe_open(f, framework="pt", device="cpu") as sf:
                for k in sf.keys():
                    if "vision_tower." in k:
                        name, target = k.split("vision_tower.", 1)[1], sd_tower
                    elif "embed_vision." in k:
                        name, target = k.split("embed_vision.", 1)[1], sd_embed
                    else:
                        continue
                    if name.endswith(SKIP_SUFFIXES) or ".quant_state" in name:
                        skipped += 1
                        quantized += 1
                        continue
                    target[name] = sf.get_tensor(k)
        if not sd_tower:
            raise RuntimeError("no 'vision_tower.' weights found in the checkpoint (is this the right model folder?)")
        m1 = self.tower.load_state_dict(sd_tower, strict=False)
        m2 = self.embed_vision.load_state_dict(sd_embed, strict=False)
        self.load_report = {
            "tower_tensors": len(sd_tower), "embed_tensors": len(sd_embed), "bnb_bookkeeping_skipped": skipped,
            "missing_tower": list(m1.missing_keys), "unexpected_tower": list(m1.unexpected_keys),
            "missing_embed": list(m2.missing_keys), "unexpected_embed": list(m2.unexpected_keys),
        }
        bad = [k for k in m1.missing_keys if not k.endswith(("input_min", "input_max", "output_min", "output_max"))] + list(m2.missing_keys)
        if bad:
            raise RuntimeError(f"the vision weights do not match the model: {len(bad)} missing, e.g. {bad[:5]}. "
                               f"(quantized-looking tensors skipped: {quantized}) Run --probe and send me the output.")
        self.tower = self.tower.to(self.device, self.dtype).eval()
        self.embed_vision = self.embed_vision.to(self.device, self.dtype).eval()

    def embed(self, images: list, batch: int = 8) -> dict:
        """images: PIL images (any size). Returns {"pre": (n, d1), "post": (n, d2)} float32, L2-normalisation NOT applied."""
        torch = self.torch
        pre, post = [], []
        i = 0
        while i < len(images):
            part = [im.convert("RGB") for im in images[i:i + batch]]
            try:
                feats = self.ip(part, return_tensors="pt")
                pv = feats["pixel_values"].to(self.device, self.dtype)
                pos = feats["image_position_ids"].to(self.device)
                counts = [int(x) for x in feats["num_soft_tokens_per_image"]]
                with torch.inference_mode():
                    h = self.tower(pixel_values=pv, pixel_position_ids=pos).last_hidden_state      # (all valid soft tokens, d1), images in order
                    p = self.embed_vision(inputs_embeds=h)                                           # (all valid soft tokens, d2)
                if h.shape[0] != sum(counts):
                    raise RuntimeError(f"{h.shape[0]} soft tokens came out but the processor announced {sum(counts)}")
                for a, b in zip(h.float().split(counts), p.float().split(counts)):
                    pre.append(a.mean(0).cpu().numpy())
                    post.append(b.mean(0).cpu().numpy())
                i += len(part)
            except torch.cuda.OutOfMemoryError:
                torch.cuda.empty_cache()
                if batch == 1:
                    raise
                batch = max(1, batch // 2)
                print(f"out of graphics memory: batch is now {batch}", flush=True)
        import numpy as np
        return {"pre": np.stack(pre).astype("float32"), "post": np.stack(post).astype("float32")}


def _probe(a):
    import numpy as np
    import pyarrow.parquet as pq
    from PIL import Image

    t = time.time()
    enc = VisionEncoder(soft_tokens=a.soft)
    print(f"loaded in {time.time() - t:.1f} s on {enc.device} ({enc.dtype}); base: {enc.base}")
    print("load report:", json.dumps({k: (v if not isinstance(v, list) else v[:6]) for k, v in enc.load_report.items()}, indent=1))
    pf = pq.ParquetFile(a.parquet)
    imgs, ids = [], []
    for g in range(pf.num_row_groups):
        for r in pf.read_row_group(g, columns=["card_id", "images"]).to_pylist():
            if r["images"]:
                imgs.append(Image.open(io.BytesIO(r["images"][0]["jpeg"])).convert("RGB"))
                ids.append(r["card_id"])
            if len(imgs) >= 6:
                break
        if len(imgs) >= 6:
            break
    t = time.time()
    v = enc.embed(imgs)
    dt = time.time() - t
    print(f"6 photos in {dt:.2f} s; pre {v['pre'].shape}, post {v['post'].shape}")
    for k in ("pre", "post"):
        x = v[k] / np.linalg.norm(v[k], axis=1, keepdims=True)
        sim = x @ x.T
        print(k, "cosine matrix (rows = the 6 photos):")
        print(np.round(sim, 2))
        # the same photo shrunk to half size should stay very close to itself, a different object should be less close
        small = enc.embed([im.resize((max(32, im.width // 2), max(32, im.height // 2))) for im in imgs])[k]
        small = small / np.linalg.norm(small, axis=1, keepdims=True)
        print(k, "same photo at half size, cosine with itself:", np.round((x * small).sum(1), 3))
    print("ids:", ids)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--soft", type=int, default=280, choices=[70, 140, 280, 560, 1120])
    ap.add_argument("--parquet", default=r"D:\data\gold_with_images\gold_flat_with_images.parquet")
    a = ap.parse_args()
    if a.probe:
        _probe(a)
    else:
        ap.print_help()
