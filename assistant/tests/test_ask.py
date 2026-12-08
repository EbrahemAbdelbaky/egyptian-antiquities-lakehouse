"""Tests of ask_engine.py (Phase 4 backend, no GPU, no real model): the mock model stands in."""
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import ask_engine as A  # noqa: E402
import examplewords as W  # noqa: E402
from cardlib import load_config  # noqa: E402

CONFIG = os.environ.get("ASSISTANT_CONFIG", str(ROOT / "config.toml"))


@pytest.fixture(scope="module")
def out():
    p = Path(load_config(CONFIG)["paths"]["out_dir"])
    if not (p / "cards.jsonl").exists():
        pytest.skip("real cards not present")
    return p


class Said(A.ModelClient):
    """a model that says a fixed thing, and remembers what it was shown"""
    name = "said"

    def __init__(self, text):
        self.text, self.seen = text, []

    def generate(self, messages, images=None):
        self.seen.append(messages)
        return self.text


@pytest.fixture(scope="module")
def engine(out):
    return A.AskEngine(out, A.MockModel())


def first_card_number(engine):
    cid = engine.index.ids[1000]
    return cid, engine.store.get(cid)["object_number"]


def test_question_with_a_number_shows_that_record_first(engine):
    cid, num = first_card_number(engine)
    r = engine.ask(f"What can you tell me about {num}?")
    assert r["records"] and r["records"][0]["card_id"] == cid
    assert r["guard"]["ok"] and not r["guard"]["replaced"]
    assert r["messages"][-1]["role"] == "assistant" and r["messages"][0]["role"] == "user"


def test_prompt_is_the_training_format(out):
    m = Said("The record does not say.")
    e = A.AskEngine(out, m)
    cid = e.index.ids[500]
    num = e.store.get(cid)["object_number"]
    e.ask(f"Tell me about {num}")
    msgs = m.seen[0]
    assert msgs[0]["role"] == "system" and msgs[1]["role"] == "user"
    assert msgs[1]["content"].startswith("RECORDS\n[RECORD ") and "\n\nQUESTION\nTell me about" in msgs[1]["content"]


def test_photo_neighbours_come_first_and_add_the_image_tag(out):
    m = Said("This looks closest to the record.")
    e = A.AskEngine(out, m)
    cid = e.index.ids[2000]
    d = e.store.get(cid)
    r = e.ask("What is this?", photo_objects=[(d["museum"], d["object_number"])], has_photo=True)
    assert r["records"][0]["card_id"] == cid
    assert m.seen[0][1]["content"].startswith("<image>\nRECORDS")


def test_photo_without_any_record_says_so_in_the_prompt(out):
    m = Said("I cannot match this photo.")
    e = A.AskEngine(out, m)
    e.ask("zzzxxqq", has_photo=True)
    assert W.NO_RECORDS_PHOTO in m.seen[0][1]["content"]


def test_followup_reuses_the_first_records_and_does_not_search_again(out):
    m = Said("The record gives no size.")
    e = A.AskEngine(out, m)
    cid = e.index.ids[700]
    num = e.store.get(cid)["object_number"]
    r1 = e.ask(f"About {num}?")
    r2 = e.ask("And how big is it?", history=r1["messages"])
    assert r2["followup"] and [x["card_id"] for x in r2["records"]] == [x["card_id"] for x in r1["records"]]
    last = m.seen[-1]
    assert last[-1] == {"role": "user", "content": "And how big is it?"} and last[1]["content"].startswith("RECORDS")


def test_guard_replaces_an_answer_that_invents_a_fact(out):
    e = A.AskEngine(out, Said("It was found in the tomb of Tutankhamun, carved from solid gold, in 1922, and is the finest piece in the world."))
    cid = e.index.ids[300]
    num = e.store.get(cid)["object_number"]
    r = e.ask(f"Tell me about {num}")
    assert r["guard"]["replaced"] and r["guard"]["reasons"]
    assert "gold" not in r["answer"].lower() and "tutankhamun" not in r["answer"].lower()
    assert "could not phrase a safe answer" in r["answer"]


def test_no_match_question_gets_the_scope_answer(engine):
    r = engine.ask("zzzxxqq qqxxzz")
    assert r["records"] == [] and "none of them matches" in r["answer"]


def test_empty_question_is_an_error(engine):
    assert "error" in engine.ask("   ")
