#!/usr/bin/env python3
r"""
Eval-WebSet.py       (Python 3.8+; numpy, pandas, scikit-learn.  No torch: the fingerprints are made before with Embed-Images.py)

[Egyptian check] How well does the check do on ordinary web photos (Wikimedia Commons: visitors' photos from many museums)?
This is an EXTERNAL test: nothing from this set was used to build the check or to choose its cut-off.

  web_egypt_*   Egyptian museum pieces        -> the right answer is "egyptian"
  web_other_*   Greek, Roman, Near Eastern ... -> the right answer is "outside"

It asks the deployed gate (the same code the viewer runs: EgyptGate.py + the collection closeness) about every photo and writes
  egypt_gate_web_report.md   per-group results with 95% intervals, a table of cut-offs, and the caveats
  egypt_gate_web_scores.csv  one row per photo (group, truth, p, answer, closeness, closest description)

RUN (PowerShell), after the photos were fingerprinted (see Get-CommonsSets.py):
    py -3.14 D:\gold_app\Eval-WebSet.py
"""
import argparse
import importlib.util
import json
import os
import sys

import numpy as np
import pandas as pd

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
_spec = importlib.util.spec_from_file_location("tg2", os.path.join(HERE, "Train-EgyptGate2.py"))
tg2 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tg2)
tg, eg = tg2.tg, tg2.eg


def summarise(df, t):
    """df has columns group, truth ('yes'/'no'), p. Returns per-group rows and the headline numbers at cut-off t."""
    rows = []
    for g, d in df.groupby("group"):
        n = len(d)
        acc = int((d.p >= t).sum())
        right = acc if d.truth.iloc[0] == "yes" else n - acc
        rows.append(dict(group=g, truth=d.truth.iloc[0], n=n, accepted=acc, right=right))
    r = pd.DataFrame(rows)
    yes, no = r[r.truth == "yes"], r[r.truth == "no"]
    rec = float((yes.right / yes.n).mean()) if len(yes) else float("nan")
    spec = float((no.right / no.n).mean()) if len(no) else float("nan")
    return r, rec, spec, 0.5 * (rec + spec)


