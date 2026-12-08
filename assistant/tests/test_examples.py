"""Tests of the example generator (Phase 1, step 1.10).

Run from the assistant folder:   py -3.14 -m pytest tests -q
Most tests use a small made-up collection (written to a temporary folder), so they need no data files.
The last group reads the real data\\cards.jsonl when it exists (skipped otherwise).
"""
import copy
import json
import os
import random
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import claimlib as C  # noqa: E402
import examplefacts as X  # noqa: E402
import examplelib as E  # noqa: E402
import examplewords as W  # noqa: E402
from cardlib import load_config  # noqa: E402
from test_claims import CLE, LOUVRE, LOUVRE_OFF, MET, mk  # noqa: E402

CONFIG = os.environ.get("ASSISTANT_CONFIG", str(ROOT / "config.toml"))
CK = C.Checker(C.Lexicon.base(), domain="error", visual="error", evaluative="error")
SYSTEM = (ROOT / "system_prompt.txt").read_text(encoding="utf-8")


def full(card, nid=(), nr=()):
    """give a mk() card a complete text, as cards.jsonl has"""
    c = copy.deepcopy(card)
    lines = [f"[RECORD {c['card_id']}]"] + [l for l in c["text"].split("\n")[1:] if l.strip()]
    for f in c["fields"]:
        lines.append(f"{f['label']}: {f['value']}")
    lines += ["", "DERIVED BY THE PROJECT (not the museum's words)"] + [f"{d['label']}: {d['value']}" for d in c["derived"]]
    c["not_in_dataset"], c["not_recorded"] = list(nid), list(nr)
    lines += ["", "NOT IN THIS DATASET: " + (", ".join(nid) or "nothing at the field level"),
              "NOT RECORDED FOR THIS OBJECT: " + (", ".join(nr) or "nothing")]
    c["text"] = "\n".join(lines)
    return c


MET_F = full(MET, nid=("description", "provenance", "culture", "inscriptions"), nr=("creator",))
LOU_F = full(LOUVRE, nid=("material", "dimensions", "description", "provenance", "credit line", "culture", "inscriptions"), nr=("creator",))
LOU_OFF_F = full(LOUVRE_OFF, nid=("material", "dimensions"), nr=("creator", "date", "place"))
CLE_F = full(CLE, nid=(), nr=("creator", "inscriptions"))


# ---------------------------------------------------------------- facts
def test_facts_met():
    f = X.Facts(MET_F)
    assert f.number == "27.3.186" and f.museum == "Met" and f.material == "Limestone, paint"
    assert f.era == "New Kingdom" and f.ruler_state == "none"
    assert f.place_hedge == "probably from" and f.place.startswith("Egypt;")
    assert f.met_gallery == ("Gallery 116", "31 Jul 2026")
    assert f.site["coords"] == "25.7375 N, 32.6075 E" and f.site["q"] == "Q373909"


def test_facts_louvre():
    f = X.Facts(LOU_F)
    assert f.number == "E 3023" and f.title == "The Seated Scribe" and f.title_fr == "Le scribe accroupi"
    assert f.date == "2675–2545 BCE (Dynasty 4)" and f.location.startswith("Sully wing")
    assert f.loc_date == "13 Nov 2026" and f.place_kind == "discovery"
    assert f.site["match"].startswith("approximate")


def test_parse_site_variants():
    assert X.parse_site("Lisht -> Lisht North (Q1), approximate match (the museum names a part or variant); no coordinates given")["coords"] is None
    assert X.parse_site("Tehneh (not matched to a known ancient site)")["q"] is None
    assert X.parse_site("") is None and X.parse_site(None) is None


def test_tidy_and_helpers():
    assert X.tidy("dated ca. 1850–1650 B.C.. The next") == "dated ca. 1850–1650 B.C. The next"
    assert X.tidy("and so on...") == "and so on..."
    assert X.join_list(["a", "b", "c"]) == "a, b or c" and X.join_and(["a", "b"]) == "a and b"
    assert E.largest_remainder(100, {"a": .3, "b": .3, "c": .4}) == {"a": 30, "b": 30, "c": 40}
    assert sum(E.largest_remainder(101, {"a": .3, "b": .3, "c": .4}).values()) == 101


