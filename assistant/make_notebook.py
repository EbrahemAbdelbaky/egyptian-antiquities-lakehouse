"""make_notebook.py - Phase 3: writes colab_train.ipynb, the notebook you open in Google Colab to fine-tune and test the model.

  py -3.14 make_notebook.py            -> colab_train.ipynb (next to this file)

The notebook is generated from the cells below so that what you run is exactly what is in this file (and in the notes).
Settings are in ONE cell at the top. Run the cells top to bottom; every long step saves to Google Drive and can be re-run.
"""
import json
from pathlib import Path

CELLS = []


def md(text):
    CELLS.append(("markdown", text))


def code(text):
    CELLS.append(("code", text))


def gcode(text, roles):
    """a code cell that does its work only when ROLE (settings cell) is one of `roles`; its first line must be a comment"""
    lines = text.rstrip("\n").split("\n")
    body = "\n".join(("    " + l) if l.strip() else l for l in lines[1:])
    code(f'{lines[0]}\nif ROLE in {tuple(roles)!r}:\n{body}\nelse:\n    print("skipped here: ROLE =", ROLE)\n')


md("""# Egyptian museum assistant - fine-tuning (Phase 3) and testing

**Model:** Gemma 4 E4B (text + photos), QLoRA with Unsloth. **Data:** the examples from step 1.10 (records are inside every question).

Before you start: Runtime > Change runtime type > **GPU** (T4 is enough; an L4 / A100 is faster). Upload `colab_pack.zip` to Google Drive
(folder `egypt_assistant`). Then run the cells **in order**. Cell 4 holds a 2-step smoke test: if it fails, nothing long has been wasted.

**One laptop or two?** `ROLE = "both"` (cell 2) does everything in this notebook, one after the other. With two laptops (or two people) open the same
notebook on both: on the first set `ROLE = "train"` (training + the fine-tuned model's answers), on the second set `ROLE = "zeroshot"`
(only the plain model's answers, no training). They run at the same time and write different files into the same Drive folder.

What each part is for:
1. install + settings, 2. unpack the data, 3. load the model, 4. prepare the data (and the 2-step smoke test),
5. the real training (saves a checkpoint to Drive every 50 steps; stops by itself at the time limit),
6. answers of the fine-tuned model on validation + test subsets, 7. answers of the plain model (the zero-shot baseline) for comparison.
The answer files (`preds_*.jsonl`) go to Drive; you score them on your computer with `evaluate.py`.""")

code("""# 1. install (about 2-4 minutes). If Colab says "restart runtime", restart it and run this cell again.
!pip install -q unsloth unsloth_zoo
import torch, transformers, importlib.metadata as md
print("torch", torch.__version__, "| transformers", transformers.__version__, "| unsloth", md.version("unsloth"))
print("GPU:", torch.cuda.get_device_name(0), round(torch.cuda.get_device_properties(0).total_memory / 1e9, 1), "GB")
""")

code("""# 2. SETTINGS - the only cell you may need to change
PACK_ZIP = "/content/drive/MyDrive/egypt_assistant/colab_pack.zip"
OUT_DIR  = "/content/drive/MyDrive/egypt_assistant/run1"     # checkpoints, adapter, answers are saved here
MODEL    = "unsloth/gemma-4-E4B-it"
ROLE     = "both"      # "both" = everything here | "train" = training + fine-tuned answers | "zeroshot" = only the plain model's answers (second laptop)
TRAIN_N  = 2000        # how many training examples (the pack is shuffled, so the first N are a fair sample). Free T4: 2000 in ~2-3 h; A100: use 12000
EPOCHS   = 1
BATCH, GRAD_ACC = 1, 8  # effective batch 8
LR       = 2e-4
LORA_R   = 32
MAX_LEN  = 3072        # longest example in tokens (longer ones are dropped, never cut)
MAX_SIDE = 448         # photo size (must be <= the size in the pack)
TIME_BUDGET_MIN = 180  # training stops and saves after this many minutes (free Colab sessions end after a few hours; paid ones later)
EVAL_N_VAL, EVAL_N_TEST = 100, 300   # how many validation / test questions to answer (first N of a fixed shuffle). A100: 300 / 1000
MAX_NEW = 320          # longest answer in tokens
SEED = 7
SMOKE_STEPS = 2
""")

