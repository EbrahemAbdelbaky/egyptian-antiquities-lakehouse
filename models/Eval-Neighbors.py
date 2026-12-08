#!/usr/bin/env python3
"""
Eval-Neighbors.py
=================
STEP 6 of the image model:  do the NEAREST PHOTOS of an object tell us something about it?

Every object gets ONE fingerprint = the average of the fingerprints of its usable photos
(DINOv2-base, cls+mean, from Embed-Images.py).  Then, for an object, we look at the most similar OTHER objects.

  A. SITE FROM PHOTOS ALONE   gallery = train objects (acquired before 1927, site known)
                              query   = test objects  (acquired from 1927)  - the same time split as the site model
                              the k nearest train objects vote for a site (k = 10 fixed in advance; the table of other k values is only a sensitivity check)
  B. SAME OBJECTS, SITE MODEL the tabular site model's predictions on exactly the same test objects (test_predictions.csv)
  C. BOTH TOGETHER (exploratory) a small grid of weights, shown as it is - the weight is NOT tuned on test
  D. DO NEIGHBOURS AGREE?     for every object with photos: does its nearest other object share the period / the type?
  E. HOW SURE?                accuracy of A by the strength of the neighbours' vote (like the confidence table of the site model)
  Also saves the 5 nearest objects of every object (object_neighbors_top5.csv) - the evidence list for the viewer / Tutor.

Run (PowerShell):
    python Eval-Neighbors.py --ml <ml_dataset.csv> --flat <gold_flat_artifact.csv>
Needs: numpy, pandas (no GPU).  It only READS; it writes only into --out.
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

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import Tutor                                                        # the Louvre's French object types are put into English here too (same word list)


# --------------------------------------------------------------------------- small helpers
def l2(a):
    a = a.astype(np.float32)
    return a / np.maximum(np.linalg.norm(a, axis=1, keepdims=True), 1e-12)


def fingerprints(z, variant):
    if variant == "cls+mean":
        return l2(np.hstack([l2(z["cls"]), l2(z["mean"])]))
    return l2(z[variant])


def usable_photos(meta):
    """A photo is usable if it was read and its file (md5) is not shared by several objects (same rule as Eval-Retrieval)."""
    obj = (meta["museum"].astype(str) + "|" + meta["object_key"].astype(str)).values
    md5 = meta["md5"].fillna("").astype(str).values
    ok = (meta["ok"].astype(int).values == 1) & (md5 != "")
    n_obj = pd.Series(obj).groupby(md5).nunique()
    shared = pd.Series(md5).map(n_obj).values > 1
    return ok & ~shared, obj


def object_table(E, obj, valid, flat):
    """One row per object: fingerprint, number of photos, Gold keys."""
    idx = np.where(valid)[0]
    codes, names = pd.factorize(pd.Series(obj[idx]))
    O = np.zeros((len(names), E.shape[1]), np.float32)
    np.add.at(O, codes, E[idx])
    t = pd.DataFrame({"obj": np.asarray(names, dtype=object), "n_photos": np.bincount(codes)})
    t[["museum", "object_key"]] = t["obj"].str.split("|", n=1, expand=True)
    t = t.merge(flat, left_on=["museum", "object_key"], right_on=["museum", "source_key"], how="left")
    return l2(O), t


def macro_f1(y, p):
    labels = sorted(set(y) | set(p))
    y, p = np.asarray(y), np.asarray(p)
    f = []
    for c in labels:
        tp, fp, fn = np.sum((y == c) & (p == c)), np.sum((y != c) & (p == c)), np.sum((y == c) & (p != c))
        f.append(0.0 if tp == 0 else 2.0 * tp / (2.0 * tp + fp + fn))
    return float(np.mean(f))


def top3_acc(y_idx, P):
    top = np.argsort(-P, axis=1)[:, :3]
    return float(np.mean([y_idx[i] in top[i] for i in range(len(y_idx))]))


def knn_proba(S, y_gallery, n_cls, k):
    """S = similarities (queries x gallery). The k nearest gallery objects vote, each with its similarity as weight."""
    k = min(k, S.shape[1])
    top = np.argsort(-S, axis=1)[:, :k]
    rows = np.arange(S.shape[0])
    P = np.zeros((S.shape[0], n_cls))
    for j in range(k):
        np.add.at(P, (rows, y_gallery[top[:, j]]), S[rows, top[:, j]])
    return P / np.maximum(P.sum(1, keepdims=True), 1e-12)


# --------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--emb", default=r"D:\data\bronze\embeddings\dinov2-base.npz")
    ap.add_argument("--variant", default="cls+mean", choices=["cls+mean", "cls", "mean"])
    ap.add_argument("--index", default="", help="default: <emb without .npz>_index.csv")
    ap.add_argument("--ml", required=True, help="ml_dataset.csv (Gold)")
    ap.add_argument("--flat", required=True, help="gold_flat_artifact.csv (Gold)")
    ap.add_argument("--k", type=int, default=10, help="how many nearest objects vote (default 10, fixed in advance)")
    ap.add_argument("--site-preds", default=r"D:\gold_app\site_model_output\test_predictions.csv")
    ap.add_argument("--out", default=r"D:\gold_app\image_model_output")
    a = ap.parse_args()
    t0 = time.time()
    os.makedirs(a.out, exist_ok=True)

    # ---- 1. fingerprints per object, joined to the Gold tables
    base = os.path.splitext(a.emb)[0]
    meta = pd.read_csv(a.index or base + "_index.csv", encoding="utf-8-sig", dtype={"object_key": str, "md5": str})
    E = fingerprints(np.load(a.emb), a.variant)
    assert len(meta) == len(E), "index and embeddings have different lengths"
    flat = pd.read_csv(a.flat, encoding="utf-8-sig", dtype=str,
                       usecols=["artifact_key", "source_key", "museum_name", "era_name", "object_type"])
    flat["museum"] = flat["museum_name"].str.lower()
    flat = flat.drop(columns=["museum_name"]).rename(columns={"era_name": "era", "object_type": "type"})
    flat["type"] = Tutor.louvre_english(flat["type"], flat["museum"])[0].values
    valid, obj = usable_photos(meta)
    O, tab = object_table(E, obj, valid, flat)
    ml = pd.read_csv(a.ml, encoding="utf-8-sig", dtype=str,
                     usecols=["artifact_key", "target_site", "split_by_acquisition", "accession_year"])
    tab = tab.merge(ml, on="artifact_key", how="left")
    print("photos %d | usable %d | objects with a usable photo %d | matched to Gold %d | in ml_dataset %d\n"
          % (len(meta), valid.sum(), len(tab), tab["artifact_key"].notna().sum(), tab["target_site"].notna().sum()))

    # ---- A. site from photos alone
    known = tab["target_site"].notna().values
    sites = sorted(tab.loc[known, "target_site"].unique())
    si = {s: i for i, s in enumerate(sites)}
    y = np.array([si.get(s, -1) for s in tab["target_site"].fillna("")])
    tab["is_train"] = known & (tab["split_by_acquisition"] == "train").values
    tab["is_test"] = known & (tab["split_by_acquisition"] == "test").values
    gi, qi = np.where(tab["is_train"].values)[0], np.where(tab["is_test"].values)[0]
    k = a.k
    print("A. SITE FROM PHOTOS ALONE   gallery: %d train objects | queries: %d test objects | k = %d" % (len(gi), len(qi), k))
    S = O[qi] @ O[gi].T
    Pk = knn_proba(S, y[gi], len(sites), k)
    yt = y[qi]
    pred_k = Pk.argmax(1)
    sens = {kk: float(np.mean(knn_proba(S, y[gi], len(sites), kk).argmax(1) == yt)) for kk in [1, 3, 5, 10, 20, 40]}
    print("   sensitivity to k (accuracy on test, NOT used to choose k): " + ", ".join("k=%d: %.3f" % kv for kv in sens.items()))
    other = si.get("Other", -1)

    # ---- B. the site model on the same objects
    tp = pd.read_csv(a.site_preds, encoding="utf-8-sig", dtype=str).set_index("artifact_key")
    keys = tab["artifact_key"].values[qi]
    Pt = np.zeros_like(Pk)
    have = np.zeros(len(qi), bool)
    for c, key in enumerate(keys):
        if key in tp.index:
            r = tp.loc[key]
            have[c] = True
            for n in (1, 2, 3):
                Pt[c, si[r["site_%d" % n]]] = float(r["prob_%d" % n])
    print("   test objects found in the site model's predictions: %d of %d" % (have.sum(), len(qi)))
    qi, yt, Pk, Pt, S = qi[have], yt[have], Pk[have], Pt[have], S[have]
    pred_k, pred_t = Pk.argmax(1), Pt.argmax(1)
    names = np.array(sites)
    res = [
        ("always 'Other'", float(np.mean(yt == other)), macro_f1(names[yt], np.full(len(yt), "Other")), float("nan")),
        ("images only (k nearest objects)", float(np.mean(pred_k == yt)), macro_f1(names[yt], names[pred_k]), top3_acc(yt, Pk)),
        ("site model (tabular)", float(np.mean(pred_t == yt)), macro_f1(names[yt], names[pred_t]), top3_acc(yt, Pt)),
    ]
    summ = pd.DataFrame(res, columns=["method", "accuracy", "macro_F1", "top3_accuracy"]).round(3)
    print("\nB. SAME %d TEST OBJECTS" % len(yt))
    print(summ.to_string(index=False))
    summ.to_csv(os.path.join(a.out, "neighbors_summary.csv"), index=False, encoding="utf-8-sig")

    per = pd.DataFrame([dict(site=s, n_test=int((yt == i).sum()),
                             recall_site_model=float(np.mean(pred_t[yt == i] == i)),
                             recall_images=float(np.mean(pred_k[yt == i] == i)))
                        for i, s in enumerate(sites) if (yt == i).any()]).round(3)
    per.to_csv(os.path.join(a.out, "neighbors_per_site.csv"), index=False, encoding="utf-8-sig")
    print("\n   per site (recall):")
    print(per.to_string(index=False))

    # ---- C. both together (exploratory)
    p1 = Pt.max(1)
    bands = [("all", np.ones(len(yt), bool)), ("site model sure (>=0.7)", p1 >= 0.7),
             ("medium (0.5-0.7)", (p1 >= 0.5) & (p1 < 0.7)), ("unsure (<0.5)", p1 < 0.5)]
    rows = []
    for w in [1.0, 0.9, 0.8, 0.7, 0.6, 0.5]:
        F = w * Pt + (1 - w) * Pk
        pf = F.argmax(1)
        for bn, m in bands:
            rows.append(dict(weight_of_site_model=w, group=bn, n=int(m.sum()), accuracy=float(np.mean(pf[m] == yt[m]))))
    fus = pd.DataFrame(rows).round(3)
    fus.to_csv(os.path.join(a.out, "neighbors_fusion.csv"), index=False, encoding="utf-8-sig")
    print("\nC. BOTH TOGETHER (exploratory: the site model gives only its top-3 probabilities; weights are a grid, NOT tuned)")
    print(fus.pivot(index="group", columns="weight_of_site_model", values="accuracy").reindex([b[0] for b in bands]).to_string())

    # ---- E. how sure
    conf = Pk.max(1)
    rows = []
    for t in [0.0, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8]:
        m = conf >= t
        rows.append(dict(min_vote_share=t, objects=int(m.sum()), share=float(m.mean()),
                         accuracy_images=float(np.mean(pred_k[m] == yt[m])) if m.any() else np.nan,
                         accuracy_site_model_same_objects=float(np.mean(pred_t[m] == yt[m])) if m.any() else np.nan))
    ct = pd.DataFrame(rows).round(3)
    ct.to_csv(os.path.join(a.out, "neighbors_confidence.csv"), index=False, encoding="utf-8-sig")
    print("\nE. HOW SURE (the share of the neighbours' vote that went to the winning site)")
    print(ct.to_string(index=False))

    # ---- D. neighbours of every object: agreement + the top-5 file
    n = len(tab)
    nn_idx, nn_sim = np.zeros((n, 5), np.int32), np.zeros((n, 5), np.float32)
    for s in range(0, n, 1024):
        Sc = O[s:s + 1024] @ O.T
        Sc[np.arange(Sc.shape[0]), np.arange(s, s + Sc.shape[0])] = -1.0      # never itself
        top = np.argpartition(-Sc, 5, axis=1)[:, :5]
        ts = np.take_along_axis(Sc, top, 1)
        o = np.argsort(-ts, axis=1)
        nn_idx[s:s + 1024], nn_sim[s:s + 1024] = np.take_along_axis(top, o, 1), np.take_along_axis(ts, o, 1)
    out5 = pd.DataFrame({"artifact_key": np.repeat(tab["artifact_key"].values, 5), "rank": np.tile(np.arange(1, 6), n),
                         "neighbor_artifact_key": tab["artifact_key"].values[nn_idx.ravel()],
                         "similarity": nn_sim.ravel().round(4)})
    out5.to_csv(os.path.join(a.out, "object_neighbors_top5.csv"), index=False, encoding="utf-8-sig")
    rows = []
    for lab, col in [("period (era)", "era"), ("object type", "type")]:
        v = tab[col].fillna("").str.strip().str.lower().values
        ok = v != ""
        for scope, m in [("all objects with photos", np.ones(n, bool)), ("Met only", (tab["museum"] == "met").values),
                         ("Cleveland only", (tab["museum"] == "cleveland").values), ("Louvre only", (tab["museum"] == "louvre").values)]:
            q = np.where(m & ok)[0]
            if len(q) == 0:
                continue
            pairs_ok = ok[nn_idx[q]]
            same1 = (v[nn_idx[q, 0]] == v[q]) & pairs_ok[:, 0]
            freq = pd.Series(v[ok]).value_counts(normalize=True).values
            rows.append(dict(what=lab, scope=scope, objects=len(q),
                             nearest_shares_it=float(same1[pairs_ok[:, 0]].mean()),
                             random_pair=float(np.sum(freq ** 2))))
    ag = pd.DataFrame(rows).round(3)
    ag.to_csv(os.path.join(a.out, "neighbors_agreement.csv"), index=False, encoding="utf-8-sig")
    print("\nD. DO NEIGHBOURS AGREE?  (the most similar OTHER object shares the period / the type)")
    print(ag.to_string(index=False))
    print("\nsaved in %s: neighbors_summary / per_site / fusion / confidence / agreement .csv and object_neighbors_top5.csv  (%.0f s)"
          % (a.out, time.time() - t0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
