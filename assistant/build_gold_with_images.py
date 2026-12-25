"""
build_gold_with_images.py
One Parquet file = the flat gold layer (all 69,250 objects) + the photos of every object that has some.

Join (the only correct one):   gold.museum_name.lower() + ":" + gold.source_key  ==  image_manifest.card_id
(NOT artifact_key: that is our internal number and is not the number in the photo file names.)

Rules
  * Every object stays in the file. Objects with no shown photo get has_image = False and images = [].
  * Photos come from image_manifest.csv rows with show == True (80,807 photos for 44,856 objects).
  * images = list of views ordered by rank; images[0] is the primary view (the 'main' one when there is one).
  * Each photo is stored as JPEG bytes, longest side <= --max-side (default 448, the size used in training),
    with the original width/height, the original md5 and the original path kept for traceability.
  * Everything is written to D: only (default D:\\data\\gold_with_images). Nothing goes to C:.

Run (Windows, from D:\\gold_app\\assistant):
    py -3.14 build_gold_with_images.py
Options: --limit N (first N objects, for a quick test), --max-side 448, --quality 90, --workers 4
"""
import argparse, hashlib, io, os, sys, time, json
from concurrent.futures import ThreadPoolExecutor
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from PIL import Image

DEF_GOLD = r"C:\Users\ebrahem\OneDrive\Desktop\egyptain lakehouse\2_Flattened_Gold_Layer_Dataset\gold_flat_artifact.csv"
DEF_MANIFEST = r"D:\gold_app\assistant\data\image_manifest.csv"
DEF_OUT = r"D:\data\gold_with_images"
SRC_PREFIX = "D:\\data\\bronze"

ap = argparse.ArgumentParser()
ap.add_argument("--gold", default=DEF_GOLD)
ap.add_argument("--manifest", default=DEF_MANIFEST)
ap.add_argument("--out", default=DEF_OUT)
ap.add_argument("--bronze-root", default=SRC_PREFIX, help="where D:\\data\\bronze lives (change only for testing)")
ap.add_argument("--max-side", type=int, default=448)
ap.add_argument("--quality", type=int, default=90)
ap.add_argument("--workers", type=int, default=4)
ap.add_argument("--limit", type=int, default=0)
ap.add_argument("--batch", type=int, default=500, help="objects per Parquet row group")
a = ap.parse_args()

os.makedirs(a.out, exist_ok=True)
t0 = time.time()

def fix_path(p):
    p = p.replace("/", "\\")
    if p.lower().startswith(SRC_PREFIX.lower()):
        p = a.bronze_root.rstrip("\\/") + p[len(SRC_PREFIX):]
    return p if os.name == "nt" else p.replace("\\", "/")

gold = pd.read_csv(a.gold, dtype=str, low_memory=False, keep_default_na=False, na_values=[""])
man = pd.read_csv(a.manifest, dtype=str, low_memory=False)
gold["card_id"] = gold["museum_name"].str.lower() + ":" + gold["source_key"]
assert gold["card_id"].is_unique, "card_id is not unique in the gold layer"
man = man[man["show"] == "True"].copy()
man["rank_i"] = man["rank"].astype(int)
man["view_i"] = man["view_no"].astype(int)
man = man.sort_values(["card_id", "rank_i", "view_i"])
missing_gold = set(man["card_id"]) - set(gold["card_id"])
assert not missing_gold, f"{len(missing_gold)} manifest cards are not in the gold layer"
views = {k: v for k, v in man.groupby("card_id", sort=False)}
if a.limit:
    gold = gold.head(a.limit)

img_type = pa.struct([
    ("view_no", pa.int32()), ("kind", pa.string()), ("rank", pa.int32()),
    ("jpeg", pa.binary()), ("width", pa.int32()), ("height", pa.int32()),
    ("orig_width", pa.int32()), ("orig_height", pa.int32()),
    ("orig_md5", pa.string()), ("orig_path", pa.string()), ("permalink", pa.string()),
])
gold_cols = [c for c in gold.columns if c != "card_id"]
schema = pa.schema(
    [("card_id", pa.string())]
    + [(c, pa.string()) for c in gold_cols]
    + [("has_image", pa.bool_()), ("n_images", pa.int32()), ("images", pa.list_(img_type))]
)

