r"""fetch_base.py - download the base model once, to D:, while the training runs on Kaggle.

  py -3.14 fetch_base.py
  py -3.14 fetch_base.py --repo unsloth/gemma-4-E4B-it-unsloth-bnb-4bit

The files go to D:\gold_app\assistant\hf_cache (the C: drive is nearly full). Safe to stop with Ctrl+C and start again: it continues.
"""
import argparse
import os
import time
from pathlib import Path

os.environ.setdefault("HF_HOME", str(Path(__file__).resolve().parent / "hf_cache"))
CANDIDATES = ["unsloth/gemma-4-E4B-it-unsloth-bnb-4bit", "unsloth/gemma-4-e4b-it-unsloth-bnb-4bit"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default="")
    a = ap.parse_args(argv)
    from huggingface_hub import HfApi, snapshot_download
    api, last = HfApi(), None
    for repo in ([a.repo] if a.repo else CANDIDATES):
        try:
            info = api.model_info(repo, files_metadata=True)
        except Exception as e:
            last = e
            print(f"{repo}: not found ({type(e).__name__})")
            continue
        total = sum((f.size or 0) for f in info.siblings)
        print(f"{repo}: {len(info.siblings)} files, {total / 2**30:.1f} GB. Downloading to {os.environ['HF_HOME']} ...", flush=True)
        t = time.time()
        path = snapshot_download(repo)
        print(f"done in {(time.time() - t) / 60:.1f} min: {path}")
        return 0
    print("Could not find the model on the Hub:", last)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
