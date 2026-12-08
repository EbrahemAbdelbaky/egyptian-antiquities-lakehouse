import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import ask_cli as AC  # noqa: E402

CONFIG = os.environ.get("ASSISTANT_CONFIG", str(ROOT / "config.toml"))


def test_mock_answer_with_a_followup(capsys):
    assert AC.main(["--config", CONFIG, "--mock", "Tell me about a scarab amulet", "--then", "How old is it?"]) == 0
    text = capsys.readouterr().out
    assert "RECORDS USED" in text and "--- follow-up ---" in text and "MODEL  mock" in text


def test_no_server_is_explained(capsys):
    assert AC.main(["--config", CONFIG, "--url", "http://127.0.0.1:9", "anything"]) == 1
    assert "No model server" in capsys.readouterr().out
