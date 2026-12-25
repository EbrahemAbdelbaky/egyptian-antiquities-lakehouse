r"""build_gemma_index.py - the photo index made with Gemma's own vision tower (no DINOv2, no CLIP).

Reads the photos from the one-file dataset (gold_flat_with_images.parquet), gives every photo a fingerprint with gemma_vision.VisionEncoder,
and saves them in D:\data\gemma_index. It can be stopped (Ctrl+C) and started again: finished parts are kept.

  py -3.14 build_gemma_index.py --limit 200          quick trial (200 photos), writes to D:\data\gemma_index_test
  py -3.14 build_gemma_index.py                      everything (80,807 photos)
Options: --soft 280 (soft tokens per photo: 70/140/280/560/1120), --batch 8, --part 2000 (photos per saved part)

Output  D:\data\gemma_index\gemma_index.npz:
  card_id (n,), view_no (n,), kind (n,), pre (n, d1) float16, post (n, d2) float16     one row per photo, same order as the Parquet file
"""
import argparse
import io
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("HF_HOME", r"D:\hf_cache")
import numpy as np
import pyarrow.parquet as pq
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gemma_vision import VisionEncoder

ap = argparse.ArgumentParser()
ap.add_argument("--parquet", default=r"D:\data\gold_with_images\gold_flat_with_images.parquet")
ap.add_argument("--out", default="")
ap.add_argument("--soft", type=int, default=280, choices=[70, 140, 280, 560, 1120])
ap.add_argument("--batch", type=int, default=8)
ap.add_argument("--part", type=int, default=2000)
ap.add_argument("--limit", type=int, default=0, help="only the first N photos (trial)")
a = ap.parse_args()
out = Path(a.out or (r"D:\data\gemma_index_test" if a.limit else r"D:\data\gemma_index"))
(out / "parts").mkdir(parents=True, exist_ok=True)

pf = pq.ParquetFile(a.parquet)


def photos():
    """(card_id, view_no, kind, jpeg bytes) for every photo, in file order"""
    for g in range(pf.num_row_groups):
        for r in pf.read_row_group(g, columns=["card_id", "images"]).to_pylist():
            for im in r["images"]:
                yield r["card_id"], im["view_no"], im["kind"], im["jpeg"]


# how many photos in total
total = sum(int(sum(pf.read_row_group(g, columns=["n_images"]).column("n_images").to_pylist())) for g in range(pf.num_row_groups))
if a.limit:
    total = min(total, a.limit)
print(f"{total:,} photos to index -> {out}", flush=True)

t0 = time.time()
enc = VisionEncoder(soft_tokens=a.soft)
print(f"vision tower loaded on {enc.device} in {time.time() - t0:.1f} s", flush=True)
meta = {"soft": a.soft, "dtype": str(enc.dtype)}

n_parts = (total + a.part - 1) // a.part
buf, part_no, done = [], 0, 0
t1 = time.time()


def flush():
    global buf, part_no
    if not buf:
        return
    f = out / "parts" / f"part_{part_no:05d}.npz"
    ids = [b[0] for b in buf]
    vn = np.array([b[1] for b in buf], dtype=np.int32)
    kd = [b[2] for b in buf]
    if not f.exists():
        imgs = [Image.open(io.BytesIO(b[3])).convert("RGB") for b in buf]
        pre, post = [], []
        for i in range(0, len(imgs), 256):                       # one bounded step at a time, so memory stays small
            v = enc.embed(imgs[i:i + 256], batch=a.batch)
            pre.append(v["pre"]); post.append(v["post"])
        np.savez(f, card_id=np.array(ids), view_no=vn, kind=np.array(kd),
                 pre=np.concatenate(pre).astype(np.float16), post=np.concatenate(post).astype(np.float16))
    buf = []
    part_no += 1


for k, ph in enumerate(photos()):
    if a.limit and k >= a.limit:
        break
    buf.append(ph)
    done += 1
    if len(buf) >= a.part:
        flush()
        el = time.time() - t1
        print(f"\r{done:,}/{total:,} photos  part {part_no}/{n_parts}  {el / 60:.1f} min  (about {el / max(done, 1) * (total - done) / 60:.0f} min left)", end="", flush=True)
flush()
print()

# join the parts
parts = sorted((out / "parts").glob("part_*.npz"))
cols = {k: [] for k in ("card_id", "view_no", "kind", "pre", "post")}
for f in parts:
    z = np.load(f, allow_pickle=False)
    for k in cols:
        cols[k].append(z[k])
res = {k: np.concatenate(v) for k, v in cols.items()}
assert len(res["card_id"]) == total, f"{len(res['card_id'])} rows saved but {total} photos expected (delete the folder parts and run again)"
np.savez(out / "gemma_index.npz", **res, soft=np.array(a.soft))
print(f"saved {out / 'gemma_index.npz'}: {len(res['card_id']):,} photos, pre {res['pre'].shape}, post {res['post'].shape}, {(time.time() - t0) / 60:.1f} min")
