r"""add_gemma_index.py - add the photos that are in the Parquet file but not yet in gemma_index.npz (no full rebuild).

  py -3.14 add_gemma_index.py
Appends the new photos at the END of D:\data\gemma_index\gemma_index.npz (the file is replaced in place; the order of the old rows does not change).
"""
import io, os, sys, time
from pathlib import Path

os.environ.setdefault("HF_HOME", r"D:\hf_cache")
import numpy as np
import pyarrow.parquet as pq
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gemma_vision import VisionEncoder

PARQ = r"D:\data\gold_with_images\gold_flat_with_images.parquet"
IDX = Path(r"D:\data\gemma_index\gemma_index.npz")
z = np.load(IDX, allow_pickle=False)
old = {k: z[k] for k in ("card_id", "view_no", "kind", "pre", "post")}
soft = int(z["soft"])
z.close()                                                        # Windows will not replace a file that is still open
have = set(zip(old["card_id"].astype(str), old["view_no"].astype(int)))
pf = pq.ParquetFile(PARQ)
todo = []
for g in range(pf.num_row_groups):
    for r in pf.read_row_group(g, columns=["card_id", "images"]).to_pylist():
        for im in r["images"]:
            if (r["card_id"], int(im["view_no"])) not in have:
                todo.append((r["card_id"], int(im["view_no"]), im["kind"], im["jpeg"]))
print(f"{len(have):,} photos already indexed, {len(todo):,} new", flush=True)
if not todo:
    sys.exit(0)
enc = VisionEncoder(soft_tokens=soft)
pre, post = [], []
t0 = time.time()
for i in range(0, len(todo), 64):
    v = enc.embed([Image.open(io.BytesIO(t[3])).convert("RGB") for t in todo[i:i + 64]], batch=8)
    pre.append(v["pre"]); post.append(v["post"])
    print(f"\r{min(i + 64, len(todo))}/{len(todo)}  {time.time() - t0:.0f} s", end="", flush=True)
print()
new = {"card_id": np.array([t[0] for t in todo]), "view_no": np.array([t[1] for t in todo], dtype=np.int32), "kind": np.array([t[2] for t in todo]),
       "pre": np.concatenate(pre).astype(np.float16), "post": np.concatenate(post).astype(np.float16)}
res = {k: np.concatenate([old[k], new[k]]) for k in old}
tmp = IDX.with_suffix(".tmp.npz")
np.savez(tmp, **res, soft=np.array(soft))
tmp.replace(IDX)
print(f"saved {IDX}: {len(res['card_id']):,} photos")
