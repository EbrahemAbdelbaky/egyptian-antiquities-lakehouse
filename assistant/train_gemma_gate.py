r"""train_gemma_gate.py - the Egyptian check as a small classifier on Gemma's own photo fingerprint (no DINOv2, no CLIP).
(Version 2: on the RAW fingerprint of 2,560 numbers. Version 1 used the 256 whitened numbers tuned for finding the same object and reached only
 accepts 56.3% / rejects 67.5% on the second half.)

Why: asking the language model "which culture made it?" accepted 76% of Egyptian photos and rejected only 76% of the others (Near East: 52%).
This learns the same decision from labelled photos, on the same fingerprint the Identify step already computes.

  Egyptian    4,000 photos of the collection (objects of the TRAIN split only)
  not Egyptian the 2,401 museum photos of other cultures in D:\data\gate\gate_images.csv (Greek/Roman, Near East, Islamic, Asian, ...)
  test        the 1,480 web photos (web_egypt* / web_other*) used before. Split in two halves by a fixed rule (md5 of the file name):
              the cut-off is chosen on the FIRST half only; every reported number is from the SECOND half.

Needs the graphics card for speed: stop model_server.py first (or add --cpu, much slower). It can be stopped and started again.
    cd D:\gold_app\assistant
    py -3.14 train_gemma_gate.py
Writes  D:\data\gemma_index\gate_clf.json  and  gate_clf_report.txt
"""
import argparse
import hashlib
import json
import math
import os
import sys
import time
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("--cpu", action="store_true")
ap.add_argument("--neg", default=r"D:\data\gate\gate_images.csv")
ap.add_argument("--web-log", default=r"D:\data\gate\web\web_log.csv")
ap.add_argument("--web-exclude", default=r"D:\data\gate\web_exclude.csv")
ap.add_argument("--out", default=r"D:\data\gemma_index")
ap.add_argument("--n-pos", type=int, default=4000)
a = ap.parse_args()
if a.cpu:
    os.environ["CUDA_VISIBLE_DEVICES"] = "-1"

import numpy as np
import pandas as pd
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import gemma_analyze as GA  # noqa: E402

out = Path(a.out)
cache = out / "gate_embeddings_raw.npz"


def wilson(k, n, z=1.96):
    if n == 0:
        return float("nan"), float("nan")
    p = k / n
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return c - h, c + h


def pct(k, n):
    lo, hi = wilson(k, n)
    return "%.1f%% [%.1f-%.1f] (%d/%d)" % (100 * k / n, 100 * lo, 100 * hi, k, n) if n else "n/a"


# ---- the photos
neg = pd.read_csv(a.neg, dtype=str)
neg = neg[neg["status"] == "downloaded"]
neg_paths = [p for p in neg["local_path"] if os.path.exists(p)]
web = pd.read_csv(a.web_log, dtype=str)
web = web[(web["status"] == "downloaded") & web["group"].str.startswith(("web_egypt", "web_other"))]
if Path(a.web_exclude).exists():
    web = web[~web["local_path"].isin(set(pd.read_csv(a.web_exclude, dtype=str)["file"]))]
web = web.reset_index(drop=True)
web["is_egypt"] = web["group"].str.startswith("web_egypt")
web["half"] = web["local_path"].map(lambda p: int(hashlib.md5(Path(p).name.encode()).hexdigest()[:8], 16) % 2)
web_paths = list(web["local_path"])
print("not-Egyptian training photos: %d | web test photos: %d (Egyptian %d)" % (len(neg_paths), len(web_paths), int(web["is_egypt"].sum())), flush=True)

# ---- fingerprints (the same ones the Identify step uses), saved as they are made
an = GA.GemmaAnalyzer(load_encoder=True)
have = {}
if cache.exists():
    z = np.load(cache, allow_pickle=False)
    have = dict(zip(z["paths"].astype(str), z["fp"]))
todo = [p for p in neg_paths + web_paths if p not in have]
print("fingerprints: %d done, %d to make (stop with Ctrl+C, start again to go on)" % (len(have), len(todo)), flush=True)
t0 = time.time()


def save():
    ps = list(have)
    np.savez(cache, paths=np.array(ps), fp=np.stack([have[p] for p in ps]).astype(np.float32))


