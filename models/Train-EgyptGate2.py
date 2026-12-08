#!/usr/bin/env python3
r"""
Train-EgyptGate2.py   (Python 3.8+; numpy, pandas, scikit-learn.  No torch: the text and photo fingerprints are made before.)

The "is this an Egyptian museum piece?" check, version 2.  It replaces the DINOv2 check and the CLIP check (which learned
how a museum takes photographs, and failed on a museum they had not seen) with what generalises:

  Z  description match   a big CLIP model (L/14) compares the photo with ~250 written descriptions ("an ancient Egyptian
                         ushabti figure", "a Greek vase", "a photo of a cat" ...). Nothing here is trained on our photos.
  D  collection          how close the photo is to the nearest objects of OUR collection (DINOv2 fingerprints; top-1 and
                         mean of top-5).  A photo never matches its own object.

A tiny stacker (3 numbers in, 1 probability out) combines them, and ONE cut-off gives the answer: egyptian / outside.
There is no "unsure".

HOW IT IS TESTED (the part that matters)
  * Each Egyptian museum (Met, Cleveland, Louvre ...) is held out in turn: the stacker AND the collection are rebuilt
    without it, then it is asked about its own photos.  This is "a photo from a museum the model never saw".
  * Each non-Egyptian group (Greek & Roman, Near Eastern, Islamic, ..., everyday Commons photos) is held out in turn.
  * The cut-off is chosen on those held-out numbers only: the best balance between "real Egyptian pieces accepted"
    (average over the held-out museums) and "non-Egyptian photos rejected" (every group counts the same).

INPUTS (all made by Embed-Images.py; see the defaults)
  --egypt     folder with <clip>.npz + <clip>_index.csv for the Egyptian photos (Met, Cleveland, Louvre rows)
  --dino      folders with dinov2-base.npz + index for those same photos (matched by file name), several allowed
  --bronze    folder with dinov2-base.npz + clip-b16.npz of ALL Met + Cleveland photos: the collection the Viewer uses
  --gate      folder with dinov2-base.npz + <clip>.npz of the non-Egyptian photos (one "museum" = one group)
  --prompts   prompt_bank_*.npz from Make-PromptBank.py (must be made with the same CLIP model as --clip)

RUN (PowerShell):
    py -3.14 Train-EgyptGate2.py
Writes to --out: egypt_gate.npz, egypt_gate_report.md, egypt_gate_groups.csv, egypt_gate_ablation.csv, egypt_gate_oof.csv
"""
import argparse
import csv
import importlib.util
import json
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
_spec = importlib.util.spec_from_file_location("tg1", os.path.join(HERE, "Train-EgyptGate.py"))
tg = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tg)                       # the helpers of version 1: logistic fit, collection, Wilson interval ...
import EgyptGate as eg                             # noqa: E402

FEATURES = ["Z description match", "D top-1 closeness", "D top-5 closeness"]


def read_index(path):
    return pd.read_csv(path, encoding="utf-8-sig", dtype={"object_key": str, "md5": str})


def dino_fp(path):
    d = np.load(path)
    return tg.l2(np.hstack([tg.l2(d["cls"]), tg.l2(d["mean"])]))


def align_dino(files, folders):
    """DINOv2 fingerprint for every file name, searched in several folders. Returns (array, found-mask)."""
    out = np.zeros((len(files), 1536), np.float32)
    have = np.zeros(len(files), bool)
    for fo in folders:
        p = os.path.join(fo, "dinov2-base.npz")
        if not os.path.exists(p) or have.all():
            continue
        fp = dino_fp(p)
        pos = {f: i for i, f in enumerate(read_index(os.path.join(fo, "dinov2-base_index.csv"))["file"].values)}
        for r, f in enumerate(files):
            if not have[r] and f in pos:
                out[r] = fp[pos[f]]
                have[r] = True
    return out, have


