r"""env_check.py - can THIS computer run the trained model? Writes data\runs\env_check.txt and prints it.

  py -3.14 env_check.py

Looks at: Python, the graphics card and its memory, torch / transformers / peft / bitsandbytes / unsloth, free disk and RAM,
and whether the base model is already in the Hugging Face cache. Nothing is downloaded and nothing is trained.
"""
import importlib
import platform
import shutil
import sys
from pathlib import Path

lines = []


def say(s=""):
    print(s, flush=True)
    lines.append(s)


def version(mod):
    try:
        m = importlib.import_module(mod)
        return getattr(m, "__version__", "installed (no version)")
    except Exception as e:
        return f"NOT AVAILABLE ({type(e).__name__}: {str(e)[:90]})"


say(f"python        {sys.version.split()[0]}  ({platform.platform()})")
say(f"executable    {sys.executable}")
for mod in ("numpy", "PIL", "transformers", "tokenizers", "huggingface_hub", "accelerate", "peft", "bitsandbytes"):
    say(f"{mod:<13} {version(mod)}")
try:
    import torch
    say(f"torch         {torch.__version__}   cuda build: {torch.version.cuda}   cuda available: {torch.cuda.is_available()}")
    if torch.cuda.is_available():
        p = torch.cuda.get_device_properties(0)
        free, total = torch.cuda.mem_get_info()
        say(f"gpu           {p.name}   {total / 2**30:.1f} GB total, {free / 2**30:.1f} GB free now   bf16: {torch.cuda.is_bf16_supported()}")
except Exception as e:
    say(f"torch         NOT AVAILABLE ({type(e).__name__}: {str(e)[:90]})")
say("unsloth       (importing: this can take a minute) ...")
say(f"unsloth       {version('unsloth')}")
try:
    import psutil
    vm = psutil.virtual_memory()
    say(f"ram           {vm.total / 2**30:.1f} GB total, {vm.available / 2**30:.1f} GB free")
except Exception:
    say("ram           (psutil not installed: skipped)")
for drive in ("C:\\", "D:\\"):
    try:
        t, u, f = shutil.disk_usage(drive)
        say(f"disk {drive}      {f / 2**30:.0f} GB free of {t / 2**30:.0f} GB")
    except Exception:
        pass
cache = Path.home() / ".cache" / "huggingface" / "hub"
say(f"hf cache      {cache}")
if cache.exists():
    models = sorted(p.name for p in cache.glob("models--*"))
    for m in models:
        say(f"   {m}")
    gem = [m for m in models if "gemma" in m.lower()]
    say("gemma in cache: " + (", ".join(gem) if gem else "NO (the base model will be downloaded on the first start, several GB)"))
else:
    say("   (no cache folder yet)")
out = Path(__file__).parent / "data" / "runs" / "env_check.txt"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text("\n".join(lines) + "\n", encoding="utf-8")
say(f"\nwritten: {out}")
