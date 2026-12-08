"""Tests of the claim checker (Phase 1, step 1.9).

Run from the assistant folder:   py -3.14 -m pytest tests -q
The first part uses small hand-made cards (no data files needed). The last test reads the real
data\\cards.jsonl if it exists. Set ASSISTANT_CONFIG to use another config file.
"""
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import claimlib as C  # noqa: E402
import claimwords as W  # noqa: E402
from cardlib import load_config  # noqa: E402

CONFIG = os.environ.get("ASSISTANT_CONFIG", str(ROOT / "config.toml"))
CK = C.Checker(C.Lexicon.base())


def mk(fields, derived=(), museum="Met", cid="met:1", not_in=()):
    header = {"Met": "The Metropolitan Museum of Art, New York (United States)",
              "Cleveland": "Cleveland Museum of Art (United States)",
              "Louvre": "Musée du Louvre, Paris (France)"}[museum]
    return {"card_id": cid, "museum": museum, "object_key": "1", "object_number": "27.3.186",
            "text": f"[RECORD {cid}]\nMuseum: {header}\n",
            "fields": [{"label": k, "value": v, "kind": "museum", "src": []} for k, v in fields],
            "derived": [{"label": k, "value": v, "kind": "derived", "src": []} for k, v in derived],
            "not_in_dataset": list(not_in), "not_recorded": [], "left_out": [],
            "source": {"url": "https://www.metmuseum.org/art/collection/search/1", "licence": "", "credit": ""}}


MET = mk([("Object number", "27.3.186"), ("Title", "Scarab Inscribed for the God's Wife Hatshepsut"),
          ("Material", "Limestone, paint"), ("Dimensions", "L. 1.6 cm (5/8 in.); H. 0.7 cm (1/4 in.)"),
          ("Date", "ca. 1473–1458 BCE"), ("Period", "New Kingdom"), ("Dynasty", "Dynasty 18, early"),
          ("Reign", "Joint reign of Hatshepsut and Thutmose III"),
          ("Place (the museum's wording: \"From / Probably from\")", "Egypt; Upper Egypt, Thebes; Deir el-Bahri"),
          ("Findspot", "Temple of Hatshepsut"), ("On view", "Gallery 116 (Met data dated 31 Jul 2026)"),
          ("Acquired", "1927"), ("Credit line", "Rogers Fund, 1927")],
         [("Era", "New Kingdom (from the museum's date or period, matched to the project's era table)"),
          ("Ruler", "none identified in the museum's text"),
          ("Site", "Deir el-Bahri = Deir el-Bahari (Q373909), exact match; 25.7375 N, 32.6075 E")])

LOUVRE = mk([("Inventory number", "E 3023; N 2290; IM 2902"), ("Title (museum, French)", "Le scribe accroupi"),
             ("Title (English)", "The Seated Scribe"), ("Date (museum's text)", "-2675 / -2545 (IVe dynastie)"),
             ("Date (English)", "2675–2545 BCE (Dynasty 4)"), ("Place (museum)", "Place of discovery : Saqqara-Nord"),
             ("Location (museum data)", "Sully, [AE] Salle 635 - L'Ancien Empire, Vitrine 10"),
             ("Location (English)", "Sully wing, room 635 (The Old Kingdom), case 10"),
             ("Location data loaded", "13 Nov 2026")],
            [("Era", "Old Kingdom (from the museum's date or period, matched to the project's era table)"),
             ("Site", "Saqqara-Nord -> Saqqara (Q192134), approximate match (the museum names a part or variant); no coordinates given")],
            museum="Louvre", cid="louvre:cl01", not_in=("material", "dimensions", "credit line"))

LOUVRE_OFF = mk([("Inventory number", "E 7143"), ("Title (museum, French)", "papyrus"),
                 ("Location (museum data)", "non exposé"), ("Location (English)", "Not on display"),
                 ("Location data loaded", "13 Nov 2026")], museum="Louvre", cid="louvre:cl02")

CLE = mk([("Accession number", "1959.186"), ("Title", "Talatat: Nefertiti Offers to the Aten"),
          ("Material", "painted sandstone"), ("Date", "1353–1347 BCE"),
          ("Credit line", "Purchase from the J. H. Wade Fund"),
          ("Provenance", "Mrs. Paul Mallon, Paris, France, Sold to the Cleveland Museum of Art (-1959)"),
          ("Did you know (museum)", "the ankh, being given to her by Aten, the god's gift of life")],
         [("Era", "New Kingdom (from the museum's date or period, matched to the project's era table)"),
          ("Ruler", "Akhenaten (Q81794), named in the museum's text")], museum="Cleveland", cid="cleveland:1")