def load_egypt(folder, clip, dino_folders, max_per_museum):
    z = np.load(os.path.join(folder, clip + ".npz"))
    ix = read_index(os.path.join(folder, clip + "_index.csv"))
    emb = tg.l2(z["emb"])
    md5 = ix["md5"].fillna("").astype(str).values
    obj = (ix["museum"].astype(str) + "|" + ix["object_key"].astype(str)).values
    shared = pd.Series(md5).map(pd.Series(obj).groupby(md5).nunique()).values > 1
    ok = (ix["ok"].astype(int).values == 1) & (md5 != "") & ~shared
    dino, have = align_dino(ix["file"].values, dino_folders)
    keep = np.where(ok & have)[0]
    rng = np.random.default_rng(1)
    museum = ix["museum"].astype(str).values
    if max_per_museum:
        sel = []
        for m in sorted(set(museum[keep])):
            r = keep[museum[keep] == m]
            sel.append(r if len(r) <= max_per_museum else rng.choice(r, max_per_museum, replace=False))
        keep = np.sort(np.concatenate(sel))
    return dict(clip=emb[keep], dino=dino[keep], museum=museum[keep], obj=obj[keep])


def load_collection(folder):
    """The collection the Viewer looks at. Version 2 only needs the DINOv2 fingerprints (the CLIP signal looks at the photo alone),
    so a merged folder that has no clip-b16.npz is fine (version 1's tg.load_set wanted both)."""
    d = np.load(os.path.join(folder, "dinov2-base.npz"))
    ix = read_index(os.path.join(folder, "dinov2-base_index.csv"))
    if len(ix) != len(d["cls"]):
        raise SystemExit("%s: the DINOv2 index has %d rows but the fingerprints %d." % (folder, len(ix), len(d["cls"])))
    obj = (ix["museum"].astype(str) + "|" + ix["object_key"].astype(str)).values
    md5 = ix["md5"].fillna("").astype(str).values
    ok = (ix["ok"].astype(int).values == 1) & (md5 != "")
    shared = pd.Series(md5).map(pd.Series(obj).groupby(md5).nunique()).values > 1      # same rule as the Viewer
    return dict(name="collection", dino=dino_fp(os.path.join(folder, "dinov2-base.npz")), obj=obj, museum=ix["museum"].astype(str).values,
                view=ix["view_no"].fillna(1).astype(int).values, valid=ok & ~shared)


def load_negatives(folder, clip):
    ix = read_index(os.path.join(folder, clip + "_index.csv"))
    ix2 = read_index(os.path.join(folder, "dinov2-base_index.csv"))
    if len(ix) != len(ix2) or not (ix["file"].values == ix2["file"].values).all():
        raise SystemExit("%s: the DINOv2 and the %s files do not describe the same photos in the same order. "
                         "Run Embed-Images.py with the same --jobs / --root for both models." % (folder, clip))
    emb = tg.l2(np.load(os.path.join(folder, clip + ".npz"))["emb"])
    dino = dino_fp(os.path.join(folder, "dinov2-base.npz"))
    md5 = ix["md5"].fillna("").astype(str).values
    ok = (ix["ok"].astype(int).values == 1) & (md5 != "")
    return dict(clip=emb[ok], dino=dino[ok], group=ix["museum"].astype(str).values[ok])


