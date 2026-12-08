"""Tests of the image manifest (Phase 1, step 1.7).

Run from the assistant folder:   py -3.14 -m pytest tests -q
Set ASSISTANT_CONFIG to use another config file (default: config.toml).
The data tests are skipped automatically when the source files are not found.
"""
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import imagelib as I  # noqa: E402
from cardlib import load_config  # noqa: E402

CONFIG = os.environ.get("ASSISTANT_CONFIG", str(ROOT / "config.toml"))
CFG_ALL_ON = {"images": {"show": {"Met": True, "Cleveland": True, "Louvre": True}, "near_duplicate_bits": 4}}


# ------------------------------------------------------------------ small made-up example
def tiny():
    rows = [  # museum, key, view, kind, md5, ok
        ("met", "A", 1, "main", "m1", 1),
        ("met", "A", 2, "extra", "m2", 1),
        ("met", "B", 1, "main", "ph", 1),          # placeholder: the same file ...
        ("louvre", "C", 1, "main", "ph", 1),       # ... is used by another object
        ("met", "D", 1, "main", "x", 1),
        ("met", "D", 2, "extra", "x", 1),          # the same file twice in one object
        ("met", "E", 1, "main", "", 1),            # no fingerprint-able file
        ("met", "F", 1, "main", "f1", 0),          # unreadable
        ("cleveland", "G", 1, "main", "g1", 1),
        ("louvre", "cl1", 2, "extra", "l2", 1),    # extra listed before main, to test the order
        ("louvre", "cl1", 1, "main", "l1", 1),
        ("louvre", "N1", 1, "main", "n1", 1),      # a Louvre-list object held by another museum
    ]
    idx = pd.DataFrame(rows, columns=["museum", "object_key", "view_no", "kind", "md5", "ok"])
    idx["file"] = ["f" + str(i) for i in range(len(idx))]
    idx["width"], idx["height"], idx["row"] = 100, 100, range(len(idx))
    credits = pd.DataFrame({"object_key": ["C", "cl1", "cl1", "N1"], "view_no": ["1", "1", "2", "1"],
                            "credit": ["(c) C", "(c) Louvre main", "(c) Louvre extra", "(c) Musee Dobree / H. Neveu"],
                            "permalink": ["https://l/C", "https://l/cl1", "https://l/cl1", "https://l/N1"]})
    flat = pd.DataFrame({
        "museum_name": ["Met", "Met", "Met", "Met", "Met", "Cleveland", "Louvre", "Louvre", "Louvre"],
        "source_key": ["A", "B", "D", "E", "F", "G", "C", "cl1", "N1"],
        "source_url": ["https://m/A", "https://m/B", "https://m/D", "https://m/E", "https://m/F",
                       "https://c/G", "https://l/C", "https://l/cl1", "https://l/N1"],
        "has_open_image": [1, 1, 0, 1, 1, 1, 0, 0, 0]})
    return idx, credits, flat


def test_placeholder_repeat_and_unreadable():
    idx, credits, flat = tiny()
    m = I.build_manifest(idx, credits, flat, CFG_ALL_ON).set_index(["card_id", "view_no"])
    assert not m.loc[("met:B", 1), "usable"] and not m.loc[("louvre:C", 1), "usable"]
    assert m.loc[("met:B", 1), "reason"].startswith("placeholder")
    assert m.loc[("met:D", 1), "keep"] and not m.loc[("met:D", 2), "keep"]
    assert m.loc[("met:D", 2), "usable"]                                  # still "usable" by the Viewer's rule
    assert m.loc[("met:D", 2), "repeat_of"] == m.loc[("met:D", 1), "emb_row"]
    assert not m.loc[("met:E", 1), "usable"] and not m.loc[("met:F", 1), "usable"]
    assert m.loc[("met:A", 1), "keep"] and m.loc[("met:A", 2), "keep"]