code("""# 3. unpack the data from Drive, load the model
from google.colab import drive
drive.mount("/content/drive")
import os, sys, json, time, zipfile, math, random, contextlib
os.makedirs(OUT_DIR, exist_ok=True)
PACK = "/content/pack"
if not os.path.exists(PACK + "/pack_manifest.json"):
    with zipfile.ZipFile(PACK_ZIP) as z:
        z.extractall(PACK)
sys.path.insert(0, PACK)
import colab_data as CD
MANIFEST = json.load(open(PACK + "/pack_manifest.json"))
print(MANIFEST)

from unsloth import FastVisionModel
model, processor = FastVisionModel.from_pretrained(MODEL, load_in_4bit=True, use_gradient_checkpointing="unsloth")
model = FastVisionModel.get_peft_model(
    model, finetune_vision_layers=False, finetune_language_layers=True, finetune_attention_modules=True,
    finetune_mlp_modules=True, r=LORA_R, lora_alpha=LORA_R, lora_dropout=0, bias="none",
    random_state=SEED, target_modules="all-linear")
try:
    from unsloth import get_chat_template
except ImportError:
    from unsloth.chat_templates import get_chat_template
processor = get_chat_template(processor, "gemma-4")
tok = getattr(processor, "tokenizer", processor)

# does the chat template keep a system turn? if not, the system text is put at the top of the first user turn
probe = [{"role": "system", "content": [{"type": "text", "text": "SYSMARK123"}]},
         {"role": "user", "content": [{"type": "text", "text": "hi"}]}]
try:
    SYSTEM_MODE = "system" if "SYSMARK123" in processor.apply_chat_template(probe, tokenize=False, add_generation_prompt=True) else "prepend"
except Exception as e:
    print("system role not accepted:", repr(e)[:120]); SYSTEM_MODE = "prepend"
print("system mode:", SYSTEM_MODE)
""")

gcode("""# 4. the training data (photos are loaded and resized here; examples that are too long are dropped, never cut)
train_ex = CD.load_jsonl(PACK + "/train.jsonl")[:TRAIN_N]
lens, keep = [], []
for ex in train_ex:
    try:
        text = processor.apply_chat_template(CD.build_messages(ex, None, SYSTEM_MODE), tokenize=False)
        n = len(tok(text, add_special_tokens=False)["input_ids"]) + 300 * len(ex["images"])   # 300 = room for one photo
    except Exception as e:   # the template could not render a photo placeholder: estimate from the characters
        n = int(sum(len(m["content"]) for m in ex["messages"]) / 3.2) + 300 * len(ex["images"])
    lens.append(n)
    if n <= MAX_LEN - 50:
        keep.append(ex)
lens_sorted = sorted(lens)
print(f"examples {len(train_ex)}  kept {len(keep)}  tokens: median {lens_sorted[len(lens)//2]}  90% {lens_sorted[int(len(lens)*0.9)]}  max {lens_sorted[-1]}")
train_items = [CD.training_item(ex, PACK, SYSTEM_MODE, MAX_SIDE) for ex in keep]
print("photo examples:", sum(1 for ex in keep if ex["images"]), "of", len(keep))

from trl import SFTTrainer, SFTConfig
from unsloth import is_bf16_supported
from unsloth.trainer import UnslothVisionDataCollator
from unsloth.chat_templates import train_on_responses_only
from transformers import TrainerCallback

class TimeBudget(TrainerCallback):
    def __init__(self, minutes):
        self.t0, self.limit = time.time(), minutes * 60
    def on_step_end(self, args, state, control, **kw):
        if time.time() - self.t0 > self.limit:
            print("time budget reached: saving and stopping")
            control.should_save = True
            control.should_training_stop = True
        return control

class PrintLoss(TrainerCallback):
    # prints every logged loss as plain text (a Kaggle Commit run does not show the training table) and stops at once on nan
    def __init__(self):
        self.t0 = time.time()
    def on_log(self, args, state, control, logs=None, **kw):
        if logs and "loss" in logs:
            loss, el = logs["loss"], time.time() - self.t0
            eta = el / max(state.global_step, 1) * (state.max_steps - state.global_step)
            print(f"[train] step {state.global_step}/{state.max_steps}  loss {loss:.4f}  elapsed {el / 60:.1f} min  eta {eta / 60:.1f} min", flush=True)
            if not math.isfinite(loss):
                control.should_training_stop = True
                raise RuntimeError("the loss is nan/inf: stopped on purpose, do not wait for the rest")

def make_trainer(items, max_steps, out_dir, save_steps, callbacks=None):
    FastVisionModel.for_training(model)
    cfg = SFTConfig(
        per_device_train_batch_size=BATCH, gradient_accumulation_steps=GRAD_ACC, max_grad_norm=0.3, warmup_ratio=0.03,
        max_steps=max_steps, learning_rate=LR, fp16=not is_bf16_supported(), bf16=is_bf16_supported(), logging_steps=5,
        optim="adamw_8bit", weight_decay=0.01, lr_scheduler_type="cosine", seed=SEED, output_dir=out_dir, report_to="none",
        save_strategy="steps", save_steps=save_steps, save_total_limit=2,
        remove_unused_columns=False, dataset_text_field="", dataset_kwargs={"skip_prepare_dataset": True}, max_length=MAX_LEN)
    tr = SFTTrainer(model=model, train_dataset=items, processing_class=tok,
                    data_collator=UnslothVisionDataCollator(model, processor), args=cfg, callbacks=callbacks or [])
    return train_on_responses_only(tr, instruction_part="<|turn>user\\n", response_part="<|turn>model\\n")

# smoke test: 2 optimizer steps on 16 examples. If this fails, fix it before the long run.
t0 = time.time()
smoke = make_trainer(train_items[:SMOKE_STEPS * GRAD_ACC], SMOKE_STEPS, "/content/smoke", 10**6)
smoke.train()
print(f"smoke test ok: {SMOKE_STEPS} steps in {time.time() - t0:.0f} s  (one step = {GRAD_ACC} examples)")
print("loss history:", [round(h["loss"], 3) for h in smoke.state.log_history if "loss" in h])
print("(a loss of 10-15 at the start is normal for this model; 'nan' on a T4 means stop here and tell Claude)")
""", ('train', 'both'))

