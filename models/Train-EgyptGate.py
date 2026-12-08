#!/usr/bin/env python3
r"""
Train-EgyptGate.py   (Python 3.8+; numpy, pandas, scikit-learn; torch + transformers only for the CLIP text prompts)

Learns the "is this an Egyptian museum piece?" check and measures it HONESTLY.

What it learns from
  Egyptian (yes)   Met + Cleveland photos we already fingerprinted   (<bronze>\dinov2-base.npz + clip-b16.npz)
                   Louvre photos, if you give --louvre             (kept as an outside test: no Louvre photo is used to train when testing it)
  Not Egyptian (no)  the photos Get-GateData.py collected         (<gate>\dinov2-base.npz + clip-b16.npz, one "museum" = one group)

Four signals (see EgyptGate.py): A DINOv2 check, B CLIP zero-shot, C CLIP check, D closeness to our collection.
A tiny stacker combines them into one probability; ONE threshold gives the answer: egyptian / outside (there is no 'unsure').

How it is tested (this is the part the doctor cares about)
  * Leave-one-group-out for the "no" examples: every non-Egyptian group (Greek & Roman, Near Eastern, Islamic, ..., random
    Commons photos) is held out in turn: the models never saw that group when they score it.
  * Egyptian examples are held out by object (a piece is never scored by a model that saw its photos).
  * Leave-one-museum-out for the "yes" examples: train without Cleveland (and without Louvre), then score that museum.
  * The threshold is chosen on the held-out scores, never on training scores. An ablation table shows what each signal adds.

RUN (PowerShell):
    py -3.14 Train-EgyptGate.py
    py -3.14 Train-EgyptGate.py --louvre D:\data\bronze\embeddings_louvre
Writes to --out (default D:\gold_app\gate_output): egypt_gate.npz, egypt_gate_report.md, egypt_gate_groups.csv, egypt_gate_ablation.csv, egypt_gate_oof.csv
"""
import argparse
import csv
import hashlib
import json
import math
import os
import sys
import time

import numpy as np
import pandas as pd

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from EgyptGate import SIGNALS, l2, logit, sigmoid, zero_shot, stack_probability, outcome   # noqa: E402

POS_PROMPTS = [
    "a photo of an ancient Egyptian artifact in a museum",
    "an ancient Egyptian statue",
    "an ancient Egyptian relief carved with hieroglyphs",
    "an ancient Egyptian scarab or amulet",
    "an ancient Egyptian coffin or mummy mask",
    "ancient Egyptian pottery, jewelry or a small bronze figure",
    "an ancient Egyptian stone stela or inscribed fragment",
]
NEG_PROMPTS = [
    "a photo of a Greek or Roman marble statue",
    "a Greek vase with painted figures",
    "a Mesopotamian cuneiform tablet or Assyrian relief",
    "an Islamic ceramic bowl or calligraphy",
    "a medieval sculpture or manuscript",
    "an Asian bronze, jade or porcelain object",
    "a mask or sculpture from Africa, Oceania or the Americas",
    "an oil painting in a museum",
    "a museum photo of armor, a sword or a musical instrument",
    "an old photograph or a print",
    "a photo of a person",
    "a photo of an animal",
    "a photo of a landscape or a building",
    "a photo of a car, a ship or a plane",
    "a photo of food",
    "a map, a diagram or a drawing",
    "a photo of a street or a room",
    "a modern everyday object",
]
LOGIT_SCALE = 100.0


# --------------------------------------------------------------------------- loading
def load_set(path, name):
    d = np.load(os.path.join(path, "dinov2-base.npz"))
    c = np.load(os.path.join(path, "clip-b16.npz"))
    ix = pd.read_csv(os.path.join(path, "dinov2-base_index.csv"), encoding="utf-8-sig", dtype={"object_key": str, "md5": str})
    ix2 = pd.read_csv(os.path.join(path, "clip-b16_index.csv"), encoding="utf-8-sig", dtype={"object_key": str, "md5": str})
    if len(ix) != len(ix2) or not (ix["file"].values == ix2["file"].values).all() or len(ix) != len(d["cls"]) or len(ix) != len(c["emb"]):
        raise SystemExit("%s: the DINOv2 and CLIP files do not describe the same photos in the same order (%s). "
                         "Run Embed-Images.py with the same --jobs / --root for both models." % (name, path))
    dino = l2(np.hstack([l2(d["cls"]), l2(d["mean"])]))
    clip = l2(c["emb"])
    obj = (ix["museum"].astype(str) + "|" + ix["object_key"].astype(str)).values
    md5 = ix["md5"].fillna("").astype(str).values
    ok = (ix["ok"].astype(int).values == 1) & (md5 != "")
    shared = pd.Series(md5).map(pd.Series(obj).groupby(md5).nunique()).values > 1      # same rule as the Viewer
    return dict(name=name, dino=dino, clip=clip, obj=obj, museum=ix["museum"].astype(str).values,
                view=ix["view_no"].fillna(1).astype(int).values, valid=ok & ~shared)