def test_show_needs_keep_switch_and_open_flag():
    idx, credits, flat = tiny()
    m = I.build_manifest(idx, credits, flat, CFG_ALL_ON).set_index(["card_id", "view_no"])
    assert m.loc[("met:A", 1), "show"]
    assert not m.loc[("met:D", 1), "show"]                                # Met object not flagged open
    assert m.loc[("louvre:cl1", 1), "show"]                               # Louvre: no open flag needed (university permission)
    off = {"images": {"show": {"Met": True, "Cleveland": True, "Louvre": False}}}
    m2 = I.build_manifest(idx, credits, flat, off).set_index(["card_id", "view_no"])
    assert not m2.loc[("louvre:cl1", 1), "show"] and m2.loc[("louvre:cl1", 1), "keep"]
    assert m2.loc[("met:A", 1), "show"]


def test_other_holder_is_hidden_by_default_and_shown_by_switch():
    idx, credits, flat = tiny()
    m = I.build_manifest(idx, credits, flat, CFG_ALL_ON).set_index(["card_id", "view_no"])
    assert m.loc[("louvre:N1", 1), "keep"] and not m.loc[("louvre:N1", 1), "show"]
    assert m.loc[("louvre:N1", 1), "rights_holder"] == "other institution"
    on = {"images": {"show": {"Met": True, "Cleveland": True, "Louvre": True}, "show_other_holders": True}}
    m2 = I.build_manifest(idx, credits, flat, on).set_index(["card_id", "view_no"])
    assert m2.loc[("louvre:N1", 1), "show"]


def test_credits_and_order():
    idx, credits, flat = tiny()
    m = I.build_manifest(idx, credits, flat, CFG_ALL_ON).set_index(["card_id", "view_no"])
    assert m.loc[("louvre:cl1", 1), "credit"] == "(c) Louvre main"
    assert m.loc[("louvre:cl1", 2), "credit"] == "(c) Louvre extra"
    assert m.loc[("met:A", 1), "credit"] == I.CREDIT["met"]
    assert m.loc[("met:A", 1), "permalink"] == "https://m/A"
    assert m.loc[("louvre:cl1", 1), "rank"] == 1 and m.loc[("louvre:cl1", 2), "rank"] == 2   # main first
    assert (m[m["show"]]["credit"].fillna("") != "").all()


# ------------------------------------------------------------------ perceptual hash (needs Pillow)
PIL = pytest.importorskip("PIL")


def _picture(path, box, size):
    from PIL import Image, ImageDraw
    im = Image.new("L", (200, 200), 30)
    ImageDraw.Draw(im).rectangle(box, fill=220)
    ImageDraw.Draw(im).ellipse((20, 20, 70, 70), fill=120)
    im.resize(size).save(path)
    return str(path)


def test_dhash_same_picture_at_another_size_is_close(tmp_path):
    a = I.dhash(_picture(tmp_path / "a.png", (90, 40, 180, 160), (200, 200)))
    b = I.dhash(_picture(tmp_path / "b.jpg", (90, 40, 180, 160), (90, 90)))
    c = I.dhash(_picture(tmp_path / "c.png", (10, 120, 100, 190), (200, 200)))
    assert I.hamming(a, b) <= 4
    assert I.hamming(a, c) > 8


def test_near_duplicates_are_dropped_inside_one_object_only():
    idx, credits, flat = tiny()
    base = I.classify_photos(idx)
    # A has two photos: give them the same hash; B-like different object keeps its own
    h = {"m1": "ffff0000ffff0000", "m2": "ffff0000ffff0001", "g1": "ffff0000ffff0000"}
    m = I.mark_near_duplicates(base, h, 4).set_index(["card_id", "view_no"])
    assert m.loc[("met:A", 1), "keep"] and not m.loc[("met:A", 2), "keep"]
    assert m.loc[("met:A", 2), "reason"].startswith("near-duplicate")
    assert m.loc[("cleveland:G", 1), "keep"]                              # same hash in another object: untouched


