"""Re-checks an existing gold_flat_with_images.parquet without rebuilding it.
Run: py -3.14 verify_gold_with_images.py   (reads/writes D:\\data\\gold_with_images)"""
import io, os, sys
import pyarrow.parquet as pq
from PIL import Image
OUT = r"D:\data\gold_with_images"
f = os.path.join(OUT, "gold_flat_with_images.parquet")
pf = pq.ParquetFile(f)
obj = withimg = img = 0; bad = []; seen = set(); per = {}
for g in range(pf.num_row_groups):
    for r in pf.read_row_group(g, columns=["card_id","museum_name","source_key","has_image","n_images","images"]).to_pylist():
        obj += 1
        cid = r["card_id"]
        if cid in seen: bad.append((cid, "duplicate card_id"))
        seen.add(cid)
        if cid != f"{r['museum_name'].lower()}:{r['source_key']}": bad.append((cid, "card_id != museum:source_key"))
        if r["has_image"] != (r["n_images"] > 0) or r["n_images"] != len(r["images"]): bad.append((cid, "has_image / n_images mismatch"))
        d = per.setdefault(r["museum_name"], [0, 0, 0]); d[0] += 1
        if r["has_image"]: withimg += 1; d[1] += 1
        for im in r["images"]:
            img += 1; d[2] += 1
            try: Image.open(io.BytesIO(im["jpeg"])).verify()
            except Exception: bad.append((cid, "jpeg does not decode"))
            if im["orig_path"].replace("/", "\\").split("\\")[-2].lower() != r["museum_name"].lower():
                bad.append((cid, "photo folder museum != object museum: " + im["orig_path"]))
rep = [f"objects: {obj:,}  with photos: {withimg:,}  without: {obj-withimg:,}  photos: {img:,}"]
rep += [f"  {m}: {d[0]:,} / {d[1]:,} / {d[2]:,}" for m, d in sorted(per.items())]
rep.append(f"consistency failures: {len(bad)}")
import pandas as pd
_m = pd.read_csv(r"D:\gold_app\assistant\data\image_manifest.csv", dtype=str, encoding="utf-8-sig")
_m = _m[_m["show"] == "True"]
exp = (69250, _m["card_id"].nunique(), len(_m))                      # objects in gold, objects with a shown photo, shown photos
rep.append(f"expected from the manifest: {exp[0]:,} / {exp[1]:,} / {exp[2]:,}")
ok = (obj, withimg, img) == exp and not bad
rep.append("RESULT: " + ("PASS" if ok else "CHECK"))
open(os.path.join(OUT, "gold_with_images_report_verified.txt"), "w", encoding="utf-8").write("\n".join(rep))
print("\n".join(rep)); print(bad[:5])
