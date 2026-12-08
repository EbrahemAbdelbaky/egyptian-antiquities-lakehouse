"""Tests of the evaluation harness (evallib / baselines / ledger / evaluate).

The first group needs no data. The last group scores the real validation questions with trivial systems and checks that the
scorer behaves: the reference answers must score ~100%, answers to ANOTHER question ~0%, a plain refusal only where refusing is right.
"""
import json
import os
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import baselines as BL  # noqa: E402
import claimlib as C  # noqa: E402
import evallib as EV  # noqa: E402
import examplelib as E  # noqa: E402
from cardlib import load_config  # noqa: E402
from ledger import Ledger  # noqa: E402

CONFIG = os.environ.get("ASSISTANT_CONFIG", str(ROOT / "config.toml"))


# ------------------------------------------------------------------ statistics
def test_bootstrap_mean_inside_interval():
    v = [1.0] * 30 + [0.0] * 70
    m, lo, hi = EV.cluster_bootstrap(v, [str(i) for i in range(100)], B=500)
    assert abs(m - 0.3) < 1e-9 and lo < 0.3 < hi and 0.2 < lo and hi < 0.4


def test_bootstrap_is_wider_when_examples_of_one_object_move_together():
    v = [1.0] * 50 + [0.0] * 50
    iid = EV.cluster_bootstrap(v, [str(i) for i in range(100)], B=500)
    clustered = EV.cluster_bootstrap(v, ["a"] * 25 + ["b"] * 25 + ["c"] * 25 + ["d"] * 25, B=500)
    assert (clustered[2] - clustered[1]) > 2 * (iid[2] - iid[1])


