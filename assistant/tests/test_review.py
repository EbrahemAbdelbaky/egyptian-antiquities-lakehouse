"""The step 1.12 review pack: a fixed, stratified sample, a page that carries every example, and a summary that applies the gate."""
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import review_import as RI  # noqa: E402
import review_pack as RP  # noqa: E402
from cardlib import load_config  # noqa: E402

CONFIG = os.environ.get("ASSISTANT_CONFIG", str(ROOT / "config.toml"))


def _rows():
    out = Path(load_config(CONFIG)["paths"]["out_dir"])
    f = out / "examples_train.jsonl"
    if not f.exists():
        pytest.skip("examples_train.jsonl not present")
    return [json.loads(l) for l in f.read_text(encoding="utf-8").splitlines() if l.strip()]


def test_sample_is_fixed_stratified_and_complete():
    rows = _rows()
    a, b = RP.pick(rows, 200, 7), RP.pick(rows, 200, 7)
    assert [r["id"] for r in a] == [r["id"] for r in b] and len({r["id"] for r in a}) == 200
    counts = {}
    for r in a:
        counts[r["type"]] = counts.get(r["type"], 0) + 1
    assert counts == RP.QUOTA
    assert counts["premise"] + counts["missing"] + counts["nomatch"] == 70


def test_items_split_records_question_answer_and_keep_photos():
    rows = _rows()
    for t in ("fact", "photo", "followup", "nomatch"):
        it = RP.item_of(next(r for r in rows if r["type"] == t))
        assert it["question"] and it["answer"] and it["hint"]
        assert "<image>" not in it["question"] and "QUESTION" not in it["records"]
        if t == "photo":
            assert it["photos"] and it["photos"][0].startswith("file:///")
        if t == "followup":
            assert len(it["history"]) == 2


def test_gate_counts_wrong_and_unrated():
    sample = {"tag": "t", "ids": [f"x{i}" for i in range(200)]}
    def res(ratings):
        return {"tag": "t", "items": [{"id": f"x{i}", "type": "fact", "rating": r, "note": ""} for i, r in enumerate(ratings)]}
    ok = RI.summarize(res([1] * 185 + [2] * 5 + [3] * 6 + [4] * 4), sample)
    assert ok["passed"] and ok["bad"] == 10
    assert not RI.summarize(res([1] * 189 + [3] * 11), sample)["passed"]
    assert not RI.summarize(res([1] * 199 + [0]), sample)["passed"]
    with pytest.raises(SystemExit):
        RI.summarize({"tag": "other", "items": []}, sample)
    assert 0.0 <= RI.wilson(10, 200)[0] < 0.05 < RI.wilson(10, 200)[1] < 0.1


def test_reviewer_is_named_and_spot_check_is_compared():
    sample = {"tag": "t", "ids": [f"x{i}" for i in range(4)]}
    mine = {"tag": "t", "reviewer": "Claude (an AI model, not a human)", "items": [{"id": f"x{i}", "type": "fact", "rating": r, "note": "", "tag": "thin"} for i, r in enumerate([1, 2, 1, 2])]}
    s = RI.summarize(mine, sample)
    assert s["reviewer"].startswith("Claude") and "Reviewer: Claude" in RI.render(s) and s["fine_by_tag"] == {"thin": 2}
    human = {"tag": "t", "items": [{"id": "x0", "type": "fact", "rating": 1, "note": ""}, {"id": "x1", "type": "fact", "rating": 3, "note": "wrong"},
                                   {"id": "x2", "type": "fact", "rating": 0, "note": ""}, {"id": "x3", "type": "fact", "rating": 2, "note": ""}]}
    c = RI.compare(mine, human)
    assert (c["n"], c["exact"], c["same_side"], c["human_bad"]) == (3, 2, 2, 1)
    assert "DIFFERENT SIDE" in RI.render_compare(c)
