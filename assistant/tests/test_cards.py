"""Tests of the card builder (Phase 1, step 1.6).

Run from the assistant folder:   py -3.14 -m pytest tests -q
Set ASSISTANT_CONFIG to use another config file (default: config.toml).
The data tests are skipped automatically when the source files are not found.
"""
import os
import re
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import cardlib as C  # noqa: E402

CONFIG = os.environ.get("ASSISTANT_CONFIG", str(ROOT / "config.toml"))


# ------------------------------------------------------------------ pure functions (no data)
@pytest.mark.parametrize("text,expected", [
    ("-2675 / -2545  (IVe dynastie)", "2675–2545 BCE (Dynasty 4)"),
    ("-98", "98 BCE"),
    ("100 / 299  (époque romaine)", "100–299 CE (Roman period)"),
    ("-30 / 395  (époque romaine)", "30 BCE–395 CE (Roman period)"),
    ("-1425 / -1349  (milieu XVIIIe dynastie)", "1425–1349 BCE (mid Dynasty 18)"),
    # an unknown word in the bracket: keep the numbers, drop the guess
    ("-3600 / -3200 (?)  (Nagada II C-D)", "3600–3200 BCE (uncertain)"),
    ("-1539 / -1069  (Thoutmosis III)", "1539–1069 BCE"),
    ("-1295 / -664 (?)  (époque ramesside [?] ; Troisième Période intermédiaire [?])",
     "1295–664 BCE (uncertain; Ramesside period (?); Third Intermediate Period (?))"),
])
def test_louvre_date_rendering(text, expected):
    assert C.render_louvre_date(text) == expected


def test_louvre_date_rendering_refuses_garbage():
    assert C.render_louvre_date("vers la fin du règne") is None


@pytest.mark.parametrize("text,expected", [
    ("Sully, [AE] Salle 635 - L'Ancien Empire, Vitrine 10",
     "Sully wing, room 635 (The Old Kingdom), case 10"),
    ("Sully, [AE] Salle 634 - L'époque thinite, Galerie d'étude, Vitrine ge 1",
     "Sully wing, room 634 (The Thinite period), study gallery, case ge 1"),
    ("non exposé", "Not on display"),
    ("Paris (France), Bibliothèque nationale, Cabinet des Médailles", None),
])
def test_louvre_location_rendering(text, expected):
    assert C.render_louvre_location(text) == expected


@pytest.mark.parametrize("roman,n", [("IV", 4), ("XVIII", 18), ("XXVI", 26), ("XIX", 19), ("XL", 40), ("XXI", 21)])
def test_roman(roman, n):
    assert C.roman_to_int(roman) == n


def test_cleaner_logs_only_real_changes():
    card = C.Card("x:1", "Met", "1", "1")
    c = C.Cleaner(card)
    assert c("[]", "inscriptions") is None
    assert c(float("nan"), "x") is None
    assert c("  two   words  ", "x") == "two words"          # whitespace: no log line
    assert len(card.cleaning) == 1 and card.cleaning[0]["field"] == "inscriptions"


# ------------------------------------------------------------------ real data
@pytest.fixture(scope="module")
def built():
    if not Path(CONFIG).exists():
        pytest.skip("config file not found")
    cfg = C.load_config(CONFIG)
    if not Path(cfg["paths"]["gold_flat"]).exists():
        pytest.skip("source files not found on this machine")
    src = C.Sources(cfg)
    cards = {}
    for row in src.flat.itertuples(index=False):
        card = C.build_card(row, src)
        cards[card.card_id] = card
    return src, cards


def test_every_object_gets_one_card(built):
    src, cards = built
    assert len(cards) == len(src.flat) == 69250
    for museum, n in {"Met": 28159, "Cleveland": 1381, "Louvre": 39710}.items():
        assert sum(c.museum == museum for c in cards.values()) == n


