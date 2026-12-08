#!/usr/bin/env python3
r"""
Merge-Embeddings.py      (Python 3.8+; numpy and pandas only)

Puts the fingerprints of two photo sets into ONE folder, in the layout the Viewer and the training scripts read:
for every model  <model>.npz  +  <model>_index.csv.   Typical use: the Met + Cleveland collection + the Louvre photos.

    py -3.14 D:\gold_app\Merge-Embeddings.py --a D:\data\bronze\embeddings --b D:\data\bronze\embeddings_louvre --out D:\data\bronze\embeddings_all

It only READS --a and --b and writes --out (never changes them).  It stops with a clear message if
  * the two models of one set (DINOv2 and CLIP) do not describe the same photos in the same order
  * the same photo file is in both sets
  * a model is missing in one set
"""
import argparse
import csv
import os
import sys

import numpy as np
import pandas as pd

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

COLUMNS = ["row", "museum", "object_key", "view_no", "kind", "file", "md5", "width", "height", "ok"]


def read_index(path):
    return pd.read_csv(path, encoding="utf-8-sig", dtype=str, keep_default_na=False)


def load(folder, model):
    npz, idx = os.path.join(folder, model + ".npz"), os.path.join(folder, model + "_index.csv")
    if not (os.path.exists(npz) and os.path.exists(idx)):
        raise SystemExit("%s: %s.npz or %s_index.csv is missing." % (folder, model, model))
    ix = read_index(idx)
    z = np.load(npz)
    arrays = {k: z[k] for k in z.files}
    for k, v in arrays.items():
        if len(v) != len(ix):
            raise SystemExit("%s: %s has %d rows in '%s' but its index has %d." % (folder, model, len(v), k, len(ix)))
    return ix, arrays


def main():
    ap = argparse.ArgumentParser(description="Merge two folders of fingerprints (Embed-Images.py output) into one.")
    ap.add_argument("--a", default=r"D:\data\bronze\embeddings", help="first set (kept first): Met + Cleveland")
    ap.add_argument("--b", default=r"D:\data\bronze\embeddings_louvre", help="second set: Louvre")
    ap.add_argument("--out", default=r"D:\data\bronze\embeddings_all")
    ap.add_argument("--models", nargs="*", default=["dinov2-base", "clip-b16"])
    a = ap.parse_args()
    if os.path.abspath(a.out) in (os.path.abspath(a.a), os.path.abspath(a.b)):
        raise SystemExit("--out must be a new folder (the two inputs are never changed).")
    os.makedirs(a.out, exist_ok=True)
    ref = None
    for m in a.models:
        ixa, ara = load(a.a, m)
        ixb, arb = load(a.b, m)
        if set(ara) != set(arb):
            raise SystemExit("%s: the two sets store different arrays (%s vs %s)." % (m, sorted(ara), sorted(arb)))
        if ref is None:
            ref = (ixa["file"].tolist(), ixb["file"].tolist())
        elif ref != (ixa["file"].tolist(), ixb["file"].tolist()):
            raise SystemExit("%s does not describe the same photos in the same order as %s (check that the same --jobs were used for every model)." % (m, a.models[0]))
        both = set(ixa["file"]) & set(ixb["file"])
        if both:
            raise SystemExit("%d photo files are in both sets (for example %s). Remove them from one set first." % (len(both), sorted(both)[0]))
        ix = pd.concat([ixa, ixb], ignore_index=True)
        ix["row"] = np.arange(len(ix)).astype(str)
        cols = [c for c in COLUMNS if c in ix.columns] + [c for c in ix.columns if c not in COLUMNS]
        np.savez(os.path.join(a.out, m + ".npz"), **{k: np.concatenate([ara[k], arb[k]]) for k in ara})
        with open(os.path.join(a.out, m + "_index.csv"), "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, quoting=csv.QUOTE_ALL)
            w.writerow(cols)
            w.writerows(ix[cols].values.tolist())
        by = ix["museum"].value_counts().to_dict()
        print("%-12s %6d photos = %d + %d   %s" % (m, len(ix), len(ixa), len(ixb), by))
    print("Wrote %s" % a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