gcode("""# 5. the real training (resumes from the last checkpoint in Drive if the session was cut)
steps = math.ceil(len(train_items) * EPOCHS / (BATCH * GRAD_ACC))
ckdir = OUT_DIR + "/checkpoints"
trainer = make_trainer(train_items, steps, ckdir, 50, callbacks=[TimeBudget(TIME_BUDGET_MIN), PrintLoss()])
last = None
if os.path.isdir(ckdir):
    cks = sorted([d for d in os.listdir(ckdir) if d.startswith("checkpoint-")], key=lambda d: int(d.split("-")[1]))
    last = os.path.join(ckdir, cks[-1]) if cks else None
print("planned steps:", steps, "| resuming from:", last)
t0 = time.time()
trainer.train(resume_from_checkpoint=last)
print(f"training finished in {(time.time() - t0) / 60:.0f} min")
model.save_pretrained(OUT_DIR + "/lora")
processor.save_pretrained(OUT_DIR + "/lora")
json.dump({"model": MODEL, "settings": {k: globals()[k] for k in ["TRAIN_N", "EPOCHS", "BATCH", "GRAD_ACC", "LR", "LORA_R", "MAX_LEN", "MAX_SIDE", "SEED", "SYSTEM_MODE"]},
           "pack": MANIFEST, "steps_planned": steps, "log_history": trainer.state.log_history,
           "versions": {"torch": torch.__version__, "transformers": transformers.__version__}},
          open(OUT_DIR + "/run_info.json", "w"), indent=1)
print("adapter saved to", OUT_DIR + "/lora")
""", ('train', 'both'))

