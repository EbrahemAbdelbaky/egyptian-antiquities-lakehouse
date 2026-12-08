"""score_run.py on answer files that already exist (the baselines), without writing to the ledger."""
import os
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import score_run as SR  # noqa: E402
from cardlib import load_config  # noqa: E402

CONFIG = os.environ.get("ASSISTANT_CONFIG", str(ROOT / "config.toml"))


def test_scores_both_systems_and_skips_the_test_split(tmp_path, capsys):
    out = Path(load_config(CONFIG)["paths"]["out_dir"])
    a, b = out / "runs" / "preds_first_card_validation.jsonl", out / "runs" / "preds_oracle_validation.jsonl"
    if not (a.exists() and b.exists()):
        pytest.skip("baseline answer files not present")
    shutil.copy(a, tmp_path / "preds_finetuned_validation.jsonl")
    shutil.copy(b, tmp_path / "preds_zeroshot_validation.jsonl")
    made = [out / "runs" / f"eval_{n}_validation.{e}" for n in ("gemma4-e4b-qlora", "gemma4-e4b-zeroshot") for e in ("txt", "json")]
    try:
        assert SR.main(["--config", CONFIG, "--dir", str(tmp_path), "--no-ledger"]) == 0
        text = capsys.readouterr().out
        assert "gemma4-e4b-qlora on validation" in text and "gemma4-e4b-zeroshot on validation" in text
        assert "success_rate" in text and "test split: skipped" in text and "2 file(s) scored" in text
    finally:
        for m in made:
            m.unlink(missing_ok=True)
        for m in (out / "runs").glob("*gemma4-e4b-qlora*vs*"):
            m.unlink(missing_ok=True)


def test_a_missing_folder_is_reported(tmp_path, capsys):
    assert SR.main(["--config", CONFIG, "--dir", str(tmp_path / "nope")]) == 1
    assert "does not exist" in capsys.readouterr().out
