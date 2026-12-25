r"""audit_orphan_images.py - which photo files on disk are NOT linked to a collection object?  (read-only: nothing is moved or deleted)

  py -3.14 audit_orphan_images.py

Compares every .jpg under D:\data\bronze\images and D:\data\bronze\images_extra with the 'path' column of image_manifest.csv.
  orphan   = a file on disk that no manifest row points to
  missing  = a manifest row whose file is not on disk
Also checks, for each orphan, whether its museum + object number is an object of the gold table (source_key).
Writes D:\data\gemma_index\orphan_images.csv and orphan_images_report.txt.
"""
import re
from collections import Counter
from pathlib import Path

import pandas as pd

ROOTS = [Path(r"D:\data\bronze\images"), Path(r"D:\data\bronze\images_extra")]
MANIFEST = r"D:\gold_app\assistant\data\image_manifest.csv"
GOLD = r"C:\Users\ebrahem\OneDrive\Desktop\egyptain lakehouse\2_Flattened_Gold_Layer_Dataset\gold_flat_artifact.csv"
OUT = Path(r"D:\data\gemma_index")
OUT.mkdir(parents=True, exist_ok=True)


def norm(p):
    return str(p).replace("/", "\\").lower()


m = pd.read_csv(MANIFEST, dtype=str, encoding="utf-8-sig")
linked = set(m["path"].map(norm))
files = [p for r in ROOTS if r.exists() for p in r.rglob("*") if p.is_file() and p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")]
print(f"{len(files):,} photo files on disk, {len(linked):,} in the manifest", flush=True)

g = pd.read_csv(GOLD, dtype=str, low_memory=False, usecols=["museum_name", "source_key"])
gold_keys = set(zip(g["museum_name"].str.lower(), g["source_key"]))

rows = []
for p in files:
    if norm(p) in linked:
        continue
    museum = p.parent.name.lower()
    key = re.sub(r"_v\d+$", "", p.stem)
    rows.append({"path": str(p), "museum": museum, "object_key": key, "extra_view": "images_extra" in norm(p),
                 "object_is_in_gold": (museum, key) in gold_keys, "bytes": p.stat().st_size})
orph = pd.DataFrame(rows)
disk = {norm(p) for p in files}
missing = m[~m["path"].map(norm).isin(disk)]

L = [f"Photo files on disk: {len(files):,}", f"Manifest rows: {len(m):,}",
     f"ORPHAN files (on disk, no manifest row): {len(orph):,}", f"MISSING files (manifest row, no file): {len(missing):,}", ""]
if len(orph):
    orph.to_csv(OUT / "orphan_images.csv", index=False)
    L.append("Orphans by museum:")
    for k, v in Counter(orph["museum"]).most_common():
        L.append(f"  {k:12s} {v:,}")
    L.append("")
    L.append("Orphans whose object IS in the gold table (should be linked): %d" % int(orph["object_is_in_gold"].sum()))
    L.append("Orphans whose object is NOT in the gold table (not Egyptian pieces we hold): %d" % int((~orph["object_is_in_gold"]).sum()))
    L.append("")
    L.append("first 15 orphans:")
    L += ["  " + x for x in orph["path"].head(15)]
if len(missing):
    missing.head(200).to_csv(OUT / "missing_images.csv", index=False)
(OUT / "orphan_images_report.txt").write_text("\n".join(L), encoding="utf-8")
print("\n".join(L))
