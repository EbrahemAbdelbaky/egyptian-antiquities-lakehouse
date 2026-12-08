#!/usr/bin/env python3
"""
Eval-Retrieval.py
=================
The Detector test:  "same object, different angle".

For every photo we take it as a QUERY and search all the other photos (the GALLERY).
A search is a HIT if the best matches contain another photo of the SAME OBJECT.
    recall@1  = the very first result is the same object
    recall@5  = the same object is among the first 5 results   (recall@10 likewise)
    MRR       = mean of 1/rank of the first correct result (1.0 = always first)
The "random" columns show what a blind guess would score, so the numbers mean something.

Fairness rules (so the result cannot be inflated):
  * a photo is never matched with itself
  * a photo file (md5) used by SEVERAL different objects is thrown away - it cannot tell objects apart
  * unreadable photos and exact duplicate files inside one object are thrown away
  * only objects with at least 2 usable photos give queries

Run:
    python Eval-Retrieval.py --emb D:\\data\\bronze\\embeddings\\dinov2-base.npz
    python Eval-Retrieval.py --emb D:\\data\\bronze\\embeddings\\clip-b16.npz
Needs: numpy, pandas (no GPU, no torch).
"""
import argparse
import os
import sys
import time

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import numpy as np
import pandas as pd


def l2(a):
    a = a.astype(np.float32)
    return a / np.maximum(np.linalg.norm(a, axis=1, keepdims=True), 1e-12)


def variants(z):
    """name -> matrix of fingerprints (one row per photo, unit length)."""
    out = {}
    if "cls" in z:
        out["cls"] = l2(z["cls"])
        out["mean"] = l2(z["mean"])
        out["cls+mean"] = l2(np.hstack([l2(z["cls"]), l2(z["mean"])]))
    if "emb" in z:
        out["emb"] = l2(z["emb"])
    return out


def usable_mask(meta):
    """True for photos allowed in the test + a dict with the reasons for the others."""
    ok = meta["ok"].astype(int).values == 1
    md5 = meta["md5"].fillna("").astype(str).values
    obj = (meta["museum"].astype(str) + "|" + meta["object_key"].astype(str)).values
    ok &= md5 != ""
    n_obj_per_md5 = pd.Series(obj).groupby(md5).nunique()
    shared = pd.Series(md5).map(n_obj_per_md5).values > 1
    dup_in_obj = pd.Series(list(zip(obj, md5))).duplicated().values
    reasons = dict(total=len(meta), unreadable=int((~ok).sum()), shared_between_objects=int((ok & shared).sum()),
                   duplicate_inside_object=int((ok & ~shared & dup_in_obj).sum()))
    valid = ok & ~shared & ~dup_in_obj
    cnt = pd.Series(obj[valid]).value_counts()
    has_pair = pd.Series(obj).map(cnt).fillna(0).values >= 2
    reasons["usable"] = int(valid.sum())
    reasons["objects_with_2plus_photos"] = int((cnt >= 2).sum())
    return valid, valid & has_pair, obj, reasons


def search(E, obj_id, valid, is_query, chunk=512):
    """Returns a DataFrame with one row per query photo (rank of the first correct result etc.)."""
    V = np.where(valid)[0]                       # gallery = usable photos
    pos_of = {int(r): i for i, r in enumerate(V)}
    Eg, og = E[V], obj_id[V]
    Q = np.where(is_query)[0]
    rows = []
    for s in range(0, len(Q), chunk):
        qr = Q[s:s + chunk]
        qp = np.array([pos_of[int(r)] for r in qr])
        S = Eg[qp] @ Eg.T                        # cosine similarity (unit vectors)
        ar = np.arange(len(qp))
        S[ar, qp] = -np.inf                      # never match a photo with itself
        rel = og[None, :] == og[qp][:, None]
        rel[ar, qp] = False
        best = np.where(rel, S, -np.inf).max(1)  # similarity of the best correct photo
        rank = 1 + (S > best[:, None]).sum(1)    # how many photos beat it (+1)
        top1 = S.argmax(1)
        rows.append(pd.DataFrame(dict(row=qr, n_relevant=rel.sum(1), rank=rank, top1_obj=og[top1],
                                      top1_sim=S[ar, top1], best_correct_sim=best)))
    return pd.concat(rows, ignore_index=True), len(V)


