r"""eval_gate_mix.py - can the learned check (train_gemma_gate.py) and the language model's question ("which culture made it?") work together?

Each web photo has two signals: the learned check's score, and the language model's answer to the culture question (eval_gate_prompts.py wrote them).
Five rules are compared. The cut-off of each rule is chosen on the FIRST half of the web photos only (the photos that have a culture answer);
every number reported is from the SECOND half, which chose nothing.

    cd D:\gold_app\assistant
    py -3.14 eval_gate_mix.py
Writes D:\data\gemma_index\gate_mix_report.txt
"""
import hashlib
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path(r"D:\data\gemma_index")
log = pd.read_csv(r"D:\data\gate\web\web_log.csv", dtype=str)
log = log[(log["status"] == "downloaded") & log["group"].str.startswith(("web_egypt", "web_other"))]
ex = Path(r"D:\data\gate\web_exclude.csv")
if ex.exists():
    log = log[~log["local_path"].isin(set(pd.read_csv(ex, dtype=str)["file"]))]
log = log.copy()
log["is_egypt"] = log["group"].str.startswith("web_egypt")
log["half"] = log["local_path"].map(lambda p: int(hashlib.md5(Path(p).name.encode()).hexdigest()[:8], 16) % 2)

sc = pd.read_csv(OUT / "gate_scores.csv", dtype={"local_path": str})              # written by train_gemma_gate.py
score = dict(zip(sc["local_path"], sc["s"].astype(float)))
ans = pd.read_csv(OUT / "gate_prompts_answers.csv", dtype=str).fillna("")
ans = ans[ans["prompt"] == "culture"].drop_duplicates("local_path").set_index("local_path")["text"]

d = log[log["local_path"].isin(score) & log["local_path"].isin(ans.index)].copy()
d["s"] = d["local_path"].map(score)
txt = d["local_path"].map(ans).str.strip().str.lower()
d["cult_egypt"] = txt.str.startswith("egypt")
d["cult_other"] = ~d["cult_egypt"] & (txt != "")          # the model named another culture (or "other")
dev, tst = d[d.half == 0], d[d.half == 1]
print("photos with both signals: first half %d (chooses the cut-offs), second half %d (reports)" % (len(dev), len(tst)))


def wilson(k, n, z_=1.96):
    p = k / n
    cc = (p + z_ * z_ / (2 * n)) / (1 + z_ * z_ / n)
    h = z_ * math.sqrt(p * (1 - p) / n + z_ * z_ / (4 * n * n)) / (1 + z_ * z_ / n)
    return cc - h, cc + h


def pct(k, n):
    lo, hi = wilson(k, n)
    return "%.1f%% [%.1f-%.1f] (%d/%d)" % (100 * k / n, 100 * lo, 100 * hi, k, n)


RULES = {
    "culture question only": lambda x, t: x.cult_egypt,
    "learned check only": lambda x, t: x.s >= t,
    "both agree (AND)": lambda x, t: x.cult_egypt & (x.s >= t),
    "either says yes (OR)": lambda x, t: x.cult_egypt | (x.s >= t),
    "question vetoes, else learned check": lambda x, t: ~x.cult_other & (x.s >= t),
}
grid = np.quantile(d["s"], np.linspace(0.02, 0.98, 49))
L = ["Egyptian check: the two signals together   (cut-off chosen on %d first-half photos; numbers from the second half, %d photos)" % (len(dev), len(tst)), ""]
best = None
for name, f in RULES.items():
    cands = [(0.5 * (f(dev[dev.is_egypt], t).mean() + (~f(dev[~dev.is_egypt], t)).mean()), t) for t in grid]
    ba, t = max(cands)
    a = f(tst[tst.is_egypt], t)
    r = ~f(tst[~tst.is_egypt], t)
    L.append("%-38s accepts Egyptian %s | rejects other %s" % (name, pct(int(a.sum()), len(a)), pct(int(r.sum()), len(r))))
    if best is None or ba > best[0]:
        best = (ba, name, t)
L += ["", "best on the first half: %s (cut-off %.2f)" % (best[1], best[2])]
print("\n" + "\n".join(L))
(OUT / "gate_mix_report.txt").write_text("\n".join(L), encoding="utf-8")