def build_collection(S, exclude_museum=None):
    """One fingerprint per object (sum of the photo fingerprints, l2) - exactly how the Viewer builds it.
    exclude_museum: leave one museum out (used for the 'a museum the model never saw' test)."""
    ok = S["valid"] if exclude_museum is None else (S["valid"] & (S["museum"] != exclude_museum))
    idx = np.where(ok)[0]
    codes, names = pd.factorize(pd.Series(S["obj"][idx]))
    osum = np.zeros((len(names), S["dino"].shape[1]), np.float32)
    np.add.at(osum, codes, S["dino"][idx])
    return l2(osum), {str(n): i for i, n in enumerate(names)}


def sample_objects(S, rng, cap_objects, per_object=2):
    """Up to `cap_objects` objects per museum, up to `per_object` photos each (the main photo + one other angle)."""
    rows = []
    for mus in sorted(set(S["museum"][S["valid"]])):
        idx = np.where(S["valid"] & (S["museum"] == mus))[0]
        by = {}
        for i in idx:
            by.setdefault(S["obj"][i], []).append(i)
        keys = sorted(by)
        rng.shuffle(keys)
        for k in keys[:cap_objects]:
            r = sorted(by[k], key=lambda i: S["view"][i])
            take = [r[0]] + (list(rng.choice(r[1:], min(per_object - 1, len(r) - 1), replace=False)) if len(r) > 1 and per_object > 1 else [])
            rows += [int(t) for t in take]
    return np.array(rows, dtype=int)


# --------------------------------------------------------------------------- text prompts
def text_embeddings(cache_path):
    if cache_path and os.path.exists(cache_path):
        z = np.load(cache_path, allow_pickle=False)
        return z["text_emb"].astype(np.float32), z["text_is_pos"].astype(bool), [str(s) for s in z["prompts"]]
    import torch
    from transformers import AutoTokenizer, CLIPModel
    hf = "openai/clip-vit-base-patch16"
    prompts = POS_PROMPTS + NEG_PROMPTS
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    print("computing the CLIP text prompts on %s ..." % dev, flush=True)
    tok, model = AutoTokenizer.from_pretrained(hf), CLIPModel.from_pretrained(hf).to(dev).eval()
    with torch.no_grad():
        out = model.get_text_features(**tok(prompts, padding=True, return_tensors="pt").to(dev))
        if not torch.is_tensor(out):
            out = out.text_embeds if getattr(out, "text_embeds", None) is not None else out.pooler_output
    emb = l2(out.float().cpu().numpy())
    is_pos = np.array([True] * len(POS_PROMPTS) + [False] * len(NEG_PROMPTS))
    if cache_path:
        np.savez(cache_path, text_emb=emb, text_is_pos=is_pos, prompts=np.array(prompts))
    return emb, is_pos, prompts


# --------------------------------------------------------------------------- helpers
def fit_logreg(X, y, C, max_iter):
    from sklearn.linear_model import LogisticRegression
    mu, sd = X.mean(0), X.std(0) + 1e-6
    clf = LogisticRegression(C=C, max_iter=max_iter, class_weight="balanced", solver="lbfgs")
    clf.fit((X - mu) / sd, y)
    return dict(mu=mu.astype(np.float32), sd=sd.astype(np.float32), w=clf.coef_[0].astype(np.float32), b=np.float32(clf.intercept_[0]))


def apply_lr(m, X):
    return ((X - m["mu"]) / m["sd"]) @ m["w"] + m["b"]