for k, p in enumerate(todo, 1):
    try:
        have[p] = an.enc.embed([Image.open(p).convert("RGB")])[an.layer][0].astype(np.float32)      # the raw fingerprint, before the cleaning
    except Exception as e:
        print("\nskipped %s: %s %s" % (p, type(e).__name__, e))
    if k % 200 == 0 or k == len(todo):
        save()
        el = time.time() - t0
        print("\r%d/%d  %.1f min  (about %.0f min left)" % (k, len(todo), el / 60, el / k * (len(todo) - k) / 60), end="", flush=True)
if todo:
    save()
print()

# ---- training data
Xneg = np.stack([have[p] for p in neg_paths if p in have])
sp = pd.read_csv(GA.SPLITS, dtype=str).set_index("card_id")["split"]
split = pd.Series(an.cid).map(sp).fillna("none").values
pool = np.where(split == "train")[0]
rng = np.random.default_rng(0)
pos_rows = np.sort(rng.choice(pool, min(a.n_pos, len(pool)), replace=False))
Xpos = np.load(GA.INDEX, allow_pickle=False)[an.layer][pos_rows].astype(np.float32)      # raw fingerprints of the Egyptian photos, straight from the index
X = np.vstack([Xpos, Xneg])
mu, sd = X.mean(0), X.std(0) + 1e-6
X = (X - mu) / sd
y = np.r_[np.ones(len(Xpos)), np.zeros(len(Xneg))]
feat = lambda paths: (np.stack([have[p] for p in paths]) - mu) / sd
print("training: %d Egyptian, %d not Egyptian" % (len(Xpos), len(Xneg)), flush=True)

from sklearn.linear_model import LogisticRegression  # noqa: E402

best = None
for C in (0.001, 0.01, 0.1):                         # chosen on the FIRST half of the web photos only
    clf = LogisticRegression(C=C, max_iter=2000, class_weight="balanced").fit(X, y)
    d0 = web[web.half == 0]
    s0 = clf.decision_function(feat([p for p in d0["local_path"] if p in have]))
    m0 = d0[d0["local_path"].isin(have)]
    e0 = m0["is_egypt"].values
    thr_grid = np.quantile(s0, np.linspace(0.02, 0.98, 97))
    sc = [(0.5 * ((s0[e0] >= t).mean() + (s0[~e0] < t).mean()), t) for t in thr_grid]
    ba, t = max(sc)
    print("  C=%-5g  first half: balanced accuracy %.3f at cut-off %.2f" % (C, ba, t), flush=True)
    if best is None or ba > best[0]:
        best = (ba, C, t, clf)
ba, C, thr, clf = best

d1 = web[(web.half == 1) & web["local_path"].isin(have)]
s1 = clf.decision_function(feat(list(d1["local_path"])))
allw = [p for p in web["local_path"] if p in have]
pd.DataFrame({"local_path": allw, "s": clf.decision_function(feat(allw))}).to_csv(out / "gate_scores.csv", index=False)      # the score of every web photo (eval_gate_mix.py reads it)
e1 = d1["is_egypt"].values
acc_e, rej_o = int((s1[e1] >= thr).sum()), int((s1[~e1] < thr).sum())
L = ["Egyptian check on Gemma's fingerprint (logistic regression, C=%g)  %s" % (C, time.strftime("%Y-%m-%d %H:%M")),
     "trained on %d Egyptian collection photos (train split) and %d museum photos of other cultures" % (len(Xpos), len(Xneg)),
     "cut-off chosen on the first half of the web photos; numbers below are from the SECOND half (%d photos), which chose nothing" % len(d1), "",
     "accepts Egyptian photos     : " + pct(acc_e, int(e1.sum())),
     "rejects non-Egyptian photos : " + pct(rej_o, int((~e1).sum())), "",
     "by group of the second half:"]
for g, x in d1.assign(s=s1).groupby("group"):
    ok = (x["s"] >= thr) if g.startswith("web_egypt") else (x["s"] < thr)
    L.append("  %-28s %s" % (g, pct(int(ok.sum()), len(x))))
L += ["", "for comparison, the question 'which culture made it?' to the language model (base model): accepts 76.0%, rejects 76.1%"]
print("\n" + "\n".join(L))
(out / "gate_clf_report.txt").write_text("\n".join(L), encoding="utf-8")
json.dump({"coef": clf.coef_[0].tolist(), "intercept": float(clf.intercept_[0]), "threshold": float(thr), "C": C, "raw": True,
           "mu": mu.tolist(), "sd": sd.tolist(), "dims": int(X.shape[1]), "layer": an.layer, "use": False}, open(out / "gate_clf.json", "w"))
print("\nsaved", out / "gate_clf.json")
