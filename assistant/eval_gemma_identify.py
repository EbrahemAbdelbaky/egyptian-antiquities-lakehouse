r"""eval_gemma_identify.py - how good are Gemma's photo fingerprints at finding the right objects? (and how do they compare with DINOv2?)

Two tests, both on the one-file dataset's photos and the project's frozen lot split:
  A. SAME OBJECT   a photo of an object that has 2+ photos is the query; every other photo is the gallery.
                   hit@k = one of the k closest photos shows the same object.   (the search a visitor's photo of a known piece needs)
  B. NEW OBJECT    the query is a photo of a TEST object, the gallery holds only TRAIN photos (lots never shared), so the same object
                   cannot be in the gallery. Does the closest object come from the same era?   (a piece the collection does not have:
                   "the five closest photos" + what they say about it)
                   era@1 = the closest photo has the same era, era@5 = the most common era among the 5 closest photos is right.
                   'Undated' objects are left out. The share of the commonest era in the gallery is printed as the 'guess' line.

Variants of the fingerprint (pre/post = which layer, raw / centred / whitened = how it is cleaned using TRAIN photos only; dino = the
project's DINOv2 if its files are found). The best variant is chosen on the VALIDATION split (B, era@5); its TEST numbers are the ones to quote.

  py -3.14 eval_gemma_identify.py                       (uses D:\data\gemma_index\gemma_index.npz)
  py -3.14 eval_gemma_identify.py --index D:\data\gemma_index_test\gemma_index.npz --queries 500     (quick trial)
Writes eval_report.txt and eval_results.csv next to the index.
"""
import argparse
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ap = argparse.ArgumentParser()
ap.add_argument("--index", default=r"D:\data\gemma_index\gemma_index.npz")
ap.add_argument("--splits", default=r"D:\gold_app\assistant\data\splits.csv")
ap.add_argument("--gold", default=r"C:\Users\ebrahem\OneDrive\Desktop\egyptain lakehouse\2_Flattened_Gold_Layer_Dataset\gold_flat_artifact.csv")
ap.add_argument("--manifest", default=r"D:\gold_app\assistant\data\image_manifest.csv")
ap.add_argument("--dino", default=r"D:\data\bronze\embeddings_all\dinov2-base.npz")
ap.add_argument("--queries", type=int, default=6000, help="queries per test (random, seed 7)")
ap.add_argument("--dims", type=int, default=256, help="dimensions kept by the whitening")
a = ap.parse_args()
rng = np.random.default_rng(7)
out_dir = Path(a.index).parent
t0 = time.time()


def l2(x):
    x = x.astype(np.float32)
    return x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-9)


# ------------------------------------------------------------------ data
z = np.load(a.index, allow_pickle=False)
cid = z["card_id"].astype(str)
view = z["view_no"].astype(int)
N = len(cid)
sp = pd.read_csv(a.splits, dtype=str).set_index("card_id")["split"]
split = pd.Series(cid).map(sp).fillna("none").values
gold = pd.read_csv(a.gold, dtype=str, low_memory=False, usecols=["museum_name", "source_key", "era_name"])
gold["card_id"] = gold["museum_name"].str.lower() + ":" + gold["source_key"]
era_of = gold.set_index("card_id")["era_name"]
era = pd.Series(cid).map(era_of).values
era = np.where((era == "Undated") | pd.isna(era), None, era)
museum = np.array([c.split(":", 1)[0] for c in cid])
card_idx = pd.factorize(cid)[0]
n_photos = np.bincount(card_idx)[card_idx]
print(f"{N:,} photos, {card_idx.max() + 1:,} objects; splits: " + ", ".join(f"{k} {int((split == k).sum()):,}" for k in ("train", "validation", "test")), flush=True)

variants = {}
fit = split == "train"                                       # cleaning is learned from TRAIN photos only


def whiten_fit(X, k):
    mu = X[fit].mean(0)
    C = np.cov((X[fit] - mu).T)
    w, V = np.linalg.eigh(C)
    o = np.argsort(w)[::-1][:k]
    return mu, V[:, o] / np.sqrt(np.maximum(w[o], 1e-6) + 1e-3 * w[o].max())


for layer in ("pre", "post"):
    X = z[layer].astype(np.float32)
    variants[f"gemma-{layer}-raw"] = l2(X)
    mu = X[fit].mean(0)
    variants[f"gemma-{layer}-centred"] = l2(X - mu)
    mu, P = whiten_fit(X, min(a.dims, X.shape[1]))
    variants[f"gemma-{layer}-whitened"] = l2((X - mu) @ P)

if os.path.exists(a.dino) and os.path.exists(a.manifest):
    try:
        zd = np.load(a.dino)
        man = pd.read_csv(a.manifest, dtype=str, usecols=["card_id", "view_no", "emb_row"])
        row = pd.Series(man["emb_row"].astype(int).values, index=man["card_id"] + "|" + man["view_no"])
        r = pd.Series(cid + "|" + view.astype(str)).map(row)
        if r.notna().all():
            r = r.astype(int).values
            D = l2(np.hstack([l2(zd["cls"][r]), l2(zd["mean"][r])]))        # the Viewer's fingerprint: cls + mean
            variants["dinov2-base (project)"] = D
            mu_d, P_d = whiten_fit(D, min(a.dims, D.shape[1]))                  # the SAME cleaning Gemma gets, so the comparison is fair
            variants["dinov2-base whitened"] = l2((D - mu_d) @ P_d)
            print("DINOv2 baseline found and aligned.", flush=True)
        else:
            print(f"DINOv2 baseline skipped: {int(r.isna().sum())} photos have no row in the manifest.", flush=True)
    except Exception as e:
        print("DINOv2 baseline skipped:", type(e).__name__, str(e)[:150], flush=True)