def wilson(k, n, z=1.96):
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (max(0.0, (c - h) / d), min(1.0, (c + h) / d))


def pct(k, n):
    lo, hi = wilson(k, n)
    return "%.1f%% (%d/%d, 95%% CI %.0f-%.0f%%)" % (100.0 * k / max(n, 1), k, n, 100 * lo, 100 * hi)


def weighted_quantile(v, w, q):
    o = np.argsort(v)
    v, w = v[o], w[o]
    cw = np.cumsum(w) / w.sum()
    return float(v[min(np.searchsorted(cw, q), len(v) - 1)])


def collection_similarity(Q, O, own):
    """top-1 and mean-of-top-5 similarity of every query row to the collection objects (a photo never matches its own object)."""
    top1 = np.zeros(len(Q), np.float32)
    top5 = np.zeros(len(Q), np.float32)
    k = min(5, O.shape[0])
    for s in range(0, len(Q), 2000):
        sims = Q[s:s + 2000] @ O.T
        o = own[s:s + 2000]
        m = o >= 0
        sims[np.where(m)[0], o[m]] = -1.0
        part = -np.partition(-sims, k - 1, axis=1)[:, :k]
        top1[s:s + 2000] = part.max(1)
        top5[s:s + 2000] = part.mean(1)
    return top1, top5


def auroc(y, s):
    from sklearn.metrics import roc_auc_score
    return float(roc_auc_score(y, s)) if len(set(y)) == 2 else float("nan")