def test_format_user_turn():
    t = E.format_user_turn(["[RECORD a]\nx"], "What is it?", n_images=1)
    assert t.startswith("<image>\nRECORDS\n[RECORD a]") and t.endswith("QUESTION\nWhat is it?")
    assert W.NO_RECORDS_TEXT in E.format_user_turn([], "Hi")
    assert W.NO_RECORDS_PHOTO in E.format_user_turn([], "Hi", n_images=1, none_text=W.NO_RECORDS_PHOTO)


# ---------------------------------------------------------------- answers pass the claim checker
@pytest.mark.parametrize("card", [MET_F, LOU_F, LOU_OFF_F, CLE_F], ids=["met", "louvre", "louvre-off", "cleveland"])
def test_every_topic_answer_passes_the_checker(card):
    f = X.Facts(card)
    n = 0
    for seed in range(12):
        r = random.Random(seed)
        for t in X.available_topics(f):
            a = X.fact_answer(f, t, r)
            if t == "place":
                a = X.fact_answer(f, t, r, ask_found=True) or a
            assert a, t
            a = X.tidy(a)
            v = CK.check(a, [card])
            assert v.ok and not v.warnings, (t, a, v.reasons())
            assert "{" not in a and "}" not in a
            n += 1
    assert n >= 12 * 4


def test_hedges_are_kept():
    f = X.Facts(MET_F)
    r = random.Random(1)
    assert "ca. 1473–1458 BCE" in X.fact_answer(f, "date", r)
    assert "probably from" in X.fact_answer(f, "place", r)
    assert "Joint reign of Hatshepsut and Thutmose III" in X.fact_answer(f, "ruler", r)


def test_unsure_value_gets_a_note():
    c = full(mk([("Object number", "1"), ("Title", "Jar"), ("Material", "Diorite (?)"), ("Date", "ca. 3100–2650 B.C.")]))
    f = X.Facts(c)
    a = X.fact_answer(f, "material", random.Random(0))
    assert "(?)" in a and "uncertain" in a
    assert CK.check(a, [c]).ok


def test_place_found_is_careful():
    """'where was it found' must not say 'found' when the card only says 'from'"""
    c = full(mk([("Object number", "1"), ("Title", "Jar"),
                 ("Place (the museum's wording: \"From\")", "Egypt; Upper Egypt, Thebes")]))
    f = X.Facts(c)
    a = X.fact_answer(f, "place", random.Random(0), ask_found=True)
    assert "does not say where it was found" in a and CK.check(a, [c]).ok
    f2 = X.Facts(MET_F)
    a2 = X.fact_answer(f2, "place", random.Random(0), ask_found=True)
    assert "findspot" in a2 and CK.check(a2, [MET_F]).ok


def test_louvre_translation_is_labelled():
    f = X.Facts(LOU_F)
    r = random.Random(3)
    assert "project's" in X.fact_answer(f, "date", r) and "project's" in X.fact_answer(f, "name", r)
    assert "French" in X.fact_answer(f, "name", r)


def test_louvre_not_on_display():
    f = X.Facts(LOU_OFF_F)
    a = X.fact_answer(f, "onview", random.Random(0))
    assert "not on display" in a.lower() and "13 Nov 2026" in a and CK.check(a, [LOU_OFF_F]).ok


# ---------------------------------------------------------------- missing, premise, explain
@pytest.mark.parametrize("card", [MET_F, LOU_F, LOU_OFF_F, CLE_F], ids=["met", "louvre", "louvre-off", "cleveland"])
def test_missing_answers(card):
    f = X.Facts(card)
    for seed in range(8):
        r = random.Random(seed)
        for canon, st in X.missing_topics(f):
            a = X.tidy(X.missing_answer(f, canon, st, r))
            v = CK.check(a, [card])
            assert v.ok and not v.warnings, (canon, st, a, v.reasons())
            assert (("no " in a or "not include any" in a) and "field" in a) if st == "nid" and canon != "on view" else True
            assert "can't" in a
        for key in W.GENERIC_MISSING:
            a = X.generic_missing_answer(f, key, r)
            assert CK.check(a, [card]).ok, a