def test_sample_cards_have_the_agreed_lines(built):
    _, cards = built
    met = cards["met:548942"].text()
    assert "Title: Bowl of Grapes" in met
    assert "Dimensions: diam. 7.5 cm (2 15/16in)" in met
    assert "Reign: Joint reign of Hatshepsut and Thutmose III" in met
    assert "Ruler: not given as one ruler" in met                      # joint reign: no single ruler
    assert "Site: Deir el-Bahri = Deir el-Bahari (Q373909), exact match; 25.7375 N, 32.6075 E" in met
    assert "On view: Gallery 116 (Met data dated 31 Jul 2026)" in met

    cle = cards["cleveland:135656"].text()
    assert "Material: painted sandstone\n" in cle                      # no '; []'
    assert "Ruler: Akhenaten (Q81794)" in cle
    assert "approximate match" in cle and " N, " not in cle            # approximate site: no coordinates
    assert "Exposition" not in cle                                     # exhibitions left out
    assert "NOT RECORDED FOR THIS OBJECT: inscriptions, creator" in cle

    lou = cards["louvre:cl010006582"].text()
    assert "Title (museum, French): Le scribe accroupi" in lou
    assert "-> English: The Seated Scribe" in lou
    assert "Date (museum's text): -2675 / -2545 (IVe dynastie)" in lou
    assert "-> English: 2675–2545 BCE (Dynasty 4)" in lou
    assert "Sully wing, room 635 (The Old Kingdom), case 10" in lou
    assert "NOT IN THIS DATASET: material, dimensions, description, provenance, credit line, culture, inscriptions" in lou


def test_no_leftovers_in_any_card(built):
    _, cards = built
    bad = [cid for cid, c in cards.items()
           if re.search(r"\[\]|\bnan\b|\bNone\b|\(no site recorded\)", c.text())]
    assert bad == [], bad[:5]


def test_card_has_the_three_blocks(built):
    _, cards = built
    for c in cards.values():
        t = c.text()
        assert t.startswith(f"[RECORD {c.card_id}]\nMuseum: ")
        assert "\nDERIVED BY THE PROJECT" in t and "\nNOT IN THIS DATASET:" in t and "\nNOT RECORDED FOR THIS OBJECT:" in t


def test_museum_values_are_unchanged_copies_of_the_source(built):
    src, cards = built
    raw = {"Met": src.met, "Cleveland": src.cle, "Louvre": src.lou}
    ws = re.compile(r"\s+")
    checked = 0
    for c in cards.values():
        for f in c.museum_fields:
            if f.kind != "museum" or len(f.src) != 1:
                continue
            original = raw[c.museum].at[c.object_key, f.src[0]]
            assert ws.sub(" ", str(original).replace(" ", " ")).strip() == f.value, (c.card_id, f.label)
            checked += 1
    assert checked > 500_000


def test_coordinates_only_with_an_exact_site_match(built):
    _, cards = built
    for c in cards.values():
        for f in c.derived:
            if f.label == "Site" and " N, " in f.value:
                assert "exact match" in f.value, c.card_id


def test_no_ruler_is_named_for_a_joint_reign(built):
    _, cards = built
    n = 0
    for c in cards.values():
        reign = next((f.value for f in c.museum_fields if f.label == "Reign"), "")
        if "joint reign" in reign.lower():
            ruler = next(f.value for f in c.derived if f.label == "Ruler")
            assert ruler.startswith(("not given as one ruler", "none identified")), (c.card_id, ruler)
            n += 1
    assert n > 0


def test_not_in_dataset_is_the_same_for_every_card_of_a_museum(built):
    _, cards = built
    seen = {}
    for c in cards.values():
        seen.setdefault(c.museum, set()).add(tuple(c.not_in_dataset))
    assert all(len(v) == 1 for v in seen.values()), seen


def test_gold_and_raw_titles_agree(built):
    src, cards = built
    flat = src.flat.set_index(["museum_name", "source_key"])
    bad = 0
    for c in cards.values():
        title = next((f.value for f in c.museum_fields if f.label.startswith("Title") and f.kind == "museum"), None)
        gold = flat.at[(c.museum, c.object_key), "title"]
        if title is None or str(gold).strip() != title:
            bad += 1
    assert bad / len(cards) < 0.005, bad