# --------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bronze", default=r"D:\data\bronze\embeddings", help="Met + Cleveland fingerprints (dinov2-base.npz, clip-b16.npz)")
    ap.add_argument("--gate", default=r"D:\data\gate\embeddings", help="fingerprints of the non-Egyptian photos")
    ap.add_argument("--louvre", default="", help="optional: Louvre fingerprints (an outside test for 'Egyptian')")
    ap.add_argument("--out", default=r"D:\gold_app\gate_output")
    ap.add_argument("--text-cache", default="", help="where to keep the CLIP text embeddings (default: <out>\\clip_text_prompts.npz)")
    ap.add_argument("--cap-objects", type=int, default=4000, help="max Egyptian objects per museum used for training")
    ap.add_argument("--C", type=float, default=0.1, help="strength of the regularisation of the two logistic models")
    ap.add_argument("--iters", type=int, default=200)
    ap.add_argument("--rule", choices=["balanced", "fa"], default="balanced",
                    help="how the single cut-off is chosen: 'balanced' = best balanced accuracy (default); 'fa' = at most --fa-neg of the non-Egyptian photos may get 'egyptian'")
    ap.add_argument("--fa-neg", type=float, default=0.03, help="with --rule fa: share of non-Egyptian photos (groups weighted equally) that may get 'egyptian'")
    ap.add_argument("--seed", type=int, default=5)
    a = ap.parse_args()
    t0 = time.time()
    rng = np.random.default_rng(a.seed)
    os.makedirs(a.out, exist_ok=True)

    print("loading fingerprints ...", flush=True)
    B = load_set(a.bronze, "bronze")
    G = load_set(a.gate, "gate")
    L = load_set(a.louvre, "louvre") if a.louvre else None
    O, obj_index = build_collection(B)
    print("collection: %d objects (Met + Cleveland) | non-Egyptian photos: %d | groups: %d" % (
        len(O), int(G["valid"].sum()), len(set(G["museum"][G["valid"]]))), flush=True)

    # ---- one table of training rows
    parts = []
    for S in [B] + ([L] if L else []):
        rows = sample_objects(S, rng, a.cap_objects)
        parts.append(dict(label=np.ones(len(rows), int), group=S["museum"][rows], obj=S["obj"][rows], dino=S["dino"][rows], clip=S["clip"][rows]))
    rows = np.where(G["valid"])[0]
    parts.append(dict(label=np.zeros(len(rows), int), group=G["museum"][rows], obj=G["obj"][rows], dino=G["dino"][rows], clip=G["clip"][rows]))
    y = np.concatenate([p["label"] for p in parts])
    group = np.concatenate([p["group"] for p in parts])
    obj = np.concatenate([p["obj"] for p in parts])
    DINO = np.concatenate([p["dino"] for p in parts])
    CLIP = np.concatenate([p["clip"] for p in parts])
    neg_groups = sorted(set(group[y == 0]))
    pos_groups = sorted(set(group[y == 1]))
    if len(neg_groups) < 3:
        raise SystemExit("Only %d non-Egyptian groups found; at least 3 are needed for leave-one-group-out." % len(neg_groups))
    print("rows: %d Egyptian (%s) | %d not Egyptian (%d groups)" % (
        int((y == 1).sum()), ", ".join("%s %d" % (g, int(((group == g) & (y == 1)).sum())) for g in pos_groups), int((y == 0).sum()), len(neg_groups)), flush=True)

    # ---- signal D (collection) and B (zero-shot)
    own = np.array([obj_index.get(o, -1) if (yy == 1 and g in ("met", "cleveland")) else -1 for o, yy, g in zip(obj, y, group)])
    top1, top5 = collection_similarity(DINO, O, own)
    text_emb, text_is_pos, prompts = text_embeddings(a.text_cache or os.path.join(a.out, "clip_text_prompts.npz"))
    zs, _, _ = zero_shot(CLIP, text_emb, text_is_pos, LOGIT_SCALE)

    # ---- folds: every non-Egyptian group is one fold; Egyptian objects are spread over the same folds
    nf = len(neg_groups)
    fold = np.full(len(y), -1)
    for i, g in enumerate(neg_groups):
        fold[(y == 0) & (group == g)] = i
    pos_objs = sorted(set(obj[y == 1]))
    perm = rng.permutation(len(pos_objs))
    fo = {o: int(perm[i] % nf) for i, o in enumerate(pos_objs)}
    fold[y == 1] = [fo[o] for o in obj[y == 1]]

    # ---- out-of-fold scores of A and C
    A = np.zeros(len(y), np.float32)
    C = np.zeros(len(y), np.float32)
    print("leave-one-group-out fits (%d folds x 2 models) ..." % nf, flush=True)
    for f in range(nf):
        tr, te = fold != f, fold == f
        A[te] = apply_lr(fit_logreg(DINO[tr], y[tr], a.C, a.iters), DINO[te])
        C[te] = apply_lr(fit_logreg(CLIP[tr], y[tr], a.C, a.iters), CLIP[te])
        print("  fold %2d/%d  held out: %-28s %.0f s" % (f + 1, nf, neg_groups[f], time.time() - t0), flush=True)
    X = np.stack([A, zs, C, top1, top5], 1).astype(np.float32)

    # ---- stacker, evaluated leave-one-group-out as well
    def fit_stack(rows, cols):
        m = fit_logreg(X[rows][:, cols], y[rows], 1.0, 300)
        return m

    def stack_oof(cols):
        p = np.zeros(len(y), np.float32)
        for f in range(nf):
            tr, te = fold != f, fold == f
            m = fit_stack(np.where(tr)[0], cols)
            p[te] = sigmoid(apply_lr(m, X[te][:, cols]))
        return p

    names = SIGNALS
    variants = [("A only (DINOv2 check)", [0]), ("B only (CLIP zero-shot)", [1]), ("C only (CLIP check)", [2]), ("D only (collection distance)", [3, 4]),
                ("A + C", [0, 2]), ("A + B + C", [0, 1, 2]), ("A + B + C + D (final)", [0, 1, 2, 3, 4])]
    abl = []
    p_final = None
    for label, cols in variants:
        p = stack_oof(cols)
        per = []
        for g in neg_groups:
            sel = (y == 1) | ((y == 0) & (group == g))
            per.append(auroc(y[sel], p[sel]))
        abl.append((label, float(np.nanmean(per)), float(np.nanmin(per)), neg_groups[int(np.nanargmin(per))]))
        if len(cols) == 5:
            p_final = p
    print("ablation done (%.0f s)" % (time.time() - t0), flush=True)

    # ---- ONE cut-off from the held-out probabilities (no "unsure" zone: the answer is yes or no)
    ppos = p_final[y == 1]
    w_neg = np.zeros(len(y))
    for g in neg_groups:
        m = (y == 0) & (group == g)
        w_neg[m] = 1.0 / m.sum()                                    # every group counts the same, big or small
    pn, wn = p_final[y == 0], w_neg[y == 0]
    gneg = {g: p_final[(y == 0) & (group == g)] for g in neg_groups}

    def rates(th):
        """real Egyptian accepted, non-Egyptian rejected (groups weighted equally), balanced accuracy, (worst non-Egyptian group wrongly accepted, its name)."""
        tpr = float((ppos >= th).mean())
        tnr = float((wn * (pn < th)).sum() / wn.sum())
        worst = max((float((v >= th).mean()), g) for g, v in gneg.items())
        return tpr, tnr, 0.5 * (tpr + tnr), worst

    grid = np.unique(np.quantile(p_final, np.linspace(0.0, 1.0, 1001)))
    bal_scores = np.array([rates(th)[2] for th in grid])
    best_ix = np.flatnonzero(bal_scores >= bal_scores.max() - 1e-12)
    t_in = float(grid[best_ix[len(best_ix) // 2]])                # best balance when the Egyptian photos come from the SAME museums as the training ones

    # ---- outside test: leave one Egyptian museum out
    # The museum is removed from EVERYTHING: the two logistic models, the 5 numbers of the stacker, and the collection the
    # distance signal looks at. (Only the cut-off was chosen with all the data.)
    ext_p, ext_X = {}, {}
    neg_museum = np.array(["cleveland" if g.startswith("cleveland") else "met" if g.startswith("met_") else g for g in group])
    for mus in [g for g in pos_groups if g != "met"]:
        te = (y == 1) & (group == mus)
        tr = ~te & ~((y == 0) & (neg_museum == mus))             # the museum's non-Egyptian photos leave too: no hint of its photo style is left
        a_m = fit_logreg(DINO[tr], y[tr], a.C, a.iters)
        c_m = fit_logreg(CLIP[tr], y[tr], a.C, a.iters)
        O_m, idx_m = build_collection(B, exclude_museum=mus)
        own_m = np.array([idx_m.get(o, -1) if (yy == 1 and g in ("met", "cleveland")) else -1 for o, yy, g in zip(obj, y, group)])
        t1m, t5m = collection_similarity(DINO, O_m, own_m)
        Xm = X.copy()
        Xm[:, 3], Xm[:, 4] = t1m, t5m
        Xm[te, 0], Xm[te, 2] = apply_lr(a_m, DINO[te]), apply_lr(c_m, CLIP[te])
        st = fit_logreg(Xm[tr], y[tr], 1.0, 300)
        ext_p[mus] = sigmoid(apply_lr(st, Xm[te]))
        ext_X[mus] = Xm[te].copy()                               # the 5 signals of this museum's photos as a model that never saw it gets them
        print("  outside test, %s held out: %d photos scored" % (mus, int(te.sum())), flush=True)

    # ---- the cut-off. Photos from a museum the model never saw are the REALISTIC case (a user's photo comes from anywhere),
    #      so with --rule balanced that case counts as much as the same-museum photos.
    def unseen_rate(th):
        return float(np.mean([(v >= th).mean() for v in ext_p.values()])) if ext_p else None

    def realistic_balance(th):
        tpr, tnr, _, _ = rates(th)
        u = unseen_rate(th)
        return 0.5 * ((tpr if u is None else 0.5 * (tpr + u)) + tnr)

    real_scores = np.array([realistic_balance(th) for th in grid])
    rb = np.flatnonzero(real_scores >= real_scores.max() - 1e-12)
    t_real = float(grid[rb[len(rb) // 2]])
    t = t_real if a.rule == "balanced" else weighted_quantile(pn, wn, 1.0 - a.fa_neg)
    kind = outcome(p_final, t)
    ext = []
    for mus, pe in ext_p.items():
        ke = outcome(pe, t)
        ext.append((mus, len(pe), int((ke == "egyptian").sum()), int((ke == "outside").sum())))
        print("  at the cut-off %.3f, %s held out: egyptian %d | outside %d" % (t, mus, ext[-1][2], ext[-1][3]), flush=True)
    sweep = [("chosen", t)]
    if abs(t_in - t) > 1e-9:
        sweep.append(("best balance if only the same museums counted", t_in))
    sweep += [("at most %.0f%% of the non-Egyptian accepted" % (100 * fa), weighted_quantile(pn, wn, 1.0 - fa)) for fa in (0.01, 0.03, 0.05, 0.10, 0.20)]
    sweep += [("fixed cut-off %.2f" % f, f) for f in (0.05, 0.10, 0.20, 0.30, 0.50)]
    sweep = [(lab, th) + rates(th)[:2] + (unseen_rate(th), realistic_balance(th), rates(th)[3]) for lab, th in sweep]
    final_stack = fit_stack(np.arange(len(y)), [0, 1, 2, 3, 4])
    if ext_X:
        np.savez(os.path.join(a.out, "egypt_gate_shift.npz"), **ext_X)       # for experiments: signals of never-seen museums

    # ---- final models on everything
    a_f = fit_logreg(DINO, y, a.C, a.iters)
    c_f = fit_logreg(CLIP, y, a.C, a.iters)
    meta = dict(built=time.strftime("%Y-%m-%d %H:%M:%S"), rows_pos=int((y == 1).sum()), rows_neg=int((y == 0).sum()), pos_groups=pos_groups, neg_groups=neg_groups,
                rule=a.rule, fa_neg=a.fa_neg, t=float(t), C=a.C)
    np.savez(os.path.join(a.out, "egypt_gate.npz"),
             a_mu=a_f["mu"], a_sd=a_f["sd"], a_w=a_f["w"], a_b=a_f["b"], c_mu=c_f["mu"], c_sd=c_f["sd"], c_w=c_f["w"], c_b=c_f["b"],
             text_emb=text_emb, text_is_pos=text_is_pos, prompts=np.array(prompts), logit_scale=np.float32(LOGIT_SCALE),
             s_mu=final_stack["mu"], s_sd=final_stack["sd"], s_w=final_stack["w"], s_b=final_stack["b"],
             t=np.float32(t),
             d1_ref=np.sort(top1[y == 1])[::max(1, int((y == 1).sum() / 2000))].astype(np.float32), meta_json=np.array(json.dumps(meta)))

    # ---- reports
    rows_csv = []
    L_ = ["# Egyptian check (gate): results", "", "Built %s. Everything below is measured on photos the model did NOT see when it scored them." % meta["built"], "",
          "## Data", "", "| | photos |", "|---|---|"]
    for g in pos_groups:
        L_.append("| Egyptian: %s | %d |" % (g, int(((y == 1) & (group == g)).sum())))
    for g in neg_groups:
        L_.append("| Not Egyptian: %s | %d |" % (g, int(((y == 0) & (group == g)).sum())))
    L_ += ["", "## What each signal adds (leave-one-group-out)", "",
           "AUROC of 'Egyptian piece' against one non-Egyptian group, averaged over the groups. 1.00 = perfect, 0.50 = coin flip. 'Worst group' is the hardest group.", "",
           "| signals | mean AUROC | worst group | which |", "|---|---|---|---|"]
    for lab, m_, mn, wg in abl:
        L_.append("| %s | %.3f | %.3f | %s |" % (lab, m_, mn, wg))
    tpr0, tnr0, bal0, (wr0, wg0) = rates(t)
    L_ += ["", "## The answer: one cut-off", "",
           "* `egyptian` when p >= %.3f, otherwise `outside`. There is no 'unsure'." % t,
           "* rule: " + ("the cut-off with the best balance between the two kinds of mistake; the Egyptian side counts the same-museum photos and the never-seen-museum photos half each, and every non-Egyptian group counts the same" if a.rule == "balanced"
                         else "at most %.0f%% of the non-Egyptian photos (groups weighted equally) may get 'egyptian'" % (100 * a.fa_neg)),
           "* on photos the models had not seen, from the SAME museums as the training photos: real Egyptian pieces accepted **%s**" % pct(int((ppos >= t).sum()), len(ppos)),
           ("* on photos from a museum the models NEVER saw: real Egyptian pieces accepted **%.1f%%** (average over the held-out museums). This is the number to expect for a photo from anywhere." % (100 * unseen_rate(t))) if ext_p else "* (no second Egyptian museum, so no test on a museum the models never saw)",
           "* non-Egyptian photos rejected **%.1f%%** (average over the groups); balanced accuracy **%.1f%%** (same museums only)" % (100 * tnr0, 100 * bal0),
           "* the hardest non-Egyptian group (%s) is wrongly accepted %.0f%% of the time" % (wg0, 100 * wr0), "",
           "## How strict should 'egyptian' be?", "",
           "The same held-out scores with the cut-off moved. A higher cut-off rejects more non-Egyptian photos, and also more real Egyptian pieces. 'Realistic accuracy' = the average of (Egyptian accepted, same museums + never-seen museum half each) and (non-Egyptian rejected).", "",
           "| rule | cut-off p | Egyptian accepted (same museums) | Egyptian accepted (museum never seen) | non-Egyptian rejected | realistic accuracy | hardest group wrongly accepted |", "|---|---|---|---|---|---|---|"]
    for lab, th, tp_, tn_, un_, rb_, (wr, wg) in sweep:
        L_.append("| %s | %.3f | %.1f%% | %s | %.1f%% | %.1f%% | %.0f%% (%s) |" % (lab, th, 100 * tp_, "-" if un_ is None else "%.1f%%" % (100 * un_), 100 * tn_, 100 * rb_, 100 * wr, wg))
    L_ += ["", "## Where the non-Egyptian photos land (held-out)", "", "| group | outside (right) | egyptian (mistake) |", "|---|---|---|"]
    for g in neg_groups:
        m = (y == 0) & (group == g)
        n = int(m.sum())
        ko = (int((kind[m] == "outside").sum()), int((kind[m] == "egyptian").sum()))
        L_.append("| %s | %s | %s |" % (g, pct(ko[0], n), pct(ko[1], n)))
        rows_csv.append([g, "not_egyptian", n, ko[0], ko[1]])
    L_ += ["", "## Where the Egyptian photos land (held-out by object)", "", "| group | egyptian (right) | outside (mistake) |", "|---|---|---|"]
    for g in pos_groups:
        m = (y == 1) & (group == g)
        n = int(m.sum())
        ko = (int((kind[m] == "egyptian").sum()), int((kind[m] == "outside").sum()))
        L_.append("| %s | %s | %s |" % (g, pct(ko[0], n), pct(ko[1], n)))
        rows_csv.append([g, "egyptian", n, ko[0], ko[1]])
    if ext:
        L_ += ["", "## A whole Egyptian museum the model never saw", "",
               "The two models, the stacker and the collection the distance signal looks at are all rebuilt WITHOUT this museum, then asked about its photos. This is the closest thing to 'a new photo from somewhere else'. Its non-Egyptian photos (for example the other departments of the same museum) are left out of the training too, so nothing about how that museum takes photographs is known. (The cut-off above is the only thing chosen with these photos.)", "",
               "| museum held out | egyptian (right) | outside (mistake) |", "|---|---|---|"]
        for mus, n, e, o in ext:
            L_.append("| %s | %s | %s |" % (mus, pct(e, n), pct(o, n)))
            rows_csv.append([mus + " (museum held out)", "egyptian", n, e, o])
    L_ += ["", "## Limits (to say out loud)", "",
           "* A photo of a pyramid, a temple or a tourist scene is Egyptian but not a museum piece: the check looks for museum pieces.",
           "* Greek, Roman, Coptic, Near Eastern and Egyptian-style objects are the hardest cases: see the group table above.",
           "* The groups are from three museums and Commons; photos from a very different source can behave differently.",
           "* With no 'unsure' answer, every photo the models are unsure about is forced into yes or no. Those are counted as mistakes in the tables above.",
           "* The cut-off is written in 'The answer: one cut-off' and can be moved with --rule fa --fa-neg."]
    with open(os.path.join(a.out, "egypt_gate_report.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L_) + "\n")
    with open(os.path.join(a.out, "egypt_gate_ablation.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["signals", "mean_auroc", "worst_auroc", "worst_group"])
        w.writerows([[lab, "%.4f" % m_, "%.4f" % mn, wg] for lab, m_, mn, wg in abl])
    with open(os.path.join(a.out, "egypt_gate_groups.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["group", "truth", "photos", "n_right", "n_wrong"])
        w.writerows(rows_csv)
    pd.DataFrame(dict(group=group, label=y, obj=obj, A=A, B=zs, C=C, top1=top1, top5=top5, p=p_final, outcome=kind)).to_csv(
        os.path.join(a.out, "egypt_gate_oof.csv"), index=False, encoding="utf-8-sig")
    print("\n".join(L_))
    print("\nDone in %.0f s. Saved to %s" % (time.time() - t0, a.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
