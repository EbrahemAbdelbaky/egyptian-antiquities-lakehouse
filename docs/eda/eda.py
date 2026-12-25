"""EDA of the Gold layer (Egyptian Antiquities Provenance Lakehouse).
Reads: gold_flat_artifact.csv (flattened Gold dataset).
Writes next to this file: EDA_summary.md, EDA_tables.xlsx, eda_*.png, eda_numbers.txt.
Usage:  python eda.py <folder with gold_flat_artifact.csv> <output folder>
"""
import sys, os
import pandas as pd, numpy as np
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
src, out = sys.argv[1], sys.argv[2]
os.makedirs(out, exist_ok=True)
flat = pd.read_csv(os.path.join(src, "gold_flat_artifact.csv"), low_memory=False)
BLUE, ORANGE, GREY = "#1f5f8b", "#c98430", "#8a8f98"
plt.rcParams.update({"font.family": "DejaVu Sans", "axes.spines.top": False, "axes.spines.right": False})
lines = []
def say(t): lines.append(t); print(t)

n = len(flat)
say(f"Objects in the flat file: {n:,}")
say(f"Duplicate rows: {int(flat.duplicated().sum())}; duplicate artifact_key: {int(flat.artifact_key.duplicated().sum())}")
by_m = flat.groupby("museum_name").agg(objects=("artifact_key", "size"),
        with_site=("has_site", "mean"), with_date=("has_date", "mean"),
        with_ruler=("has_ruler", "mean"), doc_score=("documentation_score", "mean")).round(4)
by_m["with_site_n"] = flat.groupby("museum_name")["has_site"].sum().astype(int)
say("\nPer museum:\n" + by_m.to_string())
say(f"\nWith a site: {int(flat.has_site.sum()):,} of {n:,} ({flat.has_site.mean()*100:.1f}%)")
say(f"Mean documentation score (all objects): {flat.documentation_score.mean():.3f}")

# date checks
bad = flat[(flat.begin_year.notna()) & (flat.end_year.notna()) & (flat.begin_year > flat.end_year)]
say(f"Objects whose begin year is later than the end year: {len(bad)}")

# eras
era = flat.groupby("era_name").size().sort_values(ascending=False)
say("\nObjects per period (top 8):\n" + era.head(8).to_string())

# missing fields
fields = ["has_site", "has_date", "has_period_text", "has_region", "has_excavation", "has_ruler"]
miss = pd.DataFrame({f: flat.groupby("museum_name")[f].mean() for f in fields}).round(4)
say("\nShare of objects with each field, by museum:\n" + miss.to_string())

# Met objects with and without a recorded site
met = flat[flat.museum_name == "Met"]
say(f"\nMet objects: {len(met):,}; with a recorded site: {int(met.has_site.sum()):,}; without: {int((met.has_site == 0).sum()):,}")

# ---------- charts ----------
order = by_m.sort_values("objects", ascending=False).index.tolist()
fig, ax = plt.subplots(1, 2, figsize=(9, 3.6))
ax[0].bar(order, [by_m.loc[m, "with_site"]*100 for m in order], color=BLUE)
for i, m in enumerate(order): ax[0].text(i, by_m.loc[m, "with_site"]*100+1.5, f"{by_m.loc[m,'with_site']*100:.1f}%", ha="center", fontsize=9)
ax[0].set_ylabel("Objects with a site (%)"); ax[0].set_ylim(0, 100); ax[0].set_title("Site recorded", fontsize=10)
ax[1].bar(order, [by_m.loc[m, "doc_score"] for m in order], color=ORANGE)
for i, m in enumerate(order): ax[1].text(i, by_m.loc[m, "doc_score"]+0.015, f"{by_m.loc[m,'doc_score']:.2f}", ha="center", fontsize=9)
ax[1].set_ylabel("Documentation score (0-1)"); ax[1].set_ylim(0, 1); ax[1].set_title("Documentation score", fontsize=10)
plt.tight_layout(); plt.savefig(os.path.join(out, "eda_site_and_score_by_museum.png"), dpi=200); plt.close()

fig, ax = plt.subplots(figsize=(7.5, 3.8))
e = era.head(10)[::-1]
ax.barh(e.index, e.values, color=BLUE)
for i, v in enumerate(e.values): ax.text(v + n*0.004, i, f"{v:,}", va="center", fontsize=8)
ax.set_xlabel("Objects"); ax.set_title("Objects per period (10 largest)", fontsize=10)
plt.tight_layout(); plt.savefig(os.path.join(out, "eda_objects_per_period.png"), dpi=200); plt.close()

fig, ax = plt.subplots(figsize=(7.5, 3.8))
x = np.arange(len(fields)); w = 0.8/len(order)
for i, m in enumerate(order):
    ax.bar(x + i*w, miss.loc[m, fields]*100, w, label=m, color=[BLUE, ORANGE, GREY][i % 3])
ax.set_xticks(x + w*(len(order)-1)/2); ax.set_xticklabels([f.replace("has_", "") for f in fields])
ax.set_ylabel("Objects with the field (%)"); ax.legend(frameon=False, fontsize=8); ax.set_title("How much each museum records", fontsize=10)
plt.tight_layout(); plt.savefig(os.path.join(out, "eda_fields_by_museum.png"), dpi=200); plt.close()

with pd.ExcelWriter(os.path.join(out, "EDA_tables.xlsx")) as xw:
    by_m.to_excel(xw, "By museum"); miss.to_excel(xw, "Fields by museum"); era.to_frame("objects").to_excel(xw, "Objects per period")
open(os.path.join(out, "eda_numbers.txt"), "w", encoding="utf8").write("\n".join(lines))