problems = []   # (card_id, path, what)

def load_one(row):
    src = fix_path(row["path"])
    try:
        with open(src, "rb") as f:
            raw = f.read()
    except OSError as e:
        return None, ("missing", src, str(e))
    md5 = hashlib.md5(raw).hexdigest()
    if row.get("md5") and isinstance(row["md5"], str) and md5 != row["md5"]:
        return None, ("md5_mismatch", src, f"{md5} != {row['md5']}")
    try:
        im = Image.open(io.BytesIO(raw))
        ow, oh = im.size
        im = im.convert("RGB")
        s = a.max_side / max(ow, oh)
        if s < 1:
            im = im.resize((max(1, round(ow * s)), max(1, round(oh * s))), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=a.quality)
        return {
            "view_no": int(row["view_i"]), "kind": row["kind"], "rank": int(row["rank_i"]),
            "jpeg": buf.getvalue(), "width": im.size[0], "height": im.size[1],
            "orig_width": ow, "orig_height": oh, "orig_md5": md5, "orig_path": row["path"],
            "permalink": row.get("permalink") if isinstance(row.get("permalink"), str) else None,
        }, None
    except Exception as e:
        return None, ("decode_error", src, repr(e))

out_file = os.path.join(a.out, "gold_flat_with_images.parquet")
tmp_file = out_file + ".part"
writer = pq.ParquetWriter(tmp_file, schema, compression="zstd")
n_obj = n_img_obj = n_img = 0
by_museum = {}
pool = ThreadPoolExecutor(max_workers=a.workers)
recs = gold.to_dict("records")
for i in range(0, len(recs), a.batch):
    chunk = recs[i:i + a.batch]
    jobs, owners = [], []
    for r in chunk:
        v = views.get(r["card_id"])
        if v is not None:
            for _, vr in v.iterrows():
                jobs.append(vr)
                owners.append(r["card_id"])
    results = list(pool.map(load_one, jobs)) if jobs else []
    got = {}
    for cid, vr, (res, err) in zip(owners, jobs, results):
        if err:
            problems.append((cid,) + err)
        else:
            got.setdefault(cid, []).append(res)
    cols = {n: [] for n in schema.names}
    for r in chunk:
        imgs = got.get(r["card_id"], [])
        imgs.sort(key=lambda d: (d["rank"], d["view_no"]))
        cols["card_id"].append(r["card_id"])
        for c in gold_cols:
            cols[c].append(r[c] if isinstance(r[c], str) else None)
        cols["has_image"].append(bool(imgs))
        cols["n_images"].append(len(imgs))
        cols["images"].append(imgs)
        n_obj += 1
        m = r["museum_name"]
        d = by_museum.setdefault(m, [0, 0, 0])
        d[0] += 1
        if imgs:
            n_img_obj += 1; d[1] += 1; d[2] += len(imgs); n_img += len(imgs)
    writer.write_table(pa.Table.from_pydict(cols, schema=schema))
    print(f"\r{n_obj:,}/{len(recs):,} objects, {n_img:,} photos, {time.time()-t0:,.0f}s", end="", flush=True)
writer.close()
os.replace(tmp_file, out_file)
print()