# ------------------------------------------------------------------ real data
@pytest.fixture(scope="module")
def real():
    if not Path(CONFIG).exists():
        pytest.skip("config file not found")
    cfg = load_config(CONFIG)
    p = cfg["paths"]
    if not Path(p.get("photo_index", "")).exists() or not Path(p["gold_flat"]).exists():
        pytest.skip("source files not found on this machine")
    index = pd.read_csv(p["photo_index"], encoding="utf-8-sig", dtype={"object_key": str, "md5": str})
    credits = pd.read_csv(p["louvre_credits"], encoding="utf-8-sig", dtype=str)
    flat = pd.read_csv(p["gold_flat"], low_memory=False, dtype={"source_key": str})
    return index, credits, flat, I.build_manifest(index, credits, flat, cfg)


def test_same_photos_as_the_viewer(real):
    index, _, _, man = real
    # the Viewer's own formula, copied, as an independent check
    obj = (index["museum"].astype(str) + "|" + index["object_key"].astype(str)).values
    md5 = index["md5"].fillna("").astype(str).values
    ok = (index["ok"].astype(int).values == 1) & (md5 != "")
    shared = pd.Series(md5).map(pd.Series(obj).groupby(md5).nunique()).values > 1
    viewer_valid = ok & ~shared
    assert (man.sort_values("emb_row")["usable"].values == viewer_valid).all()
    assert viewer_valid.sum() == 80816 and man.loc[man.usable, "card_id"].nunique() == 44856
    assert (man.reason.str.startswith("placeholder")).sum() == 3034


def test_objects_per_museum(real):
    man = real[3]
    n = man[man.usable].groupby("museum")["card_id"].nunique().to_dict()
    assert n == {"met": 13005, "cleveland": 1371, "louvre": 30480}


def test_every_shown_photo_has_a_credit_and_a_link(real):
    man = real[3]
    s = man[man["show"]]
    assert (s["credit"].fillna("") != "").all() and (s["permalink"].fillna("") != "").all()
    lou = s[s.rights_holder == "Louvre"]
    assert lou["credit"].str.contains("Louvre").all()
    assert lou["permalink"].str.startswith("https://collections.louvre.fr/").all()


def test_photos_credited_to_other_institutions_follow_the_switch(real):
    index, credits, flat, _ = real
    base = {"show": {"Met": True, "Cleveland": True, "Louvre": True}}
    off = I.build_manifest(index, credits, flat, {"images": {**base, "show_other_holders": False}})
    on = I.build_manifest(index, credits, flat, {"images": {**base, "show_other_holders": True}})
    other_off = off[(off.rights_holder == "other institution") & off.keep]
    other_on = on[(on.rights_holder == "other institution") & on.keep]
    assert len(other_off) > 700 and not other_off["show"].any()
    assert other_off.not_shown_because.str.startswith("credit names another institution").all()
    assert other_on["show"].all()
    assert other_on.credit.str.contains("Dobr|Warszawie|Rennes", regex=True).any()      # the credit names the holder


def test_met_and_cleveland_are_shown_only_when_open(real):
    man = real[3]
    s = man[man["show"] & man.museum.isin(["met", "cleveland"])]
    assert (s["open_image_flag"] == 1).all() if "open_image_flag" in s else True


def test_every_photo_belongs_to_a_card(real):
    _, _, flat, man = real
    ids = set(flat.museum_name.str.lower() + ":" + flat.source_key.astype(str))
    assert set(man.card_id) <= ids


def test_rank_is_1_to_n_inside_a_card_and_emb_rows_are_unique(real):
    man = real[3]
    assert man.emb_row.is_unique and man.emb_row.is_monotonic_increasing
    g = man.groupby("card_id")["rank"]
    assert (g.max() == g.size()).all() and (g.min() == 1).all()


def test_the_three_sample_objects(real):
    man = real[3].set_index("card_id")
    assert len(man.loc[["met:548942"]]) == 1
    assert len(man.loc[["cleveland:135656"]]) == 2
    lou = man.loc[["louvre:cl010006582"]].sort_values("rank")
    assert len(lou) == 2 and lou["show"].all()
    assert lou.iloc[0]["credit"] == "© 2015 Musée du Louvre, Dist. GrandPalaisRmn / Christian Décamps"
