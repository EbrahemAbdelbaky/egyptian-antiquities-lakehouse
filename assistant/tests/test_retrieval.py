"""Tests of retrieval.py (Phase 2, text side).

The first group builds a tiny index from made-up cards, so it needs no data. The last group checks the real cards: the card of
a validation question's own record must come back among the first hits (a loose floor; the exact recall is in the report).
"""
import json
import os
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import retrieval as R  # noqa: E402
from cardlib import load_config  # noqa: E402

CONFIG = os.environ.get("ASSISTANT_CONFIG", str(ROOT / "config.toml"))


def card(cid, museum, number, title, name="", material=""):
    fields = [{"label": "Object number", "value": number}, {"label": "Title", "value": title}]
    if name:
        fields.append({"label": "Object name", "value": name})
    if material:
        fields.append({"label": "Material", "value": material})
    return {"card_id": cid, "museum": museum, "object_number": number, "fields": fields}


CARDS = [
    card("met:1", "Met", "26.2.167", "Statue of Bastet", "statuette", "bronze"),
    card("met:2", "Met", "2021.41.1", "Bastet holding aegis and basket", "figure", "cupreous metal"),
    card("cle:1", "Cleveland", "1914.552", "Canopic jar", "jar", "limestone"),
    card("cle:2", "Cleveland", "1914.553", "Canopic jar lid", "lid", "limestone"),
    card("lou:1", "Louvre", "E 29800", "Coffin of a priest", "coffin", "wood"),
    card("lou:2", "Louvre", "MG 14826", "Shabti of Seti I", "shabti", "faience"),
    card("lou:3", "Louvre", "N 2128 A", "Stele fragment", "stele", "limestone"),
    card("met:3", "Met", "33.1.185a, g", "Cosmetic box with lid", "box", "ivory"),
]


@pytest.fixture(scope="module")
def index(tmp_path_factory):
    p = tmp_path_factory.mktemp("ret") / "cards.jsonl"
    p.write_text("\n".join(json.dumps(c) for c in CARDS) + "\n", encoding="utf-8")
    return R.TextIndex.build(p)


# ------------------------------------------------------------------ pieces
def test_tokens_drop_stop_words_and_keep_numbers():
    t = R.tokens("What is the object 26.2.167 made of?")
    assert "26.2.167" in t and "the" not in t and "what" not in t


def test_tokens_fold_accents():
    assert R.tokens("Musée du Louvre") == ["musee", "du", "louvre"]


def test_museum_mentioned_only_when_exactly_one():
    assert R.museum_mentioned("Is it in the Louvre?") == "Louvre"
    assert R.museum_mentioned("The Metropolitan Museum of Art has one") == "Met"
    assert R.museum_mentioned("Louvre or Cleveland?") is None
    assert R.museum_mentioned("Tell me about this statue") is None


@pytest.mark.parametrize("question,key", [
    ("Tell me about 26.2.167", "262167"),
    ("what is MG 14826 made of", "mg14826"),
    ("coffin E 29800 please", "e29800"),
    ("object 33.1.185a, g in the Met", "331185ag"),
    ("N 2128 A is what?", "n2128a"),
])
def test_number_candidates_contain_the_written_number(question, key):
    assert key in R.number_candidates(question)


def test_number_candidates_ignore_plain_words():
    assert R.number_candidates("Tell me about this statue") == set()


# ------------------------------------------------------------------ the index
def test_exact_number_finds_the_card_first(index):
    hits = index.search("What can you tell me about 26.2.167?", k=3)
    assert hits[0].card_id == "met:1" and hits[0].number_hit


def test_number_with_prefix_letters(index):
    assert index.search("Who made MG 14826?", k=1)[0].card_id == "lou:2"


def test_number_with_trailing_part_is_found_without_it(index):
    assert index.search("Is 33.1.185a in the Met?", k=1)[0].card_id == "met:3"


def test_title_words_rank_the_right_card(index):
    hits = index.search("a coffin of a priest", k=3)
    assert hits[0].card_id == "lou:1" and not hits[0].number_hit


def test_title_weighs_more_than_material(index):
    # 'limestone' is the material of three cards; 'canopic' is in two titles
    ids = [h.card_id for h in index.search("canopic limestone", k=4)]
    assert set(ids[:2]) == {"cle:1", "cle:2"}