def summarize(q, n_gallery, label):
    out = []
    groups = [("all queries", np.ones(len(q), bool))]
    for k in ["main", "extra"]:
        groups.append(("query is the %s photo" % k, (q["kind"] == k).values))
    for m in sorted(q["museum"].unique()):
        groups.append(("museum: " + m, (q["museum"] == m).values))
    for name, m in groups:
        if m.sum() == 0:
            continue
        r, nr = q["rank"].values[m], q["n_relevant"].values[m]
        rnd = lambda k: float(np.mean(1 - (1 - nr / (n_gallery - 1.0)) ** k))
        out.append(dict(fingerprint=label, group=name, n_queries=int(m.sum()),
                        recall_at_1=float(np.mean(r <= 1)), recall_at_5=float(np.mean(r <= 5)), recall_at_10=float(np.mean(r <= 10)),
                        MRR=float(np.mean(1.0 / r)), random_at_1=rnd(1), random_at_5=rnd(5)))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--emb", required=True, help=".npz written by Embed-Images.py")
    ap.add_argument("--index", default="", help="default: <emb without .npz>_index.csv")
    ap.add_argument("--out", default="", help="default: same folder as --emb")
    ap.add_argument("--key", default="all", help="all | cls | mean | cls+mean | emb")
    ap.add_argument("--chunk", type=int, default=512)
    a = ap.parse_args()
    t0 = time.time()
    base = os.path.splitext(a.emb)[0]
    meta = pd.read_csv(a.index or base + "_index.csv", encoding="utf-8-sig", dtype={"object_key": str, "md5": str})
    z = np.load(a.emb)
    V = variants(z)
    if a.key != "all":
        V = {a.key: V[a.key]}
    assert len(meta) == len(next(iter(V.values()))), "index and embeddings have different lengths"
    out_dir = a.out or os.path.dirname(os.path.abspath(a.emb))
    os.makedirs(out_dir, exist_ok=True)
    tag = os.path.basename(base)

    valid, is_query, obj, why = usable_mask(meta)
    print("photos: %(total)d | usable: %(usable)d | thrown away: unreadable %(unreadable)d, "
          "shared by several objects %(shared_between_objects)d, duplicate inside an object %(duplicate_inside_object)d" % why)
    print("objects with 2+ usable photos: %d | queries: %d\n" % (why["objects_with_2plus_photos"], int(is_query.sum())))
    obj_id = pd.factorize(obj)[0]

    summary, per_query = [], []
    for name, E in V.items():
        q, ng = search(E, obj_id, valid, is_query, a.chunk)
        q["kind"] = meta["kind"].values[q["row"]]
        q["museum"] = meta["museum"].values[q["row"]]
        q["object_key"] = meta["object_key"].values[q["row"]]
        q["correct_at_1"] = q["rank"] == 1
        summary += summarize(q, ng, tag + ":" + name)
        per_query.append(q.assign(fingerprint=name))      # 'row' = line number in the _index.csv (gives the file)
    per_query = pd.concat(per_query, ignore_index=True)
    res = pd.DataFrame(summary)
    show = res.copy()
    for c in ["recall_at_1", "recall_at_5", "recall_at_10", "MRR", "random_at_1", "random_at_5"]:
        show[c] = show[c].map(lambda v: "%.3f" % v)
    pd.set_option("display.width", 200)
    print(show.to_string(index=False))
    res.round(4).to_csv(os.path.join(out_dir, "retrieval_%s_summary.csv" % tag), index=False, encoding="utf-8-sig")
    per_query.round(4).to_csv(os.path.join(out_dir, "retrieval_%s_per_query.csv" % tag), index=False, encoding="utf-8-sig")
    print("\nsaved: retrieval_%s_summary.csv and retrieval_%s_per_query.csv in %s   (%.0f s)" % (tag, tag, out_dir, time.time() - t0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