def main():
    ap = argparse.ArgumentParser(description="Measure the Egyptian check on web photos (external test).")
    ap.add_argument("--gate", default=r"D:\gold_app\gate_output_v2\egypt_gate.npz")
    ap.add_argument("--web", default=r"D:\data\gate\embeddings_web", help="folder with dinov2-base.npz and <clip>.npz (+ _index.csv) of the web photos")
    ap.add_argument("--bronze", default=r"D:\data\bronze\embeddings", help="Met + Cleveland fingerprints: the collection the viewer uses")
    ap.add_argument("--out", default=r"D:\gold_app\gate_output_v2")
    ap.add_argument("--yes-prefix", default="web_egypt")
    ap.add_argument("--no-prefix", default="web_other")
    ap.add_argument("--min-group", type=int, default=20, help="a group with fewer photos is not reported")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    G = eg.Gate.load(a.gate)
    if not G.v2:
        raise SystemExit("This script is for a version-2 gate (description match + collection).")
    W = tg2.load_negatives(a.web, G.clip_model)                      # clip, dino, group (rows with a good photo only)
    ix = tg2.read_index(os.path.join(a.web, G.clip_model + "_index.csv"))
    ixok = ix[(ix["ok"].astype(int).values == 1) & (ix["md5"].fillna("").astype(str).values != "")].reset_index(drop=True)
    grp = np.array([str(x) for x in W["group"]])
    truth = np.array(["yes" if g.startswith(a.yes_prefix) else "no" if g.startswith(a.no_prefix) else "?" for g in grp])
    keep = truth != "?"
    counts = pd.Series(grp[keep]).value_counts()
    keep &= np.isin(grp, list(counts[counts >= a.min_group].index))
    if keep.sum() == 0:
        raise SystemExit("No photos with a group starting with %s or %s (and at least %d photos) in %s" % (a.yes_prefix, a.no_prefix, a.min_group, a.web))
    clip, dino, grp, truth, ixok = W["clip"][keep], W["dino"][keep], grp[keep], truth[keep], ixok[keep].reset_index(drop=True)

    Bset = tg2.load_collection(a.bronze)                           # DINOv2 fingerprints only (a merged Met + Cleveland + Louvre folder has no clip-b16.npz)
    coll = [str(m).lower() for m in G.info.get("collection", ["met", "cleveland"])]      # the museums this gate was trained against: the Viewer measures closeness against these only
    Bset["valid"] = Bset["valid"] & np.isin(Bset["museum"], coll)
    print("Closeness is measured against: %s (%d objects)" % (", ".join(coll), len(set(Bset["obj"][Bset["valid"]]))), flush=True)
    O, _ = tg.build_collection(Bset)
    t1, t5 = tg.collection_similarity(dino, O, np.full(len(dino), -1))
    preds = G.predict(dino, clip, t1, t5)
    df = pd.DataFrame(dict(file=ixok["file"].values, group=grp, truth=truth, p=[x["p"] for x in preds], answer=[x["kind"] for x in preds],
                           top1=t1, top5=t5, closest=[x["closest_prompt"] for x in preds]))
    df.to_csv(os.path.join(a.out, "egypt_gate_web_scores.csv"), index=False, encoding="utf-8-sig")

    t = G.t
    per, rec, spec, bal = summarise(df, t)
    yes_all, no_all = df[df.truth == "yes"], df[df.truth == "no"]
    auc = tg.auroc(np.r_[np.ones(len(yes_all)), np.zeros(len(no_all))], np.r_[yes_all.p.values, no_all.p.values])
    near = yes_all[yes_all.top1 >= 0.90]
    df2 = df[~((df.truth == "yes") & (df.top1 >= 0.90))]
    per2, rec2, spec2, bal2 = summarise(df2, t)

    L = ["# Egyptian check on web photos (external test)", "",
         "Gate: `%s` (cut-off p >= %.3f). Photos: %d (%d Egyptian, %d not Egyptian) from Wikimedia Commons categories." % (os.path.basename(a.gate), t, len(df), len(yes_all), len(no_all)), "",
         "Nothing here was used to build the check or to choose its cut-off. The web photos are visitors' pictures from many museums, so they look different from the Met, Cleveland and Louvre catalogue pictures the check was built on.", "",
         "## Headline", "",
         "* Egyptian pieces accepted (average over the Egyptian groups): **%.1f%%**" % (100 * rec),
         "* non-Egyptian photos rejected (average over the non-Egyptian groups): **%.1f%%**" % (100 * spec),
         "* balanced accuracy: **%.1f%%**   |   AUROC (all photos): **%.3f**" % (100 * bal, auc),
         "* for comparison, the same numbers measured on museums the check had not seen (Met, Cleveland, Louvre held out): 84.6% accepted, 79.4% rejected, 82.0% balanced",
         "", "## Per group", "", "| group | right answer | photos | right | wrong |", "|---|---|---|---|---|"]
    for _, r in per.sort_values(["truth", "group"], ascending=[False, True]).iterrows():
        L.append("| %s | %s | %d | %s | %s |" % (r.group, "egyptian" if r.truth == "yes" else "outside", r.n, tg.pct(int(r.right), int(r.n)), tg.pct(int(r.n - r.right), int(r.n))))
    L += ["", "## What if the cut-off were different?", "", "Only to show the price of each choice. The cut-off in use was NOT chosen on this set.", "",
          "| cut-off p | Egyptian accepted | non-Egyptian rejected | balanced |", "|---|---|---|---|"]
    for th in sorted({0.10, 0.20, 0.30, round(t, 3), 0.40, 0.50, 0.60, 0.70, 0.80}):
        _, rc, sp, bl = summarise(df, t if abs(th - round(t, 3)) < 1e-9 else th)
        L.append("| %.3f%s | %.1f%% | %.1f%% | %.1f%% |" % (th, " (in use)" if abs(th - round(t, 3)) < 1e-9 else "", 100 * rc, 100 * sp, 100 * bl))
    L += ["", "## Caveats", "",
          "* %d of the %d Egyptian photos (%.0f%%) are very close to an object of our own Met/Cleveland collection (closeness >= 0.90): some Commons photos show the same Met objects. Without them: %.1f%% accepted, %.1f%% rejected, %.1f%% balanced." % (
              len(near), len(yes_all), 100 * len(near) / max(1, len(yes_all)), 100 * rec2, 100 * spec2, 100 * bal2),
          "* The Egyptian groups are not all 'museum pieces' in the strict sense: some Commons photos show statues in place, galleries or details. They are Egyptian, and the right answer is still 'egyptian'.",
          "* The non-Egyptian groups are ancient objects of neighbouring cultures (the hardest kind). Everyday photos are easier and are not part of this set.",
          "* The category lists were written by hand and the photos are a random sample of each category; labels come from the category, not from a person checking every photo.",
          "* Photos from the Commons categories stay on this computer; they are for testing and are not published."]
    with open(os.path.join(a.out, "egypt_gate_web_report.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    print("\n".join(L))
    print("\nWrote %s and %s" % (os.path.join(a.out, "egypt_gate_web_report.md"), os.path.join(a.out, "egypt_gate_web_scores.csv")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
