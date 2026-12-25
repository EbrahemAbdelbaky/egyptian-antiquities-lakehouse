r"""eval_gate_rules.py - combine the two ways of asking, using answers that are already saved (no server, no GPU, a few seconds).

Uses the photos of the first half that both ways of asking have answered:
  gate_eval_answers.csv     the Yes/No question (eval_gemma_gate.py)
  gate_prompts_answers.csv  the culture question (eval_gate_prompts.py, prompt "culture")
Rules compared (all fixed in advance, no number is tuned):
  yes/no alone | culture alone | both agree (Yes AND Egyptian) | either says so (Yes OR Egyptian)
Also shows what the culture question answers for the Egyptian photos it did not accept.

  py -3.14 eval_gate_rules.py
"""
import math
from pathlib import Path

import pandas as pd

OUT = Path(r"D:\data\gemma_index")
LOG = r"D:\data\gate\web\web_log.csv"
yn = pd.read_csv(OUT / "gate_eval_answers.csv", dtype=str).rename(columns={"text": "yn"})
cu = pd.read_csv(OUT / "gate_prompts_answers.csv", dtype=str)
cu = cu[cu["prompt"] == "culture"][["local_path", "text"]].rename(columns={"text": "culture"})
lg = pd.read_csv(LOG, dtype=str)[["local_path", "group"]]
d = cu.merge(yn, on="local_path").merge(lg, on="local_path")
d["egypt"] = d["group"].str.startswith("web_egypt")
d["yes"] = d["yn"].fillna("").str.strip().str.lower().str.startswith("yes")
d["cul"] = d["culture"].fillna("").str.strip().str.lower().str.startswith("egypt")


def wilson(k, n, z=1.96):
    p = k / n
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return c - h, c + h


def pct(k, n):
    lo, hi = wilson(k, n)
    return f"{100 * k / n:.1f}% [{100 * lo:.1f}-{100 * hi:.1f}] ({k}/{n})"


L = [f"Rules on the {len(d):,} first-half photos answered both ways", ""]
rules = {"yes/no alone": d.yes, "culture alone": d.cul, "both agree (Yes AND Egyptian)": d.yes & d.cul, "either says so (Yes OR Egyptian)": d.yes | d.cul}
for name, acc in rules.items():
    e, o = d[d.egypt], d[~d.egypt]
    ke, ko = int(acc[e.index].sum()), int((~acc[o.index]).sum())
    bal = 100 * (ke / len(e) + ko / len(o)) / 2
    L.append(f"{name:34s} accepts Egyptian {pct(ke, len(e))}   rejects other {pct(ko, len(o))}   balanced {bal:.1f}%")
L.append("")
L.append("what the culture question said for Egyptian photos it did NOT accept, by group:")
miss = d[d.egypt & ~d.cul].copy()
miss["word"] = miss["culture"].fillna("").str.strip().str.split().str[0].str.lower().str.strip(".,")
for g, x in miss.groupby("group"):
    L.append(f"  {g:24s} " + ", ".join(f"{w} {n}" for w, n in x["word"].value_counts().items()))
L.append("")
L.append("what the culture question said for the other photos it wrongly accepted, by group: (they were called Egyptian)")
wrong = d[~d.egypt & d.cul]
for g, x in wrong.groupby("group"):
    L.append(f"  {g:24s} {len(x)} of {len(d[d.group == g])}")
(OUT / "gate_rules_report.txt").write_text("\n".join(L), encoding="utf-8")
print("\n".join(L))