code("""# 6. answering questions (the same function serves the fine-tuned model and the plain one)
def encode(messages):
    try:
        return processor.apply_chat_template(messages, add_generation_prompt=True, tokenize=True, return_dict=True,
                                             return_tensors="pt").to("cuda")
    except Exception:
        text = processor.apply_chat_template(messages, add_generation_prompt=True, tokenize=False)
        imgs = [p["image"] for m in messages for p in m["content"] if p["type"] == "image"]
        return processor(text=text, images=imgs or None, add_special_tokens=False, return_tensors="pt").to("cuda")

def answer_split(name, split, n, adapter):
    path = f"{OUT_DIR}/preds_{name}_{split}.jsonl"
    done = {json.loads(l)["id"] for l in open(path, encoding="utf-8")} if os.path.exists(path) else set()
    exs = CD.load_jsonl(f"{PACK}/{split}.jsonl")[:n]
    FastVisionModel.for_inference(model)
    ctx = contextlib.nullcontext() if adapter else model.disable_adapter()
    t0 = time.time()
    with ctx, open(path, "a", encoding="utf-8") as f:
        for i, ex in enumerate(exs):
            if ex["id"] in done:
                continue
            msgs, ref = CD.generation_item(ex, PACK, SYSTEM_MODE, MAX_SIDE)
            inputs = encode(msgs)
            with torch.no_grad():
                out = model.generate(**inputs, max_new_tokens=MAX_NEW, do_sample=False, use_cache=True)
            ans = tok.decode(out[0][inputs["input_ids"].shape[1]:], skip_special_tokens=True).strip()
            f.write(json.dumps({"id": ex["id"], "answer": ans}, ensure_ascii=False) + "\\n")
            f.flush()
            if i % 25 == 0:
                print(f"[{name} {split}] {i}/{len(exs)}  {time.time() - t0:.0f}s  | {ex['type']}: {ans[:110]!r}")
    print(f"{name} {split}: {len(exs)} answers in {path}")

# a first look at 5 answers (the first call can take a minute while the model compiles)
if ROLE in ("train", "both"):
    answer_split("peek_finetuned", "validation", 5, True)
    print(open(f"{OUT_DIR}/preds_peek_finetuned_validation.jsonl").read())
else:
    answer_split("peek_zeroshot", "validation", 3, False)
    print(open(f"{OUT_DIR}/preds_peek_zeroshot_validation.jsonl").read())
""")

gcode("""# 6b. answers of the FINE-TUNED model: test first (the most important), then validation. Re-run this cell after a cut: it continues.
answer_split("finetuned", "test", EVAL_N_TEST, True)
answer_split("finetuned", "validation", EVAL_N_VAL, True)
""", ('train', 'both'))

gcode("""# 7. answers of the PLAIN model (adapter switched off) = the zero-shot baseline, same questions, same settings
answer_split("zeroshot", "test", EVAL_N_TEST, False)
answer_split("zeroshot", "validation", EVAL_N_VAL, False)
print("done. Files in", OUT_DIR, ":", sorted(os.listdir(OUT_DIR)))
""", ('zeroshot', 'both'))

md("""## After the notebook
Download `preds_finetuned_test.jsonl`, `preds_zeroshot_test.jsonl` (and the validation ones) and `run_info.json` from the Drive folder into
`D:\\gold_app\\assistant\\data\\runs\\run1\\`, then on your computer:

    py -3.14 evaluate.py --predictions data\\runs\\run1\\preds_finetuned_test.jsonl --split test --name gemma4-e4b-qlora

The score report shows the hallucination rate, the share of questions answered correctly per type, and how it handled edge cases.""")


KAGGLE_INTRO = """# Egyptian museum assistant - fine-tuning (Phase 3) and testing  [Kaggle version]

**Model:** Gemma 4 E4B (text + photos), QLoRA with Unsloth. **Data:** the examples from step 1.10 (records are inside every question).

Before you start (once): on kaggle.com make a **private Dataset** from `colab_pack.zip` (Create > New Dataset > upload the zip; Kaggle unpacks it itself).
Then import this notebook (Create > New Notebook > File > Import Notebook) and in the right-hand **Settings**: Accelerator = **GPU T4 x2**, Internet = **On**
(needs a phone-verified account), and **Add Input** = your dataset. Only one of the two GPUs is used (that is how Unsloth works).

How to run: first run cells 1-4 by hand (cell 4 holds a 2-step smoke test, so nothing long is wasted if something is wrong). Then **Save Version > Save & Run All (Commit)**:
it runs the whole notebook in the background, you can close the browser. Everything written to `/kaggle/working` (adapter, answers `preds_*.jsonl`, `run_info.json`)
is in the **Output** tab of the saved version when it finishes.

`ROLE = "both"` (cell 2) does everything; the other values are for splitting the work between two notebooks."""

KAGGLE_END = """## After the notebook
Open the saved version > **Output** and download `preds_finetuned_test.jsonl`, `preds_zeroshot_test.jsonl` (and the validation ones) and `run_info.json` into
`D:\\gold_app\\assistant\\data\\runs\\run1\\`, then on your computer:

    py -3.14 evaluate.py --predictions data\\runs\\run1\\preds_finetuned_test.jsonl --split test --name gemma4-e4b-qlora --final

The score report shows the hallucination rate, the share of questions answered correctly per type, and how it handled edge cases."""