else:
    print("DINOv2 baseline not found (that is fine): only Gemma variants are compared.", flush=True)


# ------------------------------------------------------------------ the two tests
def topk(Q, G, k, exclude=None, chunk=1500):
    """indices (into G) of the k most similar rows for every query row; `exclude[i]` = row of G that is the query itself"""
    res = np.empty((len(Q), k), dtype=np.int64)
    for s in range(0, len(Q), chunk):
        S = Q[s:s + chunk] @ G.T
        if exclude is not None:
            ex = exclude[s:s + chunk]
            S[np.arange(len(ex)), ex] = -9
        idx = np.argpartition(-S, k, axis=1)[:, :k]
        part = np.take_along_axis(S, idx, 1)
        order = np.argsort(-part, axis=1)
        res[s:s + chunk] = np.take_along_axis(idx, order, 1)
    return res


def test_A(V, q_idx):
    nn = topk(V[q_idx], V, 10, exclude=q_idx)
    same = card_idx[nn] == card_idx[q_idx][:, None]
    out = {f"hit@{k}": float(same[:, :k].any(1).mean()) for k in (1, 5, 10)}
    for m in ("met", "cleveland", "louvre"):
        mm = museum[q_idx] == m
        out[f"hit@1 {m}"] = float(same[mm, :1].any(1).mean()) if mm.any() else float("nan")
        out[f"hit@5 {m}"] = float(same[mm, :5].any(1).mean()) if mm.any() else float("nan")
    return out


def test_B(V, which):
    q = np.where((split == which) & (era != None))[0]                                # noqa: E711
    q = rng.choice(q, size=min(a.queries, len(q)), replace=False)
    g = np.where((split == "train") & (era != None))[0]                              # noqa: E711
    nn = g[topk(V[q], V[g], 5)]
    e1 = np.array([e == era[q][i] for i, e in enumerate(era[nn[:, 0]])])
    vote = []
    for i in range(len(q)):
        vals, cnt = np.unique(era[nn[i]].astype(str), return_counts=True)
        vote.append(vals[cnt.argmax()] == era[q][i])
    guess = pd.Series(era[g]).value_counts(normalize=True).iloc[0]
    return {"era@1": float(e1.mean()), "era@5": float(np.mean(vote)), "guess": float(guess), "queries": len(q)}


cands = np.where(n_photos >= 2)[0]
qA = np.sort(rng.choice(cands, size=min(a.queries, len(cands)), replace=False))
rows = []
for name, V in variants.items():
    t = time.time()
    r = {"variant": name}
    r.update({"A " + k: v for k, v in test_A(V, qA).items()})
    for w in ("validation", "test"):
        r.update({f"B-{w} {k}": v for k, v in test_B(V, w).items()})
    rows.append(r)
    print(f"{name:26s} A hit@1 {r['A hit@1']:.3f} @5 {r['A hit@5']:.3f} @10 {r['A hit@10']:.3f} | B test era@1 {r['B-test era@1']:.3f} era@5 {r['B-test era@5']:.3f}  ({time.time() - t:.0f} s)", flush=True)

df = pd.DataFrame(rows)
df.to_csv(out_dir / "eval_results.csv", index=False)
gem = df[df.variant.str.startswith("gemma")]
best = gem.sort_values("B-validation era@5", ascending=False).iloc[0]["variant"]
lines = [f"Gemma photo fingerprints, evaluated {time.strftime('%Y-%m-%d %H:%M')} ({N:,} photos, {a.queries} queries per test, seed 7)", ""]
lines.append("A. same object (any split): hit@1 / @5 / @10 over " + f"{len(qA):,} queries")
lines.append("B. new object (query = test object, gallery = train photos only): era@1 / era@5; 'guess' = always answering the commonest era")
lines.append("")
lines.append(f"{'variant':26s} {'A@1':>6s} {'A@5':>6s} {'A@10':>6s} | {'B era@1':>8s} {'B era@5':>8s}   (test split)   | validation era@5")
for _, r in df.iterrows():
    lines.append(f"{r['variant']:26s} {r['A hit@1']:6.3f} {r['A hit@5']:6.3f} {r['A hit@10']:6.3f} | {r['B-test era@1']:8.3f} {r['B-test era@5']:8.3f}                   | {r['B-validation era@5']:.3f}")
lines.append("")
lines.append(f"guess (commonest era): test {df.iloc[0]['B-test guess']:.3f}")
lines.append(f"Best Gemma variant, chosen on the VALIDATION split: {best}")
b = df[df.variant == best].iloc[0]
lines.append(f"  its TEST numbers: same-object hit@1 {b['A hit@1']:.3f}, @5 {b['A hit@5']:.3f}, @10 {b['A hit@10']:.3f}; new-object era@1 {b['B-test era@1']:.3f}, era@5 {b['B-test era@5']:.3f}")
lines.append("  same-object by museum (hit@1 / hit@5): " + ", ".join(f"{m} {b[f'A hit@1 {m}']:.3f}/{b[f'A hit@5 {m}']:.3f}" for m in ("met", "cleveland", "louvre")))
for _, d in df[df.variant.str.startswith("dinov2")].iterrows():
    lines.append(f"{d['variant']} on the same queries: hit@1 {d['A hit@1']:.3f}, @5 {d['A hit@5']:.3f}, @10 {d['A hit@10']:.3f}; era@1 {d['B-test era@1']:.3f}, era@5 {d['B-test era@5']:.3f}")
lines.append(f"({(time.time() - t0) / 60:.1f} min)")
txt = "\n".join(lines)
(out_dir / "eval_report.txt").write_text(txt, encoding="utf-8")
print("\n" + txt)
