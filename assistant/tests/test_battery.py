"""every kind of visitor question (question_battery.py) takes its route and gets a usable answer, without the model (D82)"""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import question_battery as B  # noqa: E402
from cardlib import load_config  # noqa: E402

CFG = load_config(os.environ.get("ASSISTANT_CONFIG") or (Path(__file__).resolve().parents[1] / "config.toml"))
if not (Path(CFG["paths"]["out_dir"]) / "cards.jsonl").exists():
    pytest.skip("no cards built", allow_module_level=True)


def test_every_kind_of_question_is_answered(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["question_battery.py"])
    assert B.main() == 0, (Path(CFG["paths"]["out_dir"]) / "runs" / "question_battery.txt").read_text(encoding="utf-8")