def _sub(text: str, old: str, new: str) -> str:
    assert old in text, "kaggle transform: text not found: " + old[:60]
    return text.replace(old, new, 1)


def to_kaggle(cells):
    out = []
    for kind, text in cells:
        if kind == "markdown" and text.startswith("# Egyptian museum assistant"):
            text = KAGGLE_INTRO
        elif kind == "markdown" and text.startswith("## After the notebook"):
            text = KAGGLE_END
        elif kind == "code" and text.startswith("# 1. install"):
            text = _sub(text, "!pip install", 'import os\nos.environ["CUDA_VISIBLE_DEVICES"] = "0"   # Kaggle gives two T4; Unsloth uses one\n!pip install')
        elif kind == "code" and text.startswith("# 2. SETTINGS"):
            text = _sub(text, 'PACK_ZIP = "/content/drive/MyDrive/egypt_assistant/colab_pack.zip"\n', "")
            text = _sub(text, 'OUT_DIR  = "/content/drive/MyDrive/egypt_assistant/run1"     # checkpoints, adapter, answers are saved here',
                        'OUT_DIR  = "/kaggle/working/run1"     # checkpoints, adapter, answers: they appear in the Output tab')
            text = text.replace("Free T4: 2000 in ~2-3 h", "Kaggle T4: 2000 in ~2-3 h")
        elif kind == "code" and "/content/smoke" in text:
            text = text.replace("/content/smoke", "/kaggle/working/smoke")
        elif kind == "code" and text.startswith("# 3. unpack"):
            text = _sub(text, "# 3. unpack the data from Drive, load the model", "# 3. find the data (the Kaggle dataset you added), load the model")
            text = _sub(text, """from google.colab import drive
drive.mount("/content/drive")
import os, sys, json, time, zipfile, math, random, contextlib
os.makedirs(OUT_DIR, exist_ok=True)
PACK = "/content/pack"
if not os.path.exists(PACK + "/pack_manifest.json"):
    with zipfile.ZipFile(PACK_ZIP) as z:
        z.extractall(PACK)
sys.path.insert(0, PACK)""", """import os, sys, json, time, zipfile, math, random, contextlib, glob
os.makedirs(OUT_DIR, exist_ok=True)
found = glob.glob("/kaggle/input/**/pack_manifest.json", recursive=True)   # Kaggle unpacks an uploaded zip by itself
if found:
    PACK = os.path.dirname(found[0])
else:
    PACK = "/kaggle/working/pack"
    zips = glob.glob("/kaggle/input/**/colab_pack.zip", recursive=True)
    assert zips, "add your colab_pack dataset to this notebook (Add Input in the right-hand panel)"
    with zipfile.ZipFile(zips[0]) as z:
        z.extractall(PACK)
sys.path.insert(0, PACK)""")
        out.append((kind, text))
    return out


def build(platform: str = "colab") -> dict:
    cells = []
    for kind, text in (to_kaggle(CELLS) if platform == "kaggle" else CELLS):
        lines = text.rstrip("\n").split("\n")
        src = [l + "\n" for l in lines[:-1]] + [lines[-1]]
        if kind == "markdown":
            cells.append({"cell_type": "markdown", "metadata": {}, "source": src})
        else:
            cells.append({"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": src})
    meta = {"kernelspec": {"display_name": "Python 3", "name": "python3"}, "language_info": {"name": "python"}}
    if platform == "kaggle":
        meta["kaggle"] = {"accelerator": "nvidiaTeslaT4", "isInternetEnabled": True, "language": "python", "sourceType": "notebook"}
    else:
        meta.update({"accelerator": "GPU", "colab": {"provenance": [], "gpuType": "T4"}})
    return {"cells": cells, "metadata": meta, "nbformat": 4, "nbformat_minor": 5}


def main():
    here = Path(__file__).parent
    for platform, name in (("colab", "colab_train.ipynb"), ("kaggle", "kaggle_train.ipynb")):
        out = here / name
        out.write_text(json.dumps(build(platform), indent=1, ensure_ascii=False), encoding="utf-8", newline="\n")
        print("wrote", out, f"({len(CELLS)} cells)")


if __name__ == "__main__":
    main()
