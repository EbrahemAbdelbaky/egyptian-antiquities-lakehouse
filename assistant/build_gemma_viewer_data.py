r"""build_gemma_viewer_data.py - the data the Viewer needs, made from Gemma's photo index (no DINOv2, no CLIP).

Reads   D:\data\gemma_index\gemma_index.npz  (made by build_gemma_index.py) and gemma_calib.json (the cleaning chosen on validation),
        the photo manifest, Gold, and data\splits.csv.
Writes  D:\data\gemma_index\viewer\
          gemma_fp.npz                       one cleaned fingerprint per photo (same order as the index)
          gemma_fp_index.csv                 one row per photo: museum, object_key, view_no, kind, md5, ok, file, width, height
          tutor_calibration.json             how often "k of the 5 closest objects agree" was RIGHT (Tutor.py's protocol, on Gemma's fingerprints)
          retrieval_gemma_per_query.csv      for photos left out of the search: closeness of the best match and whether it was the same object

Every number is measured here, on photos of objects the whitening was NOT fitted on (split != train), and printed.

    cd D:\gold_app\assistant
    py -3.14 build_gemma_viewer_data.py
"""
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import gemma_analyze as GA                      # noqa: E402
import Tutor                                    # noqa: E402  (D:\gold_app\Tutor.py: texts, consensus, Gold loading)

OUT = Path(r"D:\data\gemma_index\viewer")
MANIFEST = HERE / "data" / "image_manifest.csv"
OUT.mkdir(parents=True, exist_ok=True)
t0 = time.time()


def l2(a):
    a = a.astype(np.float32)
    return a / np.maximum(np.linalg.norm(a, axis=1, keepdims=True), 1e-12)


print("loading the Gemma index ...", flush=True)
ga = GA.GemmaAnalyzer(load_encoder=False)
E = l2(ga.V)
cid = ga.cid
z = np.load(GA.INDEX, allow_pickle=False)
view_no = z["view_no"].astype(int)
kind = z["kind"].astype(str)
n = len(cid)
print("  %d photos, %d numbers each" % (n, E.shape[1]), flush=True)

# ---- the photo table (same order as the index)
man = pd.read_csv(MANIFEST, dtype=str, usecols=["card_id", "view_no", "path", "md5", "width", "height", "show"]).fillna("")
man = man[man["show"] == "True"].copy()
man["view_no"] = man["view_no"].astype(int)
man = man.drop_duplicates(["card_id", "view_no"])
meta = pd.DataFrame({"card_id": cid, "view_no": view_no, "kind": kind})
meta = meta.merge(man[["card_id", "view_no", "path", "md5", "width", "height"]], on=["card_id", "view_no"], how="left")
assert len(meta) == n
meta["ok"] = meta["path"].notna().astype(int)
meta["museum"] = meta["card_id"].str.split(":", n=1).str[0]
meta["object_key"] = meta["card_id"].str.split(":", n=1).str[1]
meta["file"] = meta["path"].fillna("")
meta["md5"] = meta["md5"].fillna("")
meta["width"] = pd.to_numeric(meta["width"], errors="coerce").fillna(0).astype(int)
meta["height"] = pd.to_numeric(meta["height"], errors="coerce").fillna(0).astype(int)
print("  photos matched to the manifest: %d of %d" % (int(meta["ok"].sum()), n), flush=True)
meta[["museum", "object_key", "view_no", "kind", "md5", "ok", "file", "width", "height"]].to_csv(OUT / "gemma_fp_index.csv", index=False, encoding="utf-8-sig")
np.savez(OUT / "gemma_fp.npz", fp=E.astype(np.float16))

# ---- one fingerprint per object (the mean of its photos, as the Viewer does)
obj = (meta["museum"] + "|" + meta["object_key"]).values
codes, names = pd.factorize(pd.Series(obj))
O = np.zeros((len(names), E.shape[1]), np.float32)
np.add.at(O, codes, E)
Osum = O.copy()                                                  # the sum of each object's photo fingerprints (to leave one photo out later)
O = l2(O)
cnt = np.bincount(codes)
t = pd.DataFrame({"obj": np.asarray(names, dtype=object)})
t[["museum", "object_key"]] = t["obj"].str.split("|", n=1, expand=True)
gold = Tutor.load_gold(r"C:\Users\ebrahem\OneDrive\Desktop\egyptain lakehouse\2_Flattened_Gold_Layer_Dataset\gold_flat_artifact.csv")
t = t.merge(gold, left_on=["museum", "object_key"], right_on=["museum", "source_key"], how="left")
t["card_id"] = t["museum"] + ":" + t["object_key"]
sp = pd.read_csv(GA.SPLITS, dtype=str).set_index("card_id")["split"]
split = t["card_id"].map(sp).fillna("none").values
print("  %d objects; split of objects: %s" % (len(t), dict(pd.Series(split).value_counts())), flush=True)

