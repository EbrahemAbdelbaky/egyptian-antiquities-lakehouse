"""Tests of ask_api.py with a fake Viewer analysis (no GPU, no model server running)."""
import base64
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import ask_api as AP  # noqa: E402
from cardlib import load_config  # noqa: E402

CONFIG = os.environ.get("ASSISTANT_CONFIG", str(ROOT / "config.toml"))


@pytest.fixture(scope="module")
def svc():
    out = Path(load_config(CONFIG)["paths"]["out_dir"])
    if not (out / "cards.jsonl").exists():
        pytest.skip("real cards not present")
    s = AP.AskService(out, "http://127.0.0.1:9")          # nothing listens there: demo mode
    return s


def some_card(svc, i):
    e = svc.engine()
    cid = e.index.ids[i]
    d = e.store.get(cid)
    return cid, d["museum"], d["object_number"]


def test_status_says_demo_when_no_model_server(svc):
    st = svc.status()
    assert st["mode"] == "demo" and "Demo mode" in st["note"]


def test_text_question_in_demo_mode_is_labelled(svc):
    cid, museum, num = some_card(svc, 1200)
    r = svc.handle({"question": f"What can you tell me about {num}?"}, analyze=None)
    assert r["mode"] == "demo" and "no language model" in r["model"] and r["records"][0]["card_id"] == cid and r["photo"] == {"sent": False}


def test_photo_neighbours_become_the_records(svc):
    cid, museum, num = some_card(svc, 3000)
    seen = []

    def analyze(b):
        seen.append(b)
        return {"gate": {"on": True, "kind": "egyptian"}, "verdict": {"kind": "good"},
                "neighbours": [{"museum": museum, "object_number": num}, {"museum": "Met", "object_number": "no-such-number"}]}
    r = svc.handle({"question": "What is this?", "photo": base64.b64encode(b"\xff\xd8photo").decode()}, analyze)
    assert seen == [b"\xff\xd8photo"]
    assert r["records"][0]["card_id"] == cid and r["photo"]["closest"][0]["object_number"] == num


def test_exact_match_object_comes_first(svc):
    a, ma, na = some_card(svc, 4000)
    b, mb, nb = some_card(svc, 5000)
    res = {"gate": {"on": True, "kind": "egyptian", "in_collection": True}, "verdict": {"kind": "exact", "object": {"museum": ma, "object_number": na}},
           "neighbours": [{"museum": mb, "object_number": nb}]}
    r = svc.handle({"question": "Tell me about this", "photo": base64.b64encode(b"x").decode()}, lambda _: res)
    assert [x["card_id"] for x in r["records"][:2]] == [a, b]


def test_not_egyptian_photo_gets_no_records_from_the_photo(svc):
    called = {}

    def analyze(b):
        called["yes"] = True
        return {"gate": {"on": True, "kind": "outside", "in_collection": False}, "verdict": {"kind": "unusual"},
                "neighbours": [{"museum": "Met", "object_number": "26.2.167"}]}
    r = svc.handle({"question": "zzzxxqq", "photo": base64.b64encode(b"x").decode()}, analyze)
    assert called and r["records"] == [] and r["photo"]["egyptian_check"] == "outside" and r["photo"]["closest"] == []


def test_photo_is_ignored_in_a_followup(svc):
    cid, museum, num = some_card(svc, 800)
    first = svc.handle({"question": f"About {num}"}, None)
    r = svc.handle({"question": "and its size?", "history": first["messages"], "photo": base64.b64encode(b"x").decode()},
                   analyze=lambda b: (_ for _ in ()).throw(AssertionError("analyze must not run on a follow-up")))
    assert r["followup"] and r["photo"] == {"sent": False}


def test_records_carry_the_museum_page(svc):
    r = svc.handle({"question": "Tell me about a scarab amulet"}, analyze=None)
    assert r["records"] and all(x["source_url"].startswith("http") for x in r["records"])