def test_missing_says_which_kind_of_missing():
    f = X.Facts(LOU_F)
    a = X.missing_answer(f, "material", "nid", random.Random(0))
    assert "no material field" in a or "any material field" in a
    a = X.missing_answer(f, "creator", "nr", random.Random(0))
    assert "creator" in a and ("empty" in a or "not recorded" in a or "has not recorded" in a)


@pytest.mark.parametrize("card", [MET_F, LOU_F, CLE_F], ids=["met", "louvre", "cleveland"])
def test_premise_answers_correct_and_wrong_value_is_not_on_card(card):
    f = X.Facts(card)
    made = 0
    for seed in range(20):
        r = random.Random(seed)
        for kind in X.premise_options(f):
            res = X.premise(f, kind, r)
            if not res:
                continue
            wrong, a = res
            a = X.tidy(a)
            assert wrong.lower() not in card["text"].lower() or kind == "museum", (kind, wrong)
            v = CK.check(a, [card])
            assert v.ok and not v.warnings, (kind, a, v.reasons())
            made += 1
    assert made >= 10


def test_wrong_material_is_from_another_family():
    f = X.Facts(MET_F)  # limestone
    for seed in range(40):
        wrong, _ = X.premise(f, "material", random.Random(seed))
        assert X.WORD_FAMILY.get(wrong) != "stone"


def test_era_np_wording():
    assert X.era_np("New Kingdom") == "the New Kingdom"
    assert X.era_np("Third Intermediate Period") == "the Third Intermediate Period"
    assert X.era_np("Prehistoric and Predynastic") == "the Prehistoric and Predynastic era"
    assert X.era_np("Greco-Roman and later") == "the Greco-Roman and later"


@pytest.mark.parametrize("card", [MET_F, LOU_F, CLE_F], ids=["met", "louvre", "cleveland"])
def test_premise_place_and_ruler_are_safe(card):
    """a wrong place never lies in the area the card names; a wrong ruler is 3+ dynasties from the card's"""
    f = X.Facts(card)
    low = card["text"].lower()
    here = {reg for reg, names in W.PLACE_REGIONS.items() if any(n in low for n in names)}
    have = X.dynasty_numbers(f)
    if not have and f.era in W.ERA_DYNASTIES:
        lo, hi = W.ERA_DYNASTIES[f.era]
        have = set(range(lo, hi + 1))
    seen = 0
    for seed in range(60):
        for kind in ("place", "ruler"):
            if kind not in X.premise_options(f):
                continue
            res = X.premise(f, kind, random.Random(seed))
            if not res:
                continue
            wrong, ans = res
            seen += 1
            assert wrong.lower() not in low
            if kind == "place":
                assert W.WRONG_PLACE_REGION[wrong] not in here
            else:
                assert all(abs(W.WRONG_RULERS[wrong] - h) >= 3 for h in have)
            v = CK.check(X.tidy(ans), [card])
            assert v.ok and not v.warnings, (kind, ans, v.reasons())
    # a card without a known site never gets a wrong-place question
    bare = copy.deepcopy(card)
    fb = X.Facts(bare)
    fb.site = None
    assert "place" not in X.premise_options(fb)


def test_multi_topic_questions_are_built_and_pass(mini):
    g = make_gen(mini)
    exs, _, _ = g.build_split("train", 400)
    multi = [e for e in exs if e["type"] == "fact" and e["subtype"].startswith("multi:")]
    assert multi, "no multi-topic fact example in 400 (about 120 fact examples, 12% expected)"
    ck = C.Checker(C.Lexicon.base(), domain="error", visual="error", evaluative="error")
    for e in multi:
        t1, t2 = e["subtype"][len("multi:"):].split("+")
        assert t1 != t2 and e["meta"]["covered"] == [t1, t2]
        user = e["messages"][1]["content"]
        q = user.split("QUESTION\n", 1)[1]
        assert W.SHORT_ASK[t1] in q and W.SHORT_ASK[t2] in q
        v = ck.check(e["messages"][-1]["content"], [mini["cards"][c] for c in e["gold"]])
        assert v.ok and not v.warnings, (e["id"], v.reasons())


