r"""link_orphans.py - make every photo file in D:\data\bronze\images belong to a collection object.

Reads D:\data\gemma_index\orphan_images.csv (made by audit_orphan_images.py) and does two things:
  1. orphan photos whose object IS in the gold table  -> added to image_manifest.csv (appended at the end, same rules as imagelib.py:
     readable, not a placeholder, Met/Cleveland shown only when the object is flagged open in gold). The manifest file is replaced in place.
  2. orphan photos whose object is NOT in the gold table -> MOVED (not deleted) to D:\data\bronze\images_unlinked\<museum>\

  py -3.14 link_orphans.py            (a minute or two)
"""
import hashlib
import shutil
from pathlib import Path

import pandas as pd
from PIL import Image

MAN = Path(r"D:\gold_app\assistant\data\image_manifest.csv")
ORPH = Path(r"D:\data\gemma_index\orphan_images.csv")
GOLD = r"C:\Users\ebrahem\OneDrive\Desktop\egyptain lakehouse\2_Flattened_Gold_Layer_Dataset\gold_flat_artifact.csv"
UNLINKED = Path(r"D:\data\bronze\images_unlinked")
CREDIT = {"met": "The Metropolitan Museum of Art, New York. Open Access (CC0).", "cleveland": "Cleveland Museum of Art. Open Access (CC0)."}
NAME = {"met": "Met", "cleveland": "Cleveland"}

man = pd.read_csv(MAN, dtype=str, encoding="utf-8-sig")
orph = pd.read_csv(ORPH, dtype=str)
orph = orph[orph["extra_view"] == "False"]
inn = orph[orph["object_is_in_gold"] == "True"].copy()
out = orph[orph["object_is_in_gold"] != "True"].copy()
print(f"{len(inn)} orphan photos of gold objects to link, {len(out)} photos with no gold object to move", flush=True)

g = pd.read_csv(GOLD, dtype=str, low_memory=False, usecols=["museum_name", "source_key", "source_url", "has_open_image"])
g["card_id"] = g["museum_name"].str.lower() + ":" + g["source_key"]
g = g.drop_duplicates("card_id").set_index("card_id")

md5_cards = man.groupby("md5")["card_id"].agg(lambda s: set(s)).to_dict()
next_row = int(man["emb_row"].astype(int).max()) + 1
new, seen_md5 = [], {}
for r in inn.itertuples(index=False):
    cid = f"{r.museum}:{r.object_key}"
    if cid in set(man["card_id"]) or cid not in g.index:
        continue
    md5 = w = h = ""
    usable, why = False, "unreadable"
    try:
        data = Path(r.path).read_bytes()
        md5 = hashlib.md5(data).hexdigest()
        with Image.open(Path(r.path)) as im:
            im.load()
            w, h = im.size
        others = (md5_cards.get(md5, set()) | seen_md5.get(md5, set())) - {cid}
        usable, why = (not others), ("ok" if not others else "placeholder (the same file is used by several objects)")
    except Exception:
        pass
    seen_md5.setdefault(md5, set()).add(cid)
    flag = g.at[cid, "has_open_image"]
    show = usable and flag == "1" and r.museum in CREDIT
    new.append({"card_id": cid, "museum": r.museum, "object_key": r.object_key, "view_no": "1", "kind": "main", "rank": "1", "path": r.path,
                "md5": md5, "width": w, "height": h, "usable": usable, "keep": usable, "show": show,
                "not_shown_because": "" if show or not usable else "Met/Cleveland image not flagged open in Gold", "reason": why, "repeat_of": "",
                "rights_holder": NAME.get(r.museum, ""), "credit": CREDIT.get(r.museum, ""), "permalink": g.at[cid, "source_url"],
                "open_image_flag": flag, "emb_row": str(next_row)})
    next_row += 1
nm = pd.DataFrame(new, columns=list(man.columns))
print(f"manifest rows to add: {len(nm)}  (usable {int((nm['usable'] == True).sum())}, shown {int((nm['show'] == True).sum())})", flush=True)
if len(nm):
    tmp = MAN.with_suffix(".tmp")
    pd.concat([man, nm.astype(str)], ignore_index=True).to_csv(tmp, index=False, encoding="utf-8-sig")
    tmp.replace(MAN)                                                    # the old manifest is replaced, no copy kept
    print("manifest replaced:", MAN, flush=True)

moved = 0
for r in out.itertuples(index=False):
    src = Path(r.path)
    if not src.exists():
        continue
    dst = UNLINKED / r.museum / src.name
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dst))
    moved += 1
print(f"moved {moved} photos to {UNLINKED}", flush=True)
print("next:  py -3.14 build_gold_with_images.py   then   py -3.14 verify_gold_with_images.py   then   py -3.14 add_gemma_index.py")
