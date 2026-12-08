r"""diag_table.py - why does the local model stop loading at weight 754 of 2076? (a 1-minute check, changes nothing)

  py -3.14 diag_table.py

Reads only the downloaded checkpoint in D:\hf_cache. It finds the biggest tensors, then tries three ways of reading the per-layer
embedding table: a few rows, the whole table in chunks, and the whole table at once (what transformers does). Prints what worked.
"""
import json
import os
import struct
import sys
import time
from pathlib import Path

BASE = "unsloth/gemma-4-E4B-it-unsloth-bnb-4bit"


def header(path):
    with open(path, "rb") as f:
        n = struct.unpack("<Q", f.read(8))[0]
        h = json.loads(f.read(n))
    h.pop("__metadata__", None)
    return h, 8 + n


def main():
    from huggingface_hub import snapshot_download
    snap = Path(snapshot_download(BASE, local_files_only=True))
    print("snapshot:", snap)
    shards = sorted(snap.glob("*.safetensors"))
    big = []
    for s in shards:
        h, _ = header(s)
        for k, v in h.items():
            a, b = v["data_offsets"]
            big.append((b - a, k, s.name, v["dtype"], v["shape"]))
    big.sort(reverse=True)
    print("biggest tensors:")
    for size, k, s, dt, sh in big[:6]:
        print(f"  {size / 2**30:6.2f} GB  {dt:5s} {sh}  {k}  ({s})")
    key = next((k for _, k, *_ in big if k.endswith("embed_tokens_per_layer.weight")), None)
    if key is None:
        print("no per-layer table in the checkpoint")
        return 0
    size, _, sname, dt, shape = next(x for x in big if x[1] == key)
    path = snap / sname
    print(f"\ntable: {key} {shape} {dt} {size / 2**30:.2f} GB in {sname}")

    import torch
    from safetensors import safe_open
    with safe_open(str(path), framework="pt", device="cpu") as f:
        t = time.time()
        rows = f.get_slice(key)[0:1000]
        print(f"1) 1000 rows: OK {tuple(rows.shape)} {rows.dtype} in {time.time() - t:.1f}s")
        t = time.time()
        try:
            out = torch.empty(shape, dtype=rows.dtype)
            step = 16384
            for i in range(0, shape[0], step):
                out[i:i + step] = f.get_slice(key)[i:i + step]
            print(f"2) whole table in chunks: OK in {time.time() - t:.1f}s")
            del out
        except Exception as e:
            print(f"2) whole table in chunks: FAILED {type(e).__name__}: {str(e)[:300]}")
        t = time.time()
        try:
            whole = f.get_tensor(key)
            print(f"3) whole table at once: OK {tuple(whole.shape)} in {time.time() - t:.1f}s")
            del whole
        except BaseException as e:
            print(f"3) whole table at once: FAILED {type(e).__name__}: {str(e)[:300]}")
    import safetensors
    import transformers
    print(f"\npython {sys.version.split()[0]} | torch {torch.__version__} | transformers {transformers.__version__} | safetensors {safetensors.__version__}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