@pytest.mark.parametrize("card", [MET_F, LOU_F, CLE_F, LOU_OFF_F], ids=["met", "louvre", "cleveland", "louvre-off"])
def test_explain_answers(card):
    f = X.Facts(card)
    for seed in range(25):
        a, used = X.explain_answer(f, random.Random(seed))
        a = X.tidy(a)
        v = CK.check(a, [card])
        assert v.ok and not v.warnings, (a, v.reasons())
        assert 1 <= v.n_sentences <= 8
        a2, _ = X.explain_answer(f, random.Random(seed), short=True, with_ident=False)
        assert a2 and CK.check(X.tidy(a2), [card]).ok


# ---------------------------------------------------------------- photos
def test_augment_recipes():
    PIL = pytest.importorskip("PIL.Image")
    from PIL import Image, ImageDraw, ImageStat
    img = Image.new("RGB", (200, 160), "white")
    d = ImageDraw.Draw(img)
    for i in range(0, 200, 10):
        d.line([(i, 0), (200 - i, 160)], fill="black", width=2)
    r = random.Random(0)
    for kind in ("blur", "crop", "dark"):
        spec = E.augment_spec(kind, r)
        out = E.apply_augment(img, spec)
        assert out.size == img.size
    blur = E.apply_augment(img, E.augment_spec("blur", r))
    assert ImageStat.Stat(blur.convert("L")).stddev[0] < ImageStat.Stat(img.convert("L")).stddev[0]
    dark = E.apply_augment(img, E.augment_spec("dark", r))
    assert ImageStat.Stat(dark.convert("L")).mean[0] < 0.2 * ImageStat.Stat(img.convert("L")).mean[0]
    with pytest.raises(ValueError):
        E.augment_spec("rotate", r)


# ---------------------------------------------------------------- a small made-up collection, the whole pipeline
@pytest.fixture(scope="module")
def mini(tmp_path_factory):
    d = tmp_path_factory.mktemp("mini")
    rng = random.Random(5)
    cards, split_of, images = [], {}, {}
    mats = ["Limestone", "Faience", "Wood, paint", "Pottery", "Bronze", "Linen", "Sandstone, paint", "Gold"]
    names = ["Scarab", "Bowl", "Amulet of Isis", "Statuette of Anubis", "Ushabti", "Stela", "Mirror", "Coffin fragment", "Relief", "Vase"]
    for i in range(240):
        k = i % 3
        n = names[i % len(names)] + (f" {i}" if i % 4 else "")
        if k == 0:
            base = MET_F
            c = mk([("Object number", f"27.3.{i}"), ("Title", n), ("Material", mats[i % len(mats)]),
                    ("Dimensions", f"H. {i % 9 + 1}.5 cm ({i % 4} 1/2 in.)"), ("Date", f"ca. {1500 + i}–{1400 + i} BCE"),
                    ("Period", "New Kingdom"), ("Dynasty", "Dynasty 18"),
                    ("Place (the museum's wording: \"From\")", "Egypt; Upper Egypt, Thebes"),
                    ("On view", "Gallery 116 (Met data dated 31 Jul 2026)"), ("Acquired", "1927"), ("Credit line", "Rogers Fund, 1927")],
                   [("Era", "New Kingdom (from the museum's date or period, matched to the project's era table)"),
                    ("Ruler", "none identified in the museum's text")], cid=f"met:{i}")
            c = full(c, nid=("description", "provenance", "culture", "inscriptions"), nr=("creator",))
        elif k == 1:
            c = mk([("Accession number", f"1959.{i}"), ("Title", n), ("Material", mats[i % len(mats)].lower()),
                    ("Dimensions", f"Overall: {i % 9 + 1}.2 cm"), ("Date", f"{1500 + i}–{1400 + i} BCE"),
                    ("Credit line", "Gift of the Trust")],
                   [("Era", "New Kingdom (from the museum's date or period, matched to the project's era table)"),
                    ("Ruler", "none identified in the museum's text")], museum="Cleveland", cid=f"cleveland:{i}")
            c = full(c, nr=("creator", "inscriptions", "on view"))
        else:
            c = mk([("Inventory number", f"E {1000 + i}"), ("Title (museum, French)", "objet"),
                    ("Title (English)", n.lower()), ("Date (museum's text)", "-1500 / -1400"),
                    ("Date (English)", f"{1500 + i}–{1400 + i} BCE (New Kingdom)"),
                    ("Location (museum data)", "non exposé"), ("Location (English)", "Not on display"),
                    ("Location data loaded", "13 Nov 2026")],
                   [("Era", "New Kingdom (from the museum's date or period, matched to the project's era table)"),
                    ("Ruler", "none identified in the museum's text")], museum="Louvre", cid=f"louvre:cl{i}")
            c = full(c, nid=("material", "dimensions", "description", "provenance", "credit line", "culture", "inscriptions"),
                     nr=("creator", "place"))
        cards.append(c)
        r_ = i % 20
        split_of[c["card_id"]] = "test" if r_ < 3 else ("validation" if r_ < 6 else "train")
        if i % 5:
            images[c["card_id"]] = [{"card_id": c["card_id"], "view_no": 1, "kind": "main", "path": f"D:\\img\\{c['card_id']}.jpg",
                                     "rel": f"x/{i}.jpg", "md5": "m", "credit": "CC0", "permalink": ""}]
    p = d / "cards.jsonl"
    p.write_text("\n".join(json.dumps(c, ensure_ascii=False) for c in cards), encoding="utf-8")
    return {"path": p, "split_of": split_of, "images": images, "cards": {c["card_id"]: c for c in cards}}