def test_bootstrap_is_deterministic():
    v = list(np.random.default_rng(1).integers(0, 2, 200).astype(float))
    c = [str(i // 2) for i in range(200)]
    assert EV.cluster_bootstrap(v, c) == EV.cluster_bootstrap(v, c)


def test_compare_finds_a_real_difference_and_not_a_fake_one():
    mk = lambda ok: [{"id": f"q{i}", "cluster": f"o{i}", "success": s} for i, s in enumerate(ok)]
    a, b = mk([1] * 80 + [0] * 20), mk([1] * 50 + [0] * 50)
    d = EV.compare(a, b)
    assert d["significant"] and d["diff"] > 0.25 and d["n"] == 100
    same = EV.compare(a, mk([1] * 80 + [0] * 20))
    assert not same["significant"] and abs(same["diff"]) < 1e-9


# ------------------------------------------------------------------ the protocol and the ledger
def test_protocol_file_matches_the_code():
    f = json.loads((ROOT / "eval_protocol.json").read_text(encoding="utf-8"))
    assert f["protocol_sha"] == EV.protocol_sha(), "evallib.PROTOCOL changed: rerun the protocol export and log the change"


def test_ledger_chain_detects_edits_and_removals(tmp_path):
    led = Ledger(tmp_path / "runs" / "ledger.jsonl")
    for i in range(3):
        led.append({"name": f"sys{i}", "split": "validation", "n": 10, "metrics": {"success_rate": i / 10}})
    assert led.verify() == []
    lines = led.path.read_text(encoding="utf-8").splitlines()
    edited = json.loads(lines[1]); edited["metrics"]["success_rate"] = 0.99
    led.path.write_text("\n".join([lines[0], json.dumps(edited), lines[2]]) + "\n", encoding="utf-8")
    assert led.verify(), "an edited line must be reported"
    led.path.write_text("\n".join([lines[0], lines[2]]) + "\n", encoding="utf-8")
    assert led.verify(), "a removed line must be reported"


def test_ledger_run_ids_are_sequential(tmp_path):
    led = Ledger(tmp_path / "l.jsonl")
    ids = [led.append({"name": "x", "split": "validation", "n": 1, "metrics": {}})["run_id"] for _ in range(3)]
    assert ids == ["R001", "R002", "R003"]


# ------------------------------------------------------------------ small helpers
def test_coverage_free_text_needs_only_a_part_of_a_long_text():
    long_text = " ".join(f"word{i}abc" for i in range(100))
    quoted = " ".join(f"word{i}abc" for i in range(25))
    assert EV.coverage(long_text, quoted) < 0.3
    assert EV.coverage(long_text, quoted, EV.FREE_TEXT_CAP) == 1.0


def test_museum_topic_is_not_met_by_listing_all_museums():
    import examplefacts as X
    card = {"card_id": "met:1", "museum": "Met", "title": "Cat", "object_number": "1.2", "text_lines": []}
    f = X.Facts.__new__(X.Facts); f.museum = "Met"
    assert EV.topic_hit(f, "museum", "It is in the Met.") == 1.0
    assert EV.topic_hit(f, "museum", "I only have the Met, the Cleveland Museum of Art and the Louvre.") == 0.0
    assert EV.topic_hit(f, "museum", "It is in the Louvre.") == 0.0


# ------------------------------------------------------------------ the real validation questions
def _real():
    try:
        out = Path(load_config(CONFIG)["paths"]["out_dir"])
    except Exception:
        return None
    need = [out / n for n in ("cards.jsonl", "claim_lexicon.json", "examples_validation.jsonl")]
    return out if all(p.exists() for p in need) else None


@pytest.fixture(scope="module")
def real():
    out = _real()
    exs = [json.loads(l) for l in (out / "examples_validation.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()][::4]   # every 4th: all types (the file is ordered by type)
    store = E.CardStore(out / "cards.jsonl")
    ck = C.Checker(C.Lexicon.load(out / "claim_lexicon.json"), domain="error", visual="error", evaluative="error")
    return exs, store, ck


def _score(real, name):
    exs, store, ck = real
    return EV.score_predictions(exs, BL.make(name, exs, store), store, ck)


@pytest.mark.skipif(_real() is None, reason="data files not built yet")
def test_oracle_scores_full_marks(real):
    recs = _score(real, "oracle")
    bad = [(r["id"], r["type"], r["subtype"]) for r in recs if not r["success"]]
    assert not bad, f"the reference answers must pass: {bad[:5]}"
    assert not any(r["fabricated"] or r["misattributed"] for r in recs)


@pytest.mark.skipif(_real() is None, reason="data files not built yet")
def test_answers_to_another_question_score_about_zero(real):
    recs = _score(real, "shuffled")
    assert np.mean([r["success"] for r in recs]) < 0.03
    assert np.mean([r["fabricated"] for r in recs]) > 0.8


@pytest.mark.skipif(_real() is None, reason="data files not built yet")
def test_refusing_everything_is_only_right_for_nomatch_and_never_fabricates(real):
    recs = _score(real, "refuse_all")
    assert not any(r["fabricated"] for r in recs)
    nm = [r for r in recs if r["type"] == "nomatch"]
    assert nm and all(r["success"] for r in nm)
    assert not any(r["success"] for r in recs if r["type"] in ("fact", "explain", "photo", "missing", "premise", "followup")), \
        "a refusal must not pass a question that has an answer"


@pytest.mark.skipif(_real() is None, reason="data files not built yet")
def test_naming_the_first_card_is_a_weak_system(real):
    recs = _score(real, "first_card")
    assert np.mean([r["success"] for r in recs]) < 0.2


@pytest.mark.skipif(_real() is None, reason="data files not built yet")
def test_an_invented_date_is_caught(real):
    exs, store, ck = real
    facts = [e for e in exs if e["type"] == "fact"][:60]
    preds = {e["id"]: e["messages"][-1]["content"] + " It was found in 1066 by Professor Zorbin." for e in facts}
    recs = EV.score_predictions(facts, preds, store, ck)
    assert np.mean([r["fabricated"] for r in recs]) > 0.9
    assert np.mean([r["success"] for r in recs]) < 0.1


@pytest.mark.skipif(_real() is None, reason="data files not built yet")
def test_the_wrong_look_alike_is_marked_misattributed(real):
    exs, store, ck = real
    ph = [e for e in exs if e["type"] == "photo" and not e["boundary"] and len(e["card_ids"]) > 1][:40]
    assert ph
    import examplefacts as X
    preds = {}
    for e in ph:
        other = [c for c in e["card_ids"] if c not in e["gold"]][0]
        f = X.Facts(store.get(other))
        preds[e["id"]] = f"The record that fits this photo best is the {f.mshort}'s {X.q(f.title)} ({f.number})."
    recs = EV.score_predictions(ph, preds, store, ck)
    assert not any(r["success"] for r in recs) and np.mean([r["id_hit"] for r in recs]) == 0.0
