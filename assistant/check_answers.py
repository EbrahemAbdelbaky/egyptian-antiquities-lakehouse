"""check_answers.py - Phase 1 step 1.9 (used again in 1.10, 4 and 5): run the claim checker over a file of answers.

Input  : a JSONL file, one answer per line:
           {"id": "q17", "card_id": "met:548942", "answer": "It is made of ..."}
         "card_ids": ["met:1", "met:2"] for an answer that uses several cards; no card at all
         ("card_id": null) for an answer to a question with no matching record; an optional
         "extra_evidence": ["text the answer may also use, e.g. a photo credit line"].
Output : <input>.verdicts.jsonl (one line per answer: ok, errors, warnings, counts) and a short report
         (accepted share, rejections by kind) printed and written to <input>.verdicts.txt

  py -3.14 check_answers.py data\answers.jsonl
  py -3.14 check_answers.py data\answers.jsonl --visual error    (a draft written from the card alone, no photo)
  py -3.14 check_answers.py data\answers.jsonl --domain warn     (report use/role words without rejecting)
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import claimlib as C
from cardlib import load_config


def run(answers_path: Path, cards_path: Path, lexicon_path: Path | None, domain="error", visual="warn",
        evaluative="error") -> tuple[list[dict], str]:
    rows = [json.loads(l) for l in open(answers_path, encoding="utf-8") if l.strip()]
    need = set()
    for r in rows:
        need |= set(r.get("card_ids") or ([r["card_id"]] if r.get("card_id") else []))
    cards = {}
    with open(cards_path, encoding="utf-8") as f:
        for line in f:
            # cheap filter before parsing: the id is near the start of the line
            head = line[:80]
            if any(f'"{cid}"' in head for cid in need):
                c = json.loads(line)
                if c["card_id"] in need:
                    cards[c["card_id"]] = c
    missing = need - set(cards)
    ck = C.Checker(C.Lexicon.load(lexicon_path), domain=domain, visual=visual, evaluative=evaluative)
    out, rej, warn = [], Counter(), Counter()
    ok_n = 0
    for r in rows:
        ids = r.get("card_ids") or ([r["card_id"]] if r.get("card_id") else [])
        if any(i in missing for i in ids):
            out.append({"id": r.get("id"), "ok": False, "error": f"card not found: {[i for i in ids if i in missing]}"})
            rej["card not found"] += 1
            continue
        v = ck.check(r["answer"], [cards[i] for i in ids], r.get("extra_evidence", ()))
        d = v.to_dict()
        d["id"] = r.get("id")
        d["card_ids"] = ids
        out.append(d)
        ok_n += v.ok
        for f in v.errors:
            rej[f.kind] += 1
        for f in v.warnings:
            warn[f.kind] += 1
    n = len(rows)
    lines = [f"{n:,} answers checked: {ok_n:,} accepted ({100 * ok_n / max(n, 1):.1f}%), {n - ok_n:,} rejected",
             "rejections by kind: " + (", ".join(f"{k} {v}" for k, v in rej.most_common()) or "none"),
             "warnings by kind:   " + (", ".join(f"{k} {v}" for k, v in warn.most_common()) or "none"),
             f"settings: domain={domain} visual={visual} evaluative={evaluative}"]
    return out, "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("answers")
    ap.add_argument("--config", default=str(Path(__file__).with_name("config.toml")))
    ap.add_argument("--domain", default="error", choices=["error", "warn", "off"])
    ap.add_argument("--visual", default="warn", choices=["error", "warn", "off"])
    ap.add_argument("--evaluative", default="error", choices=["error", "warn", "off"])
    a = ap.parse_args(argv)
    cfg = load_config(a.config)
    out_dir = Path(cfg["paths"]["out_dir"])
    cards = out_dir / "cards.jsonl"
    if not cards.exists():
        sys.exit(f"{cards} not found - run build_cards.py first")
    res, report = run(Path(a.answers), cards, out_dir / "claim_lexicon.json", a.domain, a.visual, a.evaluative)
    base = Path(a.answers)
    base.with_suffix(".verdicts.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in res), encoding="utf-8")
    base.with_suffix(".verdicts.txt").write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