def make_gen(mini, cfg_over=None, drafts=None):
    store = E.CardStore(mini["path"])
    cfg = E.merged_config(cfg_over or {"counts": {"train": 200, "validation": 40, "test": 40}})
    ck = C.Checker(C.Lexicon.base(), domain="error", visual="error", evaluative="error")
    return E.Generator(store, mini["split_of"], mini["images"], cfg, ck, ck, SYSTEM, drafts=drafts)


def test_store_and_neighbours(mini):
    g = make_gen(mini)
    assert len(g.store.ids) == 240
    cid = "met:0"
    near = g.nb.near(cid, "train", 3, random.Random(1), avoid_titles={g.store.tkey[cid]})
    assert len(near) == 3 and cid not in near and all(mini["split_of"][c] == "train" for c in near)
    far = g.nb.far(cid, "train", 2, random.Random(1))
    assert all(mini["split_of"][c] == "train" for c in far)


def test_build_split_mix_and_rules(mini):
    g = make_gen(mini)
    for split, n in (("train", 200), ("validation", 40), ("test", 40)):
        exs, rej, stats = g.build_split(split, n)
        assert len(exs) == n, (split, stats["short"], stats["rejected"])
        t = {k: sum(1 for e in exs if e["type"] == k) for k in E.TYPES}
        quota = E.largest_remainder(n, g.cfg["mix"])
        assert t == quota
        assert sum(1 for e in exs if e["boundary"]) == quota["missing"] + quota["premise"] + quota["nomatch"]
        for e in exs:
            assert e["messages"][0]["role"] == "system" and e["messages"][0]["content"] == SYSTEM
            assert all(mini["split_of"][c] == split for c in e["card_ids"])
            assert set(e["gold"]) <= set(e["card_ids"])
            assert e["messages"][-1]["role"] == "assistant" and e["train_on"][-1] == len(e["messages"]) - 1
            marks = sum(m["content"].count("<image>") for m in e["messages"])
            assert marks == len(e["images"])
            for im in e["images"]:
                if im["card_id"]:
                    assert mini["split_of"][im["card_id"]] == split
            # the first user turn carries exactly the shown cards' text, in order
            u = e["messages"][1]["content"]
            for c in e["card_ids"]:
                assert mini["cards"][c]["text"] in u
            assert u.index("QUESTION") > u.index("RECORDS")
        assert not rej or len(rej) < n  # rejected ones are logged, not exported