def ok(answer, card):
    v = CK.check(answer, card)
    assert v.ok, v.reasons()
    return v


def bad(answer, card, kind=None):
    v = CK.check(answer, card)
    assert not v.ok, f"should have been rejected: {answer}"
    if kind:
        assert kind in {f.kind for f in v.errors}, v.reasons()
    return v


# ------------------------------------------------------------------ materials, places, people, periods
def test_what_the_card_says_is_accepted():
    ok("It is made of limestone and paint, from the New Kingdom, Dynasty 18, "
       "and it comes from Thebes, from Deir el-Bahri.", MET)


def test_a_material_not_on_the_card_is_rejected():
    bad("It is made of granite.", MET, "material")
    bad("It was carved in wood.", MET, "material")


def test_a_general_word_is_allowed_but_a_more_specific_word_is_not():
    stone = mk([("Title", "Block"), ("Material", "Stone")])
    ok("It is made of stone.", stone)
    bad("It is made of limestone.", stone, "material")          # the card only says stone
    ok("It is a stone object.", MET)                            # limestone is a stone
    ok("It is made of metal.", mk([("Material", "Copper alloy")]))
    bad("It is made of bronze.", mk([("Material", "Cupreous metal")]), "material")


def test_painted_follows_paint():
    ok("It is painted.", MET)
    bad("It is gilded.", MET, "material")


def test_places_with_variants_and_accents():
    thebes = mk([("Place (museum)", "Place of discovery : Thèbes")], museum="Louvre", cid="louvre:cl03")
    ok("It was found in Thebes.", thebes)
    ok("It is a Theban piece, found in Thebes.", thebes)
    bad("It comes from Karnak.", MET, "place")
    bad("It comes from Memphis.", MET, "place")


def test_rulers_with_other_spellings():
    c = mk([("Title", "Statue of Thutmose III"), ("Reign", "Reign of Ramesses II")])
    ok("This shows Thoutmosis III, from the time of Ramses II.", c)
    bad("This shows Amenhotep III.", c, "person")


def test_the_numeral_of_a_ruler_must_match():
    c = mk([("Title", "Head of Ramesses IV")])
    ok("This is Ramesses IV.", c)
    bad("This is Ramesses II.", c)


def test_periods():
    bad("It belongs to the Middle Kingdom.", MET, "period")
    bad("It is from the Ptolemaic Period.", MET, "period")
    ok("It is from the New Kingdom.", MET)


def test_an_unknown_capitalised_name_is_rejected_but_a_sentence_first_word_is_fine():
    bad("It was excavated by Herbert Winlock.", MET, "name")
    ok("Honestly, it is a small scarab, 1.6 cm long.", MET)
    ok("Sorry, the record does not list who made it.", MET)


# ------------------------------------------------------------------ numbers
def test_years_and_eras():
    ok("It dates to ca. 1473–1458 BCE.", MET)
    bad("It dates to 1350 BCE.", MET, "year")
    v = bad("It dates to 1473 CE.", MET, "year")
    assert "BCE" in v.errors[0].why
    ok("Around 1470 BCE, within the museum's range.", MET)       # inside the card's range, said as approximate
    bad("It dates to 1470 BCE.", MET, "year")                     # a specific year the card does not give


def test_centuries_and_ages_may_be_worked_out_from_the_card():
    ok("It is from the 15th century BCE.", MET)
    bad("It is from the 12th century BCE.", MET, "century")
    ok("It is about 3,500 years old.", MET)
    ok("It is more than 3,000 years old.", MET)
    bad("It is about 2,000 years old.", MET, "age")
    bad("It is about 3,500 years old.", mk([("Title", "A bowl")]), "age")      # no date on the card


def test_the_museum_may_write_a_century_itself():
    c = mk([("Date", "4th century CE")])
    ok("It is from the 4th century CE.", c)
    bad("It is from the 5th century CE.", c, "century")