# ---- tutor_calibration.json (Tutor.py's protocol: queries acquired from 1927 on, gallery acquired before 1927; the 5 closest objects vote)
gal = np.where(t["year"].values < 1927)[0]
qry_all = np.where(t["year"].values >= 1927)[0]
qry = qry_all[split[qry_all] != "train"]                         # whitening was fitted on train objects: they are not used as queries
if len(qry) < 500:
    print("  WARNING: only %d non-train queries; using all %d" % (len(qry), len(qry_all)), flush=True)
    qry = qry_all
S = np.empty((len(qry), len(gal)), np.float32)
for i in range(0, len(qry), 2000):
    S[i:i + 2000] = O[qry[i:i + 2000]] @ O[gal].T
top = np.argsort(-S, axis=1)[:, :5]
sims = np.take_along_axis(S, top, 1)
out = {"protocol": "Gemma fingerprints. queries = %d objects acquired from 1927 on (not in the training split); gallery = %d objects acquired before 1927; "
                   "5 nearest objects vote (weighted by similarity)" % (len(qry), len(gal)), "fields": {}}
for f, _ in Tutor.FIELDS:
    v = t[f + "_n"].values
    rows = []
    for qi in np.where(v[qry] != "")[0]:
        win, k, nk = Tutor.consensus(list(v[gal[top[qi]]]), sims[qi])
        rows.append((k, win is not None and win == v[qry[qi]]))
    r = pd.DataFrame(rows, columns=["k", "hit"])
    out["fields"][f] = {"queries": int(len(r)), "overall": round(float(r["hit"].mean()), 3),
                        "by_k": {str(k): {"n": int(len(s)), "accuracy": round(float(s["hit"].mean()), 3)} for k, s in r.groupby("k")}}
era, s1 = t["era_n"].values, sims[:, 0]
hit = era[gal[top[:, 0]]] == era[qry]
known = era[qry] != ""
cut = float(np.median(s1))                                       # Gemma's similarities have another scale than DINOv2's: the two bands split at the median
out["closest_similarity"] = []
for lo, hi, lab in [(-9.0, cut, "loose"), (cut, 9.0, "close")]:
    m = known & (s1 >= lo) & (s1 < hi)
    out["closest_similarity"].append({"label": lab, "from": round(lo, 3), "to": round(hi, 3), "n": int(m.sum()), "period_agrees": round(float(hit[m].mean()), 3)})
json.dump(out, open(OUT / "tutor_calibration.json", "w", encoding="utf-8"), indent=1, ensure_ascii=False)
print("\n" + out["protocol"])
for f, lab in Tutor.FIELDS:
    d = out["fields"][f]
    print("%-9s overall right %.3f | " % (lab, d["overall"]) + "  ".join("%s of 5: %.2f (n=%d)" % (k, x["accuracy"], x["n"]) for k, x in d["by_k"].items()))
print("closest similarity -> period agrees:", [(c["label"], c["period_agrees"], c["n"]) for c in out["closest_similarity"]], flush=True)

# ---- "same object" table: photos of objects that have 2+ photos, one photo left out, searched against all objects
rng = np.random.default_rng(0)
ok = meta["ok"].values == 1
cand = np.where(ok & (cnt[codes] >= 2) & (split[codes] != "train"))[0]
if len(cand) > 6000:
    cand = rng.choice(cand, 6000, replace=False)
rows, ranks = [], []
for i in range(0, len(cand), 500):
    ch = cand[i:i + 500]
    Sq = E[ch] @ O.T
    for j, p in enumerate(ch):
        c = codes[p]
        own = l2((Osum[c] - E[p])[None])[0] if cnt[c] > 1 else None                  # the object's fingerprint without this photo
        Sq[j, c] = float(own @ E[p]) if own is not None else -9
    best = Sq.argmax(1)
    for j, p in enumerate(ch):
        rows.append((float(Sq[j, best[j]]), int(best[j] == codes[p])))
        ranks.append(1 + int((Sq[j] > Sq[j, codes[p]]).sum()))
q = pd.DataFrame(rows, columns=["top1_sim", "correct_at_1"])
q["fingerprint"] = "gemma"
q.to_csv(OUT / "retrieval_gemma_per_query.csv", index=False, encoding="utf-8-sig")
rk = np.array(ranks)
pd.DataFrame([dict(group="all queries", fingerprint="gemma", recall_at_1=float((rk <= 1).mean()), recall_at_5=float((rk <= 5).mean()),
                   recall_at_10=float((rk <= 10).mean()), MRR=float((1.0 / rk).mean()), n_queries=len(rk))]).to_csv(OUT / "retrieval_gemma_summary.csv", index=False, encoding="utf-8-sig")
print("closeness of the best match: 5%% %.3f | median %.3f | 95%% %.3f" % tuple(np.quantile(q["top1_sim"], [.05, .5, .95])))
print("found among the first 5: %.1f%%, first 10: %.1f%%" % (100 * (rk <= 5).mean(), 100 * (rk <= 10).mean()))
print("\nphoto left out of its own object, searched among all %d objects: found its object first %.1f%% of the time (%d photos)"
      % (len(O), 100 * q["correct_at_1"].mean(), len(q)), flush=True)
print("\nsaved in %s  (%.0f s)" % (OUT, time.time() - t0))
