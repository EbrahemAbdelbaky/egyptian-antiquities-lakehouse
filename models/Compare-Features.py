#!/usr/bin/env python3
r"""
Compare-Features.py - puts the results of the three runs in D:\gold_app\features_compare side by side (the strict test: whole lots held out).
Writes features_compare\summary.csv and prints it.   py -3.14 D:\gold_app\Compare-Features.py
"""
import os
import sys

import pandas as pd

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
root = r"D:\gold_app\features_compare"
rows = []
for f in ("dino", "clip", "both"):
    p = os.path.join(root, f, "results.csv")
    if not os.path.exists(p):
        print("missing: %s" % p)
        continue
    r = pd.read_csv(p)
    g = r[(r["protocol"] == "grouped") & ((r["head"] == "MLP + kNN") | (r["task"] == "year"))]
    for _, x in g.iterrows():
        if x["task"] == "year":
            rows.append(dict(task="year (median error, years - lower is better)", fingerprint=f, value=x["median_error"], top3_or_within100=x["within_100"], n=int(x["n_objects"])))
        else:
            rows.append(dict(task=x["task"] + " (right answer)", fingerprint=f, value=x["accuracy"], top3_or_within100=x["top3"], n=int(x["n_objects"])))
t = pd.DataFrame(rows)
if t.empty:
    sys.exit("nothing to compare")
w = t.pivot(index="task", columns="fingerprint", values="value")
w = w[[c for c in ("dino", "clip", "both") if c in w.columns]]
os.makedirs(root, exist_ok=True)
t.round(4).to_csv(os.path.join(root, "summary.csv"), index=False)
pd.set_option("display.width", 200)
print("\nStrict test (whole lots held out). Period/kind/site/material: share of objects answered right. Year: median error in years.\n")
print(w.round(3).to_string())
print("\nsaved: %s" % os.path.join(root, "summary.csv"))