def test_dynasties():
    ok("It belongs to Dynasty 18.", MET)
    ok("It belongs to the 18th Dynasty.", MET)
    ok("It belongs to the eighteenth dynasty.", MET)
    bad("It belongs to Dynasty 19.", MET, "dynasty")
    ok("It is from Dynasty 4.", LOUVRE)
    ok("It is from the fourth dynasty.", LOUVRE)
    bad("It is from Dynasty XII.", LOUVRE, "dynasty")
    ok("It is from Dynasty XVIII.", MET)
    ok("Fifth Dynasty model.", mk([("Title", "Model, Fifth Dynasty")]))


def test_other_numbers():
    ok("It is 1.6 cm long and 0.7 cm high.", MET)
    bad("It is 2 cm long.", MET, "number")
    ok("It is about 2 cm long.", mk([("Dimensions", "1.6 cm")]))      # rounded, with an approximate word, with a unit
    bad("It is 2 cm long.", mk([("Dimensions", "1.6 cm")]), "number")
    bad("It is in Gallery 120.", MET, "number")
    ok("It is on view in Gallery 116.", MET)
    ok("There are 2 photos of it.", MET)                               # a small count is not a fact
    bad("It was acquired in 1931.", MET, "number")
    ok("The record gives the size as 5/8 in.", MET)
    ok("1,473 is not a year it gives.", mk([("Date", "1473 BCE")]))


def test_the_museums_typo_does_not_break_the_checker():
    ok("W. 1.2 cm I1/2 in.)", mk([("Dimensions", "L. 1.6 cm; W. 1.2 cm I1/2 in.)")]))


def test_prehistoric_years_with_thousands_separators():
    c = mk([("Date", "ca. 300,000–90,000 B.C.")])
    ok("It dates to about 300,000–90,000 BCE.", c)
    bad("It dates to about 90,000 CE.", c, "year")


# ------------------------------------------------------------------ what the record does not say
def test_a_clause_that_says_the_record_does_not_give_it_is_not_a_claim():
    ok("The record does not say whether it came from Karnak.", MET)
    ok("You mentioned Karnak, but the record lists Thebes.", MET)
    ok("It is not recorded who made it; the museum gives no date such as 1350 BCE.", MET)


def test_a_guess_after_the_abstention_is_still_checked():
    bad("The record does not say who made it, but it is probably granite.", MET, "material")
    bad("The record does not say; probably Karnak.", MET, "place")


def test_a_negated_name_is_not_a_claim():
    ok("The record says limestone, not granite.", MET)
    ok("It is from Thebes rather than Karnak.", MET)
    bad("It is granite and limestone.", MET, "material")


def test_topics_the_card_has_no_field_for():
    bad("The inscription names the owner.", MET, "topic")
    bad("It is a large object.", LOUVRE, "topic")
    ok("It is a small scarab.", MET)                                      # the card gives dimensions
    bad("It came from a royal workshop.", MET, "topic")
    ok("The record does not give an inscription.", MET)
    ok("It bears an inscription.", mk([("Inscriptions", "In Greek")]))


# ------------------------------------------------------------------ display
def test_display_claims():
    ok("It is on view in Gallery 116.", MET)
    bad("It is on display.", mk([("Title", "x")]), "display")
    bad("It is currently on display.", LOUVRE_OFF, "display")
    ok("It is not on display.", LOUVRE_OFF)
    bad("It is in storage.", MET, "display")
    bad("It is not on view.", MET, "display")
    bad("It is kept in storage.", mk([("Title", "x")]), "display")
    ok("It is on display in the Sully wing, room 635.", LOUVRE)


# ------------------------------------------------------------------ what happened to the object
def test_found_donated_bought():
    ok("It comes from the Temple of Hatshepsut, its findspot.", MET)
    ok("It was found at the Temple of Hatshepsut.", MET)              # the card has a Findspot field
    bad("It was found in Thebes.", mk([("Place (the museum's wording: \"From\")", "Thebes")]), "event")
    ok("It was found in Saqqara.", LOUVRE)                              # "Place of discovery"
    ok("It was bought with the Rogers Fund.", MET)
    bad("It was donated by a collector.", MET)
    bad("It was donated to the museum.", CLE, "event")                 # the credit line says Purchase
    ok("It was a purchase.", CLE)
    ok("I found a record that matches, and it can be found in Gallery 116.", MET)


def test_a_gift_in_the_description_is_not_a_gift_to_the_museum():
    bad("It was donated to the museum.", CLE)