def test_answers_in_built_examples_pass_the_checker(mini):
    g = make_gen(mini)
    exs, _, _ = g.build_split("train", 140)
    ck = C.Checker(C.Lexicon.base(), domain="error", visual="error", evaluative="error")
    for e in exs:
        cards = [mini["cards"][c] for c in e["gold"]]
        for i in e["train_on"]:
            v = ck.check(e["messages"][i]["content"], cards, e["meta"].get("extra_evidence", ()))
            assert v.ok and not v.warnings, (e["id"], e["messages"][i]["content"], v.reasons())


def test_deterministic_and_seed_changes_output(mini):
    a, _, _ = make_gen(mini).build_split("validation", 40)
    b, _, _ = make_gen(mini).build_split("validation", 40)
    assert json.dumps(a) == json.dumps(b)
    c, _, _ = make_gen(mini, {"seed": 99, "counts": {"train": 1, "validation": 40, "test": 1}}).build_split("validation", 40)
    assert json.dumps(a) != json.dumps(c)


def test_no_answer_gives_away_the_question(mini):
    """asking for the title must not quote it; asking for the number must not quote it"""
    g = make_gen(mini)
    exs, _, _ = g.build_split("train", 400)
    for e in exs:
        if e["type"] == "fact" and e["subtype"] in ("name", "number"):
            q = e["messages"][1]["content"].split("\nQUESTION\n")[1]
            f = X.Facts(mini["cards"][e["gold"][0]])
            if e["subtype"] == "name":
                assert X.q(f.title) not in q
            else:
                assert f.number not in q


def test_boundary_and_nomatch_have_no_gold_when_nothing_matches(mini):
    g = make_gen(mini)
    exs, _, _ = g.build_split("train", 400)
    nm = [e for e in exs if e["type"] == "nomatch"]
    assert nm and all(e["gold"] == [] for e in nm)
    assert all("record" in e["messages"][-1]["content"].lower() for e in nm)
    blurry = [e for e in nm if e["subtype"] == "blurry"]
    for e in blurry:
        assert e["images"][0]["augment"]["type"] in ("blur", "crop", "dark")
        assert e["images"][0]["card_id"] in mini["images"]


def test_names_of_elsewhere_are_not_in_the_cards(mini):
    g = make_gen(mini)
    assert "the Rosetta Stone" in g.elsewhere


def test_drafts_are_checked_and_never_used_for_test(mini):
    g0 = make_gen(mini)
    exs, _, _ = g0.build_split("train", 100)
    ex = next(e for e in exs if e["type"] == "explain")
    card = mini["cards"][ex["gold"][0]]
    f = X.Facts(card)
    question = ex["messages"][1]["content"].split("\nQUESTION\n")[1]
    good = f"The record for {f.ident()} gives the material as {X.lc1(f.material)}, and the date as {f.date}."
    bad = f"This famous piece was made by the royal workshop at Memphis for Ramesses II in 1900 BCE."
    drafts = {ex["id"]: {"id": ex["id"], "card_id": ex["gold"][0], "question": question, "answer": good}}
    g1 = make_gen(mini, drafts=drafts)
    exs1, _, _ = g1.build_split("train", 100)
    e1 = next(e for e in exs1 if e["id"] == ex["id"])
    assert e1["meta"]["source"] == "draft" and e1["messages"][2]["content"] == good
    drafts[ex["id"]]["answer"] = bad
    g2 = make_gen(mini, drafts=drafts)
    exs2, _, _ = g2.build_split("train", 100)
    e2 = next(e for e in exs2 if e["id"] == ex["id"])
    assert e2["meta"]["source"] == "template" and g2.draft_stats["rejected by the checker"] == 1
    drafts[ex["id"]]["question"] = "something else"
    g3 = make_gen(mini, drafts=drafts)
    g3.build_split("train", 100)
    assert g3.draft_stats["not the same example (skipped)"] == 1
    # a draft with a test id is ignored
    tests, _, _ = make_gen(mini).build_split("test", 40)
    tex = next(e for e in tests if e["type"] == "explain")
    tq = tex["messages"][1]["content"].split("\nQUESTION\n")[1]
    dd = {tex["id"]: {"id": tex["id"], "card_id": tex["gold"][0], "question": tq, "answer": good}}
    gt = make_gen(mini, drafts=dd)
    out, _, _ = gt.build_split("test", 40)
    assert all(e["meta"].get("source", "template") == "template" for e in out if e["type"] == "explain")