def test_museum_name_boosts_but_does_not_filter(index):
    hits = index.search("Bastet in the Louvre", k=3)
    assert any(h.card_id.startswith("met:") for h in hits)           # a wrong museum named: still found
    plain = index.search("Bastet", k=1)[0].score
    boosted = index.search("Bastet in the Metropolitan", k=1)[0].score
    assert boosted > plain


def test_museum_filter_removes_other_museums(index):
    hits = index.search("limestone", k=8, museum="Cleveland")
    assert hits and all(h.card_id.startswith("cle:") for h in hits)


def test_no_overlap_gives_no_hits(index):
    assert index.search("zzzxxqq unrelated words", k=3) == []


def test_k_limits_the_answer(index):
    assert len(index.search("limestone", k=2)) == 2


def test_scores_are_sorted(index):
    s = [h.score for h in index.search("canopic jar limestone lid", k=5)]
    assert s == sorted(s, reverse=True)


# ------------------------------------------------------------------ decide()
def test_decide_returns_best_k_and_never_refuses_on_score(index):
    assert R.decide(index, "limestone", k=2)[0:1] and len(R.decide(index, "limestone", k=2)) == 2
    assert R.decide(index, "zzzxxqq unrelated words") == []


def test_decide_puts_photo_neighbours_first_without_duplicates(index):
    ids = R.decide(index, "Bastet", k=3, photo_card_ids=["lou:1", "met:1"])
    assert ids[:2] == ["lou:1", "met:1"] and len(ids) == len(set(ids)) == 3


def test_cards_for_numbers_uses_museum_and_keeps_order(index):
    got = R.cards_for_numbers(index, [("The Metropolitan Museum of Art, New York", "26.2.167"), ("Louvre", "MG 14826"),
                                      ("Cleveland", "26.2.167")])
    assert got == ["met:1", "lou:2"]          # the Cleveland line asks for a number that only the Met has


def test_cards_for_numbers_unknown_number_gives_nothing(index):
    assert R.cards_for_numbers(index, [("Met", "99.99.99")]) == []


def test_card_for_object_matches_card_ids():
    assert R.card_for_object("Louvre", "cl010033872") == "louvre:cl010033872"
    assert R.card_for_object("Met", "329767") == "met:329767"


# ------------------------------------------------------------------ the example text
def test_question_of_cuts_the_last_question():
    ex = {"messages": [
        {"role": "user", "content": "RECORDS...\nQUESTION\nfirst question"},
        {"role": "assistant", "content": "a"},
        {"role": "user", "content": "RECORDS...\nQUESTION\nsecond question"}]}
    assert R.question_of(ex) == "second question"
    assert R.first_question_of(ex) == "first question"


# ------------------------------------------------------------------ the real cards
@pytest.fixture(scope="module")
def real(tmp_path_factory):
    cfg = load_config(CONFIG)
    out = Path(cfg["paths"]["out_dir"])
    cards, ex = out / "cards.jsonl", out / "examples_validation.jsonl"
    if not cards.exists() or not ex.exists():
        pytest.skip("real cards / validation examples not present")
    return R.TextIndex.build(cards), ex


def test_real_validation_questions_find_their_record(real):
    ix, exfile = real
    rows = [json.loads(line) for line in open(exfile, encoding="utf-8") if line.strip()]
    rows = [r for r in rows if r.get("gold") and not r.get("images")][::7][:150]
    hit = 0
    for r in rows:
        gold = set(r["gold"])
        got = {h.card_id for h in ix.search(R.first_question_of(r), k=5)}
        hit += bool(gold & got)
    assert hit / len(rows) >= 0.6


def test_misspelled_words_find_the_card_words():
    ix = R.TextIndex()
    ix.post = {w: (np.asarray([0], dtype=np.int32), np.asarray([1.0], dtype=np.float32)) for w in ("ahmose", "tutankhamun", "faience", "bowl")}
    assert [w for w, _ in ix.close_words("ahmos")] == ["ahmose"]
    assert ix.close_words("tutankamun")[0][0] == "tutankhamun"
    assert ix.close_words("bowl") == []          # a word the cards use is left alone
    assert ix.close_words("xyzzy") == []          # nothing close: nothing added
