r"""eval_gate_combo.py - can the photo's closeness to the collection make the Egyptian check stricter?

Gemma alone (the Yes/No question) accepts most Egyptian photos but also lets many other photos through. This script adds a second signal:
how close the photo is to the nearest object of the collection (the same fingerprint the Identify step uses).

Step 1 (needs the GPU, stop model_server.py first): the closeness of every web-test photo -> D:\data\gemma_index\gate_sim.csv (can be stopped and restarted).
Step 2 (no GPU): the web photos are split in two halves by a fixed rule (md5 of the file name). Cut-offs are chosen on the first half ONLY;
        every number reported is from the second half, which was not used to choose anything.

  py -3.14 eval_gate_combo.py                 both steps
  py -3.14 eval_gate_combo.py --analyze-only  step 2 only
Writes gate_combo_report.txt in D:\data\gemma_index.
"""
import argparse
import hashlib
import math
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

ap = argparse.ArgumentParser()
ap.add_argument("--log", default=r"D:\data\gate\web\web_log.csv")
ap.add_argument("--exclude", default=r"D:\data\gate\web_exclude.csv")
ap.add_argument("--out", default=r"D:\data\gemma_index")
ap.add_argument("--analyze-only", action="store_true")
a = ap.parse_args()
out = Path(a.out)
sim_file = out / "gate_sim.csv"
ans_file = out / "gate_eval_answers.csv"


def load_set():
    d = pd.read_csv(a.log, dtype=str)
    d = d[d["status"] == "downloaded"]
    d = d[d["group"].str.startswith(("web_egypt", "web_other"))]
    if Path(a.exclude).exists():
        d = d[~d["local_path"].isin(set(pd.read_csv(a.exclude, dtype=str)["file"]))]
    d = d.copy()
    d["truth"] = d["group"].str.startswith("web_egypt").map({True: "yes", False: "no"})
    return d.reset_index(drop=True)


def compute_sims(d):
    from PIL import Image
    from gemma_analyze import GemmaAnalyzer
    done = pd.read_csv(sim_file) if sim_file.exists() else pd.DataFrame(columns=["local_path", "top1", "top5mean"])
    rows = list(done.itertuples(index=False, name=None))
    have = set(done["local_path"])
    todo = [p for p in d["local_path"] if p not in have]
    print(f"{len(d):,} photos, {len(have):,} done, {len(todo):,} to do", flush=True)
    if not todo:
        return
    an = GemmaAnalyzer(load_encoder=True)
    t0 = time.time()
    for k, p in enumerate(todo, 1):
        try:
            im = Image.open(p).convert("RGB")
            near = an.closest_objects(an.fingerprint(im), k=5)
            sc = [s for _, s in near]
            rows.append((p, sc[0], float(np.mean(sc))))
        except Exception as e:
            print(f"\nskipped {p}: {type(e).__name__} {e}")
            rows.append((p, float("nan"), float("nan")))
        if k % 100 == 0 or k == len(todo):
            pd.DataFrame(rows, columns=["local_path", "top1", "top5mean"]).to_csv(sim_file, index=False)
            el = time.time() - t0
            print(f"\r{k:,}/{len(todo):,}  {el / 60:.1f} min  (about {el / k * (len(todo) - k) / 60:.0f} min left)", end="", flush=True)
    pd.DataFrame(rows, columns=["local_path", "top1", "top5mean"]).to_csv(sim_file, index=False)
    print()


def wilson(k, n, z=1.96):
    if n == 0:
        return float("nan"), float("nan")
    p = k / n
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return c - h, c + h


def pct(k, n):
    lo, hi = wilson(k, n)
    return f"{100 * k / n:.1f}% [{100 * lo:.1f}-{100 * hi:.1f}] ({k}/{n})" if n else "n/a"


def auroc(score, pos):
    r = pd.Series(score).rank().values
    npos, nneg = int(pos.sum()), int((~pos).sum())
    return (r[pos].sum() - npos * (npos + 1) / 2) / (npos * nneg)


def analyze(d):
    sims = pd.read_csv(sim_file)
    ans = pd.read_csv(ans_file, dtype=str)
    d = d.merge(sims, on="local_path").merge(ans.rename(columns={"text": "answer"}), on="local_path")
    d = d.dropna(subset=["top1"]).copy()
    d["yes"] = d["answer"].fillna("").str.strip().str.lower().str.startswith("yes")
    d["is_egypt"] = d["truth"] == "yes"
    d["half"] = d["local_path"].map(lambda p: int(hashlib.md5(Path(p).name.encode()).hexdigest()[:8], 16) % 2)
    dev, tst = d[d.half == 0], d[d.half == 1]
    L = [f"Closeness to the collection as a second check - {time.strftime('%Y-%m-%d %H:%M')}",
         f"photos: {len(d):,}  (first half, used to choose cut-offs: {len(dev):,};  second half, used only to report: {len(tst):,})", ""]

    def rates(x, accept):
        e, o = x[x.is_egypt], x[~x.is_egypt]
        return int(accept[e.index].sum()), len(e), int((~accept[o.index]).sum()), len(o)

    def line(name, x, accept):
        ke, ne, ko, no = rates(x, accept)
        return f"  {name:44s} accepts Egyptian {pct(ke, ne)}   rejects other {pct(ko, no)}"

    L.append("how well closeness alone separates Egyptian from other photos (AUROC, second half): "
             f"{auroc(tst.top1.values, tst.is_egypt.values):.3f}   (1.0 = perfect, 0.5 = guessing)")
    L.append("")

    def choose(x, base_ok, goal):
        best = None
        for t in np.unique(np.round(x.top1.values, 4)):
            acc = base_ok & (x.top1 >= t)
            ke, ne, ko, no = rates(x, acc)
            tpr, tnr = ke / ne, ko / no
            if goal == "balanced":
                v = (tpr + tnr) / 2
            else:
                if tpr < 0.90:
                    continue
                v = tnr
            if best is None or v > best[0]:
                best = (v, float(t))
        return best[1] if best else None

    all_true = pd.Series(True, index=d.index)
    L.append("second half only (cut-offs chosen on the first half):")
    L.append(line("Gemma question alone", tst, tst.yes))
    for goal, label in (("balanced", "balanced"), ("keep90", "keeps >= 90% of Egyptian photos")):
        t = choose(dev, all_true[dev.index], goal)
        if t is not None:
            L.append(line(f"closeness alone, cut-off {t:.3f} ({label})", tst, tst.top1 >= t))
        t = choose(dev, dev.yes, goal)
        if t is not None:
            L.append(line(f"Gemma Yes AND closeness >= {t:.3f} ({label})", tst, tst.yes & (tst.top1 >= t)))
        else:
            L.append(f"  Gemma Yes AND closeness ({label}): not reachable (Gemma alone already accepts under 90% on the first half)")
    L.append("")
    L.append("by group, Gemma Yes AND closeness (balanced cut-off), second half (right answers):")
    t = choose(dev, dev.yes, "balanced")
    if t is not None:
        acc = tst.yes & (tst.top1 >= t)
        for g, x in tst.groupby("group"):
            ok = int(acc[x.index].sum()) if x.is_egypt.iloc[0] else int((~acc[x.index]).sum())
            L.append(f"  {g:32s} {pct(ok, len(x))}")
    (out / "gate_combo_report.txt").write_text("\n".join(L), encoding="utf-8")
    print("\n".join(L))


d = load_set()
if not a.analyze_only:
    compute_sims(d)
analyze(d)