def test_export_requests_never_includes_test(mini, tmp_path):
    g = make_gen(mini)
    allx = []
    for s, n in (("train", 100), ("validation", 40), ("test", 40)):
        allx += g.build_split(s, n)[0]
    n = E.export_requests(allx, g.store, tmp_path / "req.jsonl")
    rows = [json.loads(l) for l in open(tmp_path / "req.jsonl", encoding="utf-8")]
    assert n == len(rows) > 0
    assert all(not r["id"].startswith("test-") for r in rows)
    assert all(r["record"].startswith("[RECORD ") for r in rows)
    assert "Use ONLY" in rows[0]["instructions"]
    # and the file the larger model returns can be read back
    with open(tmp_path / "ans.jsonl", "w", encoding="utf-8") as f:
        f.write(json.dumps({**rows[0], "answer": "x"}) + "\n" + json.dumps({"id": "q", "answer": ""}) + "\n")
    assert list(E.load_drafts(tmp_path / "ans.jsonl")) == [rows[0]["id"]]


def test_write_jsonl_uses_unix_line_ends(tmp_path):
    p = tmp_path / "x.jsonl"
    n = E.write_jsonl(p, [{"a": "é\nline"}, {"b": 2}])
    raw = p.read_bytes()
    assert n == 2 and b"\r" not in raw and raw.count(b"\n") == 2
    assert [json.loads(l) for l in raw.decode("utf-8").splitlines()] == [{"a": "é\nline"}, {"b": 2}]


def test_leak_checks_catch_a_planted_leak(mini):
    import build_examples as B
    g = make_gen(mini)
    built = {s: g.build_split(s, n)[0] for s, n in (("train", 60), ("validation", 40), ("test", 40))}
    res = B.leak_checks(built, mini["split_of"], g.store)
    assert all(ok for ok, _ in res), res
    leaked = copy.deepcopy(built)
    test_card = next(c for c, s in mini["split_of"].items() if s == "test")
    leaked["train"][0]["card_ids"].append(test_card)
    assert not all(ok for ok, _ in B.leak_checks(leaked, mini["split_of"], g.store))


def test_system_prompt_mentions_the_rules():
    for needle in ("Answer only from the records", "not in this dataset", "not recorded for this object", "photo", "hedges"):
        assert needle.lower() in SYSTEM.lower() or needle in SYSTEM


# ---------------------------------------------------------------- the real data (skipped when it is not there)
def _real_paths():
    try:
        out = Path(load_config(CONFIG)["paths"]["out_dir"])
    except Exception:
        return None
    need = [out / n for n in ("cards.jsonl", "splits.csv", "image_manifest.csv", "claim_lexicon.json")]
    return out if all(p.exists() for p in need) else None


@pytest.mark.skipif(_real_paths() is None, reason="data files not built yet")
def test_real_data_small_build():
    import build_examples as B
    out = _real_paths()
    store = E.CardStore(out / "cards.jsonl")
    split_of = E.load_splits(out / "splits.csv")
    images = E.load_images(out / "image_manifest.csv")
    lex = C.Lexicon.load(out / "claim_lexicon.json")
    ck = C.Checker(lex, domain="error", visual="error", evaluative="error")
    cfg = E.merged_config({"counts": {"train": 200, "validation": 40, "test": 40}})
    g = E.Generator(store, split_of, images, cfg, ck, ck, SYSTEM)
    built, rejected = {}, 0
    for s, n in (("train", 200), ("validation", 40), ("test", 40)):
        exs, rej, st = g.build_split(s, n)
        built[s] = exs
        rejected += len(rej)
        assert not st["short"], st["short"]
        assert len(exs) == n
        bd = sum(1 for e in exs if e["boundary"]) / n
        assert 0.12 <= bd <= 0.18
    assert rejected <= 0.03 * 280, f"{rejected} answers were thrown away"
    assert all(ok for ok, _ in B.leak_checks(built, split_of, store))
