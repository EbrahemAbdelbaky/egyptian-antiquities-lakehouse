r"""eval_gemma_gate.py - can Gemma itself tell an Egyptian museum piece from anything else?

An EXTERNAL web test (Wikimedia Commons visitor photos, D:\data\gate\web):
    web_egypt_*   Egyptian pieces         -> right answer Yes   ("accepted")
    web_other_*   Greek, Roman, Near East -> right answer No    ("rejected")
minus the 50 photos in web_exclude.csv (too close to training photos). Every photo is shown to the model server (model_server.py must be running,
python model_server.py --adapter ... --port 8770) with the question in gemma_analyze.GATE_PROMPT; the first word of the answer decides.
No cut-off is tuned on this set: the question is fixed before the test.

  py -3.14 eval_gemma_gate.py --per-group 40          quick (about 500 photos)
  py -3.14 eval_gemma_gate.py                          all (about 2,850 photos, 1-2 hours; can be stopped and restarted)
Writes gate_eval_answers.csv (one row per photo, kept between runs) and gate_eval_report.txt in D:\data\gemma_index.
"""
import argparse
import base64
import json
import math
import sys
import time
import urllib.request
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gemma_analyze import GATE_PROMPT, SERVER

ap = argparse.ArgumentParser()
ap.add_argument("--log", default=r"D:\data\gate\web\web_log.csv")
ap.add_argument("--exclude", default=r"D:\data\gate\web_exclude.csv")
ap.add_argument("--out", default=r"D:\data\gemma_index")
ap.add_argument("--server", default=SERVER)
ap.add_argument("--per-group", type=int, default=0, help="0 = all photos of a group")
a = ap.parse_args()
out = Path(a.out)
out.mkdir(parents=True, exist_ok=True)
ans_file = out / "gate_eval_answers.csv"

d = pd.read_csv(a.log, dtype=str)
d = d[d["status"] == "downloaded"]
d = d[d["group"].str.startswith(("web_egypt", "web_other"))]
if Path(a.exclude).exists():
    d = d[~d["local_path"].isin(set(pd.read_csv(a.exclude, dtype=str)["file"]))]
d["truth"] = d["group"].str.startswith("web_egypt").map({True: "yes", False: "no"})
if a.per_group:
    d = pd.concat([g.sample(min(len(g), a.per_group), random_state=7) for _, g in d.groupby("group")])
d = d.reset_index(drop=True)
done = pd.read_csv(ans_file, dtype=str) if ans_file.exists() else pd.DataFrame(columns=["local_path", "text"])
have = dict(zip(done["local_path"], done["text"].fillna("")))
rows = [(p, have[p]) for p in d["local_path"] if p in have]
todo = [p for p in d["local_path"] if p not in have]
print(f"{len(d):,} photos in the test, {len(rows):,} already answered, {len(todo):,} to do", flush=True)
t0 = time.time()
for k, p in enumerate(todo, 1):
    try:
        img = base64.b64encode(open(p, "rb").read()).decode()
        body = json.dumps({"messages": [{"role": "user", "content": GATE_PROMPT}], "images": [img]}).encode()
        req = urllib.request.Request(a.server, data=body, headers={"Content-Type": "application/json"})
        txt = json.loads(urllib.request.urlopen(req, timeout=300).read().decode()).get("text", "")
    except Exception as e:
        print(f"\nstopped at {p}: {type(e).__name__} {e}. Is model_server.py running on this port? Run again to continue.")
        break
    rows.append((p, txt.strip()))
    if k % 20 == 0 or k == len(todo):
        pd.DataFrame(rows, columns=["local_path", "text"]).to_csv(ans_file, index=False)
        el = time.time() - t0
        print(f"\r{k:,}/{len(todo):,}  {el / 60:.1f} min  (about {el / k * (len(todo) - k) / 60:.0f} min left)", end="", flush=True)
pd.DataFrame(rows, columns=["local_path", "text"]).to_csv(ans_file, index=False)
print()

ans = dict(rows)
d = d[d["local_path"].isin(ans)].copy()
d["text"] = d["local_path"].map(ans)
d["said_yes"] = d["text"].str.strip().str.lower().str.startswith("yes")
d["said_no"] = d["text"].str.strip().str.lower().str.startswith("no")


def wilson(k, n, z=1.96):
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return c - h, c + h


def pct(k, n):
    lo, hi = wilson(k, n)
    return f"{100 * k / n:.1f}% [{100 * lo:.1f}-{100 * hi:.1f}] ({k}/{n})" if n else "n/a"


yes, no = d[d.truth == "yes"], d[d.truth == "no"]
L = [f"Gemma as the Egyptian check, web test, {time.strftime('%Y-%m-%d %H:%M')}", f"question: {GATE_PROMPT!r}", ""]
L.append("accepts Egyptian photos: " + pct(int(yes.said_yes.sum()), len(yes)))
L.append("rejects other photos:    " + pct(int(no.said_no.sum()), len(no)))
unclear = int((~d.said_yes & ~d.said_no).sum())
L.append(f"answers that were neither Yes nor No (counted as wrong): {unclear}")
L.append("")
L.append("by group (right answers):")
for g, x in d.groupby("group"):
    right = int(x.said_yes.sum()) if x.truth.iloc[0] == "yes" else int(x.said_no.sum())
    L.append(f"  {g:32s} {pct(right, len(x))}")
L.append("")
(out / "gate_eval_report.txt").write_text("\n".join(L), encoding="utf-8")
print("\n".join(L))