def main():
    ap = argparse.ArgumentParser(description="Train the Egyptian check, version 2 (description match + collection closeness).")
    ap.add_argument("--clip", default="clip-l14", help="the CLIP model the photos and the prompts were fingerprinted with")
    ap.add_argument("--egypt", default=r"D:\data\bronze\embeddings_zs_sample")
    ap.add_argument("--dino", nargs="*", default=[r"D:\data\bronze\embeddings", r"D:\data\bronze\embeddings_louvre_partial"])
    ap.add_argument("--bronze", default=r"D:\data\bronze\embeddings", help="the collection: a folder with dinov2-base.npz + index (Met + Cleveland, or the merged Met + Cleveland + Louvre folder)")
    ap.add_argument("--collection", nargs="*", default=["met", "cleveland"], help="museums that are in --bronze (add louvre when --bronze is the merged folder)")
    ap.add_argument("--gate", default=r"D:\data\gate\embeddings")
    ap.add_argument("--prompts", default=r"D:\data\gate\prompt_bank_l14.npz")
    ap.add_argument("--out", default=r"D:\gold_app\gate_output")
    ap.add_argument("--scale", type=float, default=50.0, help="CLIP logit scale for the description match (50 generalised better than 100)")
    ap.add_argument("--max-per-museum", type=int, default=0, help="use at most this many Egyptian photos per museum (0 = all)")
    ap.add_argument("--rule", choices=["balanced", "fa"], default="balanced",
                    help="how the single cut-off is chosen: 'balanced' = best balance (default); 'fa' = at most --fa-neg of the non-Egyptian photos may get 'egyptian'")
    ap.add_argument("--fa-neg", type=float, default=0.05)
    ap.add_argument("--min-museum-photos", type=int, default=200, help="a museum with fewer photos is not used")
    a = ap.parse_args()
    t0 = time.time()
    os.makedirs(a.out, exist_ok=True)

    # ---------------------------------------------------------------- load
    pz = np.load(a.prompts, allow_pickle=False)
    T, is_pos, prompts = pz["text_emb"].astype(np.float32), pz["text_is_pos"].astype(bool), [str(s) for s in pz["prompts"]]
    P = load_egypt(a.egypt, a.clip, a.dino, a.max_per_museum)
    N = load_negatives(a.gate, a.clip)
    if P["clip"].shape[1] != T.shape[1] or N["clip"].shape[1] != T.shape[1]:
        raise SystemExit("The prompts have %d numbers per text, the %s photo fingerprints %d: make the prompt bank with the same --hf model." % (T.shape[1], a.clip, P["clip"].shape[1]))
    museums = [m for m in sorted(set(P["museum"])) if (P["museum"] == m).sum() >= a.min_museum_photos]
    keep = np.isin(P["museum"], museums)
    P = {k: v[keep] for k, v in P.items()}
    groups = sorted(set(N["group"]))
    if len(museums) < 2 or len(groups) < 3:
        raise SystemExit("Need at least 2 Egyptian museums and 3 non-Egyptian groups (found %d and %d)." % (len(museums), len(groups)))
    print("Egyptian photos: %s" % {m: int((P["museum"] == m).sum()) for m in museums}, flush=True)
    print("Non-Egyptian photos: %s" % {g: int((N["group"] == g).sum()) for g in groups}, flush=True)
    Bset = load_collection(a.bronze)                               # the collection the Viewer looks at (Met + Cleveland, and the Louvre once it is merged in)
    in_coll = tuple(m.lower() for m in a.collection)               # museums whose objects are in that collection: a held-out one is taken out of it, and a photo never matches its own object
    missing = [m for m in in_coll if not (Bset["museum"] == m).any()]
    if missing:
        raise SystemExit("--collection names %s but %s has no photos of it. Merge the fingerprints first (Merge-Embeddings.py) or leave the name out." % (missing, a.bronze))
    extra = sorted(set(Bset["museum"][Bset["valid"]]) - set(in_coll))
    if extra:
        raise SystemExit("%s also holds photos of %s: add them to --collection (otherwise a photo could be matched with its own object, and the held-out test would leak)." % (a.bronze, extra))
    print("Collection: %s" % {m: int(len(set(Bset["obj"][Bset["valid"] & (Bset["museum"] == m)]))) for m in sorted(set(Bset["museum"]))}, "objects", flush=True)

    Zp = eg.zero_shot(P["clip"], T, is_pos, a.scale)[0].astype(np.float32)
    Zn = eg.zero_shot(N["clip"], T, is_pos, a.scale)[0].astype(np.float32)
    y_pos = np.ones(len(Zp))
    ng = N["group"]

    def collection_for(exclude):
        O, idx = tg.build_collection(Bset, exclude_museum=exclude)
        own = np.array([idx.get(o, -1) if m in in_coll else -1 for o, m in zip(P["obj"], P["museum"])])
        t1p, t5p = tg.collection_similarity(P["dino"], O, own)
        t1n, t5n = tg.collection_similarity(N["dino"], O, np.full(len(Zn), -1))
        return np.c_[Zp, t1p, t5p].astype(np.float32), np.c_[Zn, t1n, t5n].astype(np.float32), O

    Xp_full, Xn_full, O_full = collection_for(None)
    print("collection signals done (%.0f s)" % (time.time() - t0), flush=True)

    def fit(Xp, Xn, cols):
        X = np.vstack([Xp[:, cols], Xn[:, cols]])
        y = np.r_[np.ones(len(Xp)), np.zeros(len(Xn))]
        return tg.fit_logreg(X, y, 1.0, 300)

    # ---------------------------------------------------------------- non-Egyptian groups held out one by one
    wn = np.zeros(len(ng))
    for g in groups:
        m = ng == g
        wn[m] = 1.0 / m.sum()                                       # every group counts the same, big or small
    variants = [("Z only (description match)", [0]), ("D only (collection closeness)", [1, 2]), ("Z + D (final)", [0, 1, 2])]
    pn_by = {}                                                      # variant -> p of every non-Egyptian photo, from a model that never saw its group
    for lab, cols in variants:
        pn = np.zeros(len(ng))
        for g in groups:
            m = ng == g
            st = fit(Xp_full, Xn_full[~m], cols)
            pn[m] = tg.sigmoid(tg.apply_lr(st, Xn_full[m][:, cols]))
        pn_by[lab] = pn
    # ---------------------------------------------------------------- Egyptian museums held out one by one (stacker AND collection rebuilt without it)
    pp_by = {lab: {} for lab, _ in variants}
    for mus in museums:
        te = P["museum"] == mus
        Xp_m, Xn_m, _ = collection_for(mus if mus in in_coll else None)
        for lab, cols in variants:
            st = fit(Xp_m[~te], Xn_m, cols)
            pp_by[lab][mus] = tg.sigmoid(tg.apply_lr(st, Xp_m[te][:, cols]))
        print("  held out %s: %d photos (%.0f s)" % (mus, int(te.sum()), time.time() - t0), flush=True)

    final = "Z + D (final)"
    pn, pp = pn_by[final], pp_by[final]

    # ---------------------------------------------------------------- ablation: how well does each evidence separate a never-seen museum from each group
    abl = []
    for lab, _ in variants:
        per = []
        for mus in museums:
            for g in groups:
                s_ = pp_by[lab][mus]
                n_ = pn_by[lab][ng == g]
                per.append(tg.auroc(np.r_[np.zeros(len(n_)), np.ones(len(s_))], np.r_[n_, s_]))
        per = np.array(per).reshape(len(museums), len(groups))
        abl.append((lab, float(per.mean()), float(per.mean(0).min()), groups[int(per.mean(0).argmin())]))

    # ---------------------------------------------------------------- the one cut-off
    def tnr(th):
        return float((wn * (pn < th)).sum() / wn.sum())

    def recall(th):
        return float(np.mean([(v >= th).mean() for v in pp.values()]))

    def worst(th):
        return max((float((pn[ng == g] >= th).mean()), g) for g in groups)

    grid = np.unique(np.quantile(np.r_[pn, np.concatenate(list(pp.values()))], np.linspace(0, 1, 1001)))
    bal = np.array([0.5 * (recall(th) + tnr(th)) for th in grid])
    best = np.flatnonzero(bal >= bal.max() - 1e-12)
    t_bal = float(grid[best[len(best) // 2]])
    t = t_bal if a.rule == "balanced" else tg.weighted_quantile(pn, wn, 1.0 - a.fa_neg)
    sweep = [("chosen", t)]
    sweep += [("at most %.0f%% of the non-Egyptian accepted" % (100 * fa), tg.weighted_quantile(pn, wn, 1.0 - fa)) for fa in (0.02, 0.05, 0.10, 0.20)]
    sweep += [("fixed cut-off %.2f" % f, f) for f in (0.10, 0.25, 0.50, 0.75)]
    sweep = [(lab, th, recall(th), tnr(th), 0.5 * (recall(th) + tnr(th)), worst(th)) for lab, th in sweep]

    # ---------------------------------------------------------------- final model on everything
    st_f = fit(Xp_full, Xn_full, [0, 1, 2])
    d1_ref = np.sort(Xp_full[:, 1])[::max(1, len(Xp_full) // 2000)].astype(np.float32)
    meta = dict(design="v2", built=time.strftime("%Y-%m-%d %H:%M:%S"), clip_model=a.clip, rows_pos=int(len(Zp)), rows_neg=int(len(Zn)), n_prompts=len(prompts),
                pos_groups=museums, neg_groups=groups, collection=list(in_coll), rule=a.rule, fa_neg=a.fa_neg, t=float(t), scale=a.scale, features=FEATURES)
    np.savez(os.path.join(a.out, "egypt_gate.npz"),
             text_emb=T, text_is_pos=is_pos, prompts=np.array(prompts), logit_scale=np.float32(a.scale),
             s_mu=st_f["mu"], s_sd=st_f["sd"], s_w=st_f["w"], s_b=st_f["b"], t=np.float32(t), d1_ref=d1_ref, meta_json=np.array(json.dumps(meta)))

    # ---------------------------------------------------------------- reports
    pct = tg.pct
    kind_n = eg.outcome(pn, t)
    rows_csv, L = [], ["# Egyptian check, version 2: results", "",
                       "Built %s. Everything below is measured on photos the model did NOT see when it scored them." % meta["built"], "",
                       "The check = a %s description match (%d written descriptions, nothing trained on our photos) + how close the photo is to our collection. One cut-off, no 'unsure'." % (a.clip, len(prompts)), "",
                       "## Data", "", "| | photos |", "|---|---|"]
    for m in museums:
        L.append("| Egyptian: %s | %d |" % (m, int((P["museum"] == m).sum())))
    for g in groups:
        L.append("| Not Egyptian: %s | %d |" % (g, int((ng == g).sum())))
    L += ["", "## What each kind of evidence adds", "",
          "AUROC of 'Egyptian' against a non-Egyptian group, for photos of a museum the model never saw, averaged over museums and groups. 1.00 = perfect, 0.50 = coin flip. 'Hardest group' is the group that is hardest on average.", "",
          "| evidence | mean AUROC | hardest group | which |", "|---|---|---|---|"]
    for lab, m_, mn, wg in abl:
        L.append("| %s | %.3f | %.3f | %s |" % (lab, m_, mn, wg))
    rb, tn0, (wr0, wg0) = recall(t), tnr(t), worst(t)
    L += ["", "## The answer: one cut-off", "",
          "* `egyptian` when p >= %.3f, otherwise `outside`. There is no 'unsure'." % t,
          "* rule: " + ("the cut-off with the best balance between the two kinds of mistake (Egyptian side = average over the held-out museums; every non-Egyptian group counts the same)" if a.rule == "balanced"
                        else "at most %.0f%% of the non-Egyptian photos (groups weighted equally) may get 'egyptian'" % (100 * a.fa_neg)),
          "* real Egyptian pieces from a museum the model never saw, accepted: **%.1f%%** (average over %s)" % (100 * rb, ", ".join(museums)),
          "* non-Egyptian photos rejected: **%.1f%%** (average over the groups)" % (100 * tn0),
          "* balanced accuracy: **%.1f%%**" % (100 * 0.5 * (rb + tn0)),
          "* the hardest non-Egyptian group (%s) is wrongly accepted %.0f%% of the time" % (wg0, 100 * wr0), "",
          "## How strict should 'egyptian' be?", "",
          "The same held-out scores with the cut-off moved. A higher cut-off rejects more non-Egyptian photos, and also more real Egyptian pieces.", "",
          "| rule | cut-off p | Egyptian accepted (museum never seen) | non-Egyptian rejected | balanced accuracy | hardest group wrongly accepted |", "|---|---|---|---|---|---|"]
    for lab, th, rc, tn_, bl_, (wr, wg) in sweep:
        L.append("| %s | %.3f | %.1f%% | %.1f%% | %.1f%% | %.0f%% (%s) |" % (lab, th, 100 * rc, 100 * tn_, 100 * bl_, 100 * wr, wg))
    L += ["", "## Where the non-Egyptian photos land", "", "| group | outside (right) | egyptian (mistake) |", "|---|---|---|"]
    for g in groups:
        m = ng == g
        n = int(m.sum())
        ko = (int((kind_n[m] == "outside").sum()), int((kind_n[m] == "egyptian").sum()))
        L.append("| %s | %s | %s |" % (g, pct(ko[0], n), pct(ko[1], n)))
        rows_csv.append([g, "not_egyptian", n, ko[0], ko[1]])
    L += ["", "## Where the Egyptian photos land (the museum held out: never seen by the model)", "", "| museum | egyptian (right) | outside (mistake) |", "|---|---|---|"]
    for m in museums:
        v = pp[m]
        n, e = len(v), int((v >= t).sum())
        L.append("| %s | %s | %s |" % (m, pct(e, n), pct(n - e, n)))
        rows_csv.append([m + " (museum held out)", "egyptian", n, e, n - e])
    L += ["", "## Limits (to say out loud)", "",
          "* A photo of a pyramid, a temple or a tourist scene is Egyptian but not a museum piece: the check looks for museum pieces.",
          "* Greek, Roman, Near Eastern and Egyptian-style objects are the hardest cases: see the group table above.",
          "* Most of the non-Egyptian photos are museum objects of other cultures (the hardest kind). Everyday photos (people, animals, cars) are easier, but only %d of them were tested." % int((ng == "commons_random").sum()),
          "* The Egyptian photos come from %d museums (%s); a photo from a very different source can behave differently." % (len(museums), ", ".join(museums)),
          "* With no 'unsure' answer, every photo the model is unsure about is forced into yes or no. Those are counted as mistakes above.",
          "* The cut-off can be moved with --rule fa --fa-neg."]
    with open(os.path.join(a.out, "egypt_gate_report.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    with open(os.path.join(a.out, "egypt_gate_ablation.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["signals", "mean_auroc", "worst_auroc", "worst_group"])
        w.writerows([[lab, "%.4f" % m_, "%.4f" % mn, wg] for lab, m_, mn, wg in abl])
    with open(os.path.join(a.out, "egypt_gate_groups.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["group", "truth", "photos", "n_right", "n_wrong"])
        w.writerows(rows_csv)
    oof = [dict(group=g, label=0, Z=float(Xn_full[i, 0]), top1=float(Xn_full[i, 1]), top5=float(Xn_full[i, 2]), p=float(pn[i]), outcome=str(kind_n[i])) for i, g in enumerate(ng)]
    for m in museums:
        te = np.where(P["museum"] == m)[0]
        ke = eg.outcome(pp[m], t)
        oof += [dict(group=m, label=1, Z=float(Xp_full[i, 0]), top1=float(Xp_full[i, 1]), top5=float(Xp_full[i, 2]), p=float(p_), outcome=str(k_)) for i, p_, k_ in zip(te, pp[m], ke)]
    pd.DataFrame(oof).to_csv(os.path.join(a.out, "egypt_gate_oof.csv"), index=False, encoding="utf-8-sig")
    print("\n".join(L))
    print("\nDone in %.0f s. Saved to %s" % (time.time() - t0, a.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