# ------------------------------------------------------------------ joint reign, evaluative words, use and setting, photo words
def test_a_joint_reign_is_not_one_rulers_alone():
    bad("It was made during the reign of Hatshepsut alone.", MET, "joint")
    bad("It dates to the sole reign of the king.", MET, "joint")
    ok("It comes from the joint reign of Hatshepsut and Thutmose III.", MET)
    ok("It comes from the joint reign of Hatshepsut and Thutmose III, so the record gives no single ruler.", MET)
    ok("This was not the reign of one ruler alone.", MET)
    ok("It was made during the reign of Hatshepsut alone.", mk([("Reign", "Reign of Hatshepsut")]))
    ok("The only record I found is this one.", MET)                        # "only" with no ruler is not a claim
    # the museum's own word is not ours to reject
    c = mk([("Reign", "reign of Thutmose I\u2013early sole Thutmose III")], [("Ruler", "not given as one ruler")])
    ok("The museum writes: early sole Thutmose III.", c)


def test_evaluative_words_need_the_card():
    bad("It is a famous scarab.", MET, "evaluative")
    bad("It is the finest example in the museum.", MET, "evaluative")
    ok("It is a famous scarab.", mk([("Title", "The famous scarab")]))


def test_use_role_and_setting_words_need_the_card_or_its_family():
    bad("It was used in funerary rituals.", MET, "domain")
    bad("It belonged to a priest.", MET, "domain")
    bad("It came from a temple.", mk([("Title", "A bowl")]), "domain")
    ok("It was made for a tomb.", mk([("Title", "Coffin of a woman")]))   # a coffin is funerary
    ok("It shows Nefertiti offering to the Aten.", CLE)                    # the card says "Offers"
    ok("It comes from the temple of Hatshepsut.", MET)                     # "Temple of Hatshepsut" is on the card


def test_the_settings_can_turn_domain_words_into_warnings():
    soft = C.Checker(C.Lexicon.base(), domain="warn")
    v = soft.check("It was used in funerary rituals.", MET)
    assert v.ok and {w.kind for w in v.warnings} == {"domain"}
    off = C.Checker(C.Lexicon.base(), domain="off", visual="off", evaluative="off")
    assert off.check("It is a famous blue scarab used in rituals.", MET).ok


def test_words_about_what_a_photo_shows_are_a_warning_unless_you_say_error():
    v = CK.check("It is shown wearing a crown.", MET)
    assert v.ok and {w.kind for w in v.warnings} == {"visual"}
    strict = C.Checker(C.Lexicon.base(), visual="error")
    assert not strict.check("It is shown wearing a crown.", MET).ok
    assert strict.check("It is a seated figure.", mk([("Title", "Seated scribe")])).ok


# ------------------------------------------------------------------ batch tool
def test_check_answers_reads_a_file_and_counts(tmp_path):
    import check_answers as CA
    cards = tmp_path / "cards.jsonl"
    cards.write_text("\n".join(json.dumps(c, ensure_ascii=False) for c in (MET, LOUVRE)), encoding="utf-8")
    answers = tmp_path / "answers.jsonl"
    rows = [{"id": "a", "card_id": "met:1", "answer": "It is made of limestone."},
            {"id": "b", "card_id": "met:1", "answer": "It is made of granite."},
            {"id": "c", "card_id": None, "answer": "Sorry, I could not find a matching record."},
            {"id": "d", "card_id": None, "answer": "It is made of granite."},
            {"id": "e", "card_ids": ["met:1", "louvre:cl01"], "answer": "One is limestone; the other is from Saqqara."},
            {"id": "f", "card_id": "met:404", "answer": "x"}]
    answers.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    res, report = CA.run(answers, cards, None)
    by = {r["id"]: r for r in res}
    assert by["a"]["ok"] and not by["b"]["ok"] and by["c"]["ok"] and not by["d"]["ok"] and by["e"]["ok"]
    assert "card not found" in by["f"]["error"]
    assert "rejections by kind" in report and "material" in report


# ------------------------------------------------------------------ odd input never crashes
@pytest.mark.parametrize("text", ["", " ", "\n\n", "\U0001F600 ???", "\u0647\u0644 \u0647\u0630\u0627 \u0645\u0646 \u0627\u0644\u062f\u0648\u0644\u0629\u061f 1500", "A" * 5000,
                                  "BCE BCE CE 12 12 -- ;; ;;", "1,,2,,3 4.5.6.7 8/9/10 /// ...", "It is ((((((.",
                                  "Dynasty", "Dynasty XXXXXXXXXX", "9" * 40 + " BCE", "https://", "http://x.y/z?q=1)"])
