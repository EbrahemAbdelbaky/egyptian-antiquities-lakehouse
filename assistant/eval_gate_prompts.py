r"""eval_gate_prompts.py - which way of asking Gemma "is this Egyptian?" works best?

Two ways of asking are tried on the FIRST HALF of the web photos only (the halves are the ones eval_gate_combo.py uses: md5 of the file name, even = first half).
The second half stays untouched, so the way that wins here can be measured once, fairly, on the second half (--half 1 --only <id>).
  culture   "Which ancient culture made it? Egyptian / Greek / Roman / Etruscan / NearEastern / Other"   (Egyptian = accept)
  strict    a stricter Yes/No question that says other ancient cultures are NOT Egyptian

  py -3.14 eval_gate_prompts.py                    first half, up to 60 photos per group, both ways (about 25 min); model_server.py must be running
  py -3.14 eval_gate_prompts.py --per-group 0      the whole first half
  py -3.14 eval_gate_prompts.py --half 1 --per-group 0 --only culture     the final measurement on the second half (do this once)
Answers are kept in D:\data\gemma_index\gate_prompts_answers.csv (restart safe); the report is gate_prompts_report.txt.
"""
import argparse
import base64
import hashlib
import json
import math
import time
import urllib.request
from pathlib import Path

import pandas as pd

SERVER = "http://127.0.0.1:8770/generate"
PROMPTS = {
    "culture": ("<image>\nThis is a photograph of an ancient museum object. Which ancient culture made it? "
                "Answer with one word only: Egyptian, Greek, Roman, Etruscan, NearEastern or Other.", "egypt"),
    "strict": ("<image>\nIs this object from ancient Egypt (pharaonic period)? Objects from Greece, Rome, Etruria, the Near East or any other culture "
               "are not Egyptian, even when they copy Egyptian style. Answer with one word: Yes or No.", "yes"),
}

ap = argparse.ArgumentParser()
ap.add_argument("--log", default=r"D:\data\gate\web\web_log.csv")
ap.add_argument("--exclude", default=r"D:\data\gate\web_exclude.csv")
ap.add_argument("--out", default=r"D:\data\gemma_index")
ap.add_argument("--server", default=SERVER)
ap.add_argument("--half", type=int, default=0, choices=[0, 1])
ap.add_argument("--per-group", type=int, default=60, help="0 = every photo of the half")
ap.add_argument("--only", default="", choices=["", *PROMPTS])
a = ap.parse_args()
out = Path(a.out)
out.mkdir(parents=True, exist_ok=True)
ans_file = out / "gate_prompts_answers.csv"

d = pd.read_csv(a.log, dtype=str)
d = d[d["status"] == "downloaded"]
d = d[d["group"].str.startswith(("web_egypt", "web_other"))]
if Path(a.exclude).exists():
    d = d[~d["local_path"].isin(set(pd.read_csv(a.exclude, dtype=str)["file"]))]
d = d.copy()
d["truth"] = d["group"].str.startswith("web_egypt")
d["half"] = d["local_path"].map(lambda p: int(hashlib.md5(Path(p).name.encode()).hexdigest()[:8], 16) % 2)
d = d[d.half == a.half]
if a.per_group:
    d = pd.concat([g.sample(min(len(g), a.per_group), random_state=7) for _, g in d.groupby("group")])
d = d.reset_index(drop=True)

old = pd.read_csv(ans_file, dtype=str) if ans_file.exists() else pd.DataFrame(columns=["local_path", "prompt", "text"])
rows = list(old.itertuples(index=False, name=None))
have = {(p, k) for p, k, _ in rows}
ids = [a.only] if a.only else list(PROMPTS)
todo = [(p, k) for k in ids for p in d["local_path"] if (p, k) not in have]
print(f"{len(d):,} photos (half {a.half}), prompts {ids}, {len(todo):,} answers to get", flush=True)
t0 = time.time()
for n, (p, k) in enumerate(todo, 1):
    try:
        img = base64.b64encode(open(p, "rb").read()).decode()
        body = json.dumps({"messages": [{"role": "user", "content": PROMPTS[k][0]}], "images": [img]}).encode()
        req = urllib.request.Request(a.server, data=body, headers={"Content-Type": "application/json"})
        txt = json.loads(urllib.request.urlopen(req, timeout=300).read().decode()).get("text", "").strip()
    except Exception as e:
        print(f"\nstopped at {p}: {type(e).__name__} {e}. Restart model_server.py if needed, then run again to continue.")
        break
    rows.append((p, k, txt))
    if n % 20 == 0 or n == len(todo):
        pd.DataFrame(rows, columns=["local_path", "prompt", "text"]).to_csv(ans_file, index=False)
        el = time.time() - t0
        print(f"\r{n:,}/{len(todo):,}  {el / 60:.1f} min  (about {el / n * (len(todo) - n) / 60:.0f} min left)", end="", flush=True)
pd.DataFrame(rows, columns=["local_path", "prompt", "text"]).to_csv(ans_file, index=False)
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


ans = pd.DataFrame(rows, columns=["local_path", "prompt", "text"])
L = [f"Ways of asking Gemma, web photos, half {a.half} - {time.strftime('%Y-%m-%d %H:%M')}", ""]
for k in ids:
    x = d.merge(ans[ans["prompt"] == k][["local_path", "text"]], on="local_path")
    if x.empty:
        continue
    x["accept"] = x["text"].fillna("").str.strip().str.lower().str.startswith(PROMPTS[k][1])
    e, o = x[x.truth], x[~x.truth]
    L.append(f"[{k}] {PROMPTS[k][0].split(chr(10), 1)[1]}")
    L.append("  accepts Egyptian photos: " + pct(int(e.accept.sum()), len(e)))
    L.append("  rejects other photos:    " + pct(int((~o.accept).sum()), len(o)))
    L.append(f"  balanced: {100 * (e.accept.mean() + (~o.accept).mean()) / 2:.1f}%")
    for g, y in x.groupby("group"):
        ok = int(y.accept.sum()) if y.truth.iloc[0] else int((~y.accept).sum())
        L.append(f"    {g:30s} {pct(ok, len(y))}")
    L.append("")
(out / "gate_prompts_report.txt").write_text("\n".join(L), encoding="utf-8")
print("\n".join(L))