# ---------- verification: re-read the finished file ----------
pf = pq.ParquetFile(out_file)
chk_obj = chk_with = chk_img = bad = 0
seen_cards = set()
for g in range(pf.num_row_groups):
    t = pf.read_row_group(g, columns=["card_id", "museum_name", "source_key", "has_image", "n_images", "images"]).to_pylist()
    for r in t:
        chk_obj += 1
        if r["card_id"] in seen_cards:
            bad += 1
        seen_cards.add(r["card_id"])
        if r["card_id"] != f"{r['museum_name'].lower()}:{r['source_key']}":
            bad += 1
        if r["has_image"] != (r["n_images"] > 0) or r["n_images"] != len(r["images"]):
            bad += 1
        if r["has_image"]:
            chk_with += 1
        for im in r["images"]:
            chk_img += 1
            try:
                Image.open(io.BytesIO(im["jpeg"])).verify()
            except Exception:
                bad += 1
            if im["orig_path"].split("\\")[-2].lower() != r["museum_name"].lower():
                bad += 1   # the photo's folder (museum) must equal the object's museum
exp_obj = len(recs)
exp_with = sum(1 for r in recs if r["card_id"] in views)
exp_img = sum(len(views[r["card_id"]]) for r in recs if r["card_id"] in views)

rep = []
rep.append(f"gold_flat_with_images.parquet  built in {time.time()-t0:,.0f} s")
rep.append(f"size: {os.path.getsize(out_file)/1e9:.2f} GB   max side: {a.max_side}px   jpeg quality: {a.quality}")
rep.append(f"objects: {chk_obj:,} (expected {exp_obj:,})")
rep.append(f"objects with photos: {chk_with:,} (expected {exp_with:,})   without: {chk_obj-chk_with:,}")
rep.append(f"photos: {chk_img:,} (expected {exp_img:,})")
rep.append("per museum (objects / with photos / photos):")
for m, d in sorted(by_museum.items()):
    rep.append(f"  {m}: {d[0]:,} / {d[1]:,} / {d[2]:,}")
rep.append(f"consistency failures: {bad}")
rep.append(f"photos that could not be read: {len(problems)}")
ok = (chk_obj == exp_obj and chk_with == exp_with and chk_img == exp_img - len(problems) and bad == 0)
rep.append("RESULT: " + (("PASS" if not problems else f"PASS, but {len(problems)} photos could not be read (see gold_with_images_problems.csv)") if ok else "CHECK THE LINES ABOVE"))
open(os.path.join(a.out, "gold_with_images_report.txt"), "w", encoding="utf-8").write("\n".join(rep))
if problems:
    pd.DataFrame(problems, columns=["card_id", "problem", "path", "detail"]).to_csv(
        os.path.join(a.out, "gold_with_images_problems.csv"), index=False)

# ---------- contact sheet: 4 random objects per museum, title under each photo ----------
try:
    from PIL import ImageDraw
    import random
    random.seed(7)
    pick = []
    rows = {}
    for g in range(pf.num_row_groups):
        for r in pf.read_row_group(g, columns=["card_id", "museum_name", "title", "object_number", "n_images", "images"]).to_pylist():
            if r["n_images"]:
                rows.setdefault(r["museum_name"], []).append(r)
    for m in sorted(rows):
        pick += random.sample(rows[m], min(4, len(rows[m])))
    W, H = 224, 250
    sheet = Image.new("RGB", (W * 4, H * ((len(pick) + 3) // 4)), "white")
    for k, r in enumerate(pick):
        im = Image.open(io.BytesIO(r["images"][0]["jpeg"])).convert("RGB"); im.thumbnail((W - 6, 200))
        x, y = (k % 4) * W, (k // 4) * H
        sheet.paste(im, (x + 3, y + 3))
        d = ImageDraw.Draw(sheet)
        d.text((x + 4, y + 206), f"{r['museum_name']} {r['object_number']}", fill="black")
        d.text((x + 4, y + 220), (r["title"] or "")[:34], fill="black")
        d.text((x + 4, y + 234), f"{r['n_images']} photo(s)", fill="gray")
    sheet.save(os.path.join(a.out, "gold_with_images_check_sheet.jpg"), quality=88)
except Exception as e:
    print("contact sheet skipped:", e)

print("\n".join(rep))
sys.exit(0 if ok else 1)