def test_odd_input_does_not_crash(text):
    v = CK.check(text, MET)
    assert isinstance(v.ok, bool)
    CK.check(text, None)


def test_the_text_of_another_object_is_rejected():
    assert not CK.check("The Seated Scribe dates to 2675\u20132545 BCE, in Dynasty 4, and was found at Saqqara.", MET).ok
    assert not CK.check("It is made of limestone and paint, from Deir el-Bahri, in Gallery 116.", LOUVRE).ok


# ------------------------------------------------------------------ links and ids
def test_links_and_ids():
    ok("See https://www.metmuseum.org/art/collection/search/1 for the record.", MET)
    bad("See https://www.metmuseum.org/art/collection/search/999 for the record.", MET, "url")
    ok("The object number is 27.3.186.", MET)
    bad("The object number is 27.3.187.", MET, "id")
    ok("This is record met:1.", MET)
    bad("This is record met:2.", MET, "id")


# ------------------------------------------------------------------ warnings
def test_a_hedge_is_a_warning_not_a_rejection():
    v = CK.check("It comes from Thebes.", MET)
    assert v.ok
    assert any(w.kind == "hedge" for w in v.warnings)
    v = CK.check("It probably comes from Thebes.", MET)
    assert v.ok and not v.warnings
    v = CK.check("It dates to 1473–1458 BCE.", MET)
    assert v.ok and any(w.kind == "hedge" for w in v.warnings)
    v = CK.check("It dates to about 1473–1458 BCE.", MET)
    assert v.ok and not v.warnings


# ------------------------------------------------------------------ no card
def test_with_no_card_nothing_can_be_claimed():
    assert CK.check("Sorry, I could not find a record that matches your photo.", None).ok
    assert not CK.check("It is made of limestone.", None).ok
    assert not CK.check("It dates to 1350 BCE.", []).ok


def test_evidence_comes_from_values_not_from_labels():
    c = mk([("Material", "Limestone"), ("Provenance", "")])
    bad("It came from a workshop.", c)


# ------------------------------------------------------------------ the verdict object
def test_the_verdict_counts_and_serialises():
    v = CK.check("Hello there. It is made of granite. It dates to 1473 BCE.", MET)
    d = v.to_dict()
    json.dumps(d)
    assert d["n_sentences"] == 3 and d["n_claims"] >= 2 and not d["ok"]
    assert v.n_unchecked >= 1                       # "Hello there." says nothing checkable
    assert all(isinstance(r, str) for r in v.reasons())


def test_the_same_answer_gives_the_same_verdict():
    a = CK.check("It is made of granite from Karnak, 1350 BCE.", MET).to_dict()
    b = CK.check("It is made of granite from Karnak, 1350 BCE.", MET).to_dict()
    assert a == b


# ------------------------------------------------------------------ lexicon built from the cards
def test_lexicon_from_cards_keeps_real_materials_only():
    cards = [mk([("Material", "Gneiss with head and base"), ("Place (museum)", "Tell el-Foo; Valley")]) for _ in range(6)]
    lex = C.lexicon_from_cards(iter(cards), min_material=5)
    used = {w for w, _ in lex["material"]}
    unused = {w for w, _ in lex["_material_not_used"]}
    assert "gneiss" in used and "head" not in used and "head" in unused
    assert any("Tell el-Foo" == w for w, _ in lex["place"])
    # a word like "valley" is a place entry in the data but not a place name: the lexicon refuses it
    lx = C.Lexicon.base()
    lx.add("place", "Valley")
    assert ("valley",) not in lx.index


# ------------------------------------------------------------------ real cards
def test_real_cards_repeating_themselves_are_accepted():
    cfg = load_config(CONFIG)
    path = Path(cfg["paths"]["out_dir"]) / "cards.jsonl"
    if not path.exists():
        pytest.skip("cards.jsonl not built yet")
    import claim_selftest as S
    lex = C.Lexicon.load(Path(cfg["paths"]["out_dir"]) / "claim_lexicon.json")
    ck = C.Checker(lex)
    n = 0
    with open(path, encoding="utf-8") as f:
        for i, line in enumerate(f):
            if i % 97:
                continue                              # about 700 cards spread over the file
            c = json.loads(line)
            ev = C.Evidence(c)
            for name, ans in S.recitals(c):
                v = ck.check_ev(ans, ev)
                assert v.ok, (c["card_id"], name, v.reasons(), ans[:300])
                n += 1
    assert n > 500
