"""build_claim_lexicon.py - Phase 1, step 1.9: collect the words that really occur in the cards.

Reads data/cards.jsonl, writes data/claim_lexicon.json (material words, place names, rulers with
their counts) so the claim checker recognises every material, place and ruler the data uses, not
only the ones in claimwords.py. The file is plain JSON: open it and read it.

  py -3.14 build_claim_lexicon.py
"""
import argparse
import json
import sys
from pathlib import Path

import claimlib as C
from cardlib import load_config


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(Path(__file__).with_name("config.toml")))
    ap.add_argument("--min-material", type=int, default=5)
    a = ap.parse_args()
    cfg = load_config(a.config)
    out_dir = Path(cfg["paths"]["out_dir"])
    cards_path = out_dir / "cards.jsonl"
    if not cards_path.exists():
        sys.exit(f"{cards_path} not found - run build_cards.py first")

    def cards():
        with open(cards_path, encoding="utf-8") as f:
            for line in f:
                yield json.loads(line)

    lex = C.lexicon_from_cards(cards(), a.min_material)
    (out_dir / "claim_lexicon.json").write_text(json.dumps(lex, ensure_ascii=False, indent=1), encoding="utf-8")
    print({k: len(v) for k, v in lex.items()}, "->", out_dir / "claim_lexicon.json")


if __name__ == "__main__":
    main()
