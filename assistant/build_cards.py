"""build_cards.py - builds the record card of every object (Phase 1, step 1.6).

Run:   py -3.14 build_cards.py                 (all 69,250 objects)
       py -3.14 build_cards.py --only met:548942,cleveland:135656,louvre:cl010006582
       py -3.14 build_cards.py --limit 200      (quick trial)

Writes, into out_dir from config.toml:
  cards.jsonl           one card per line (what the later steps read)
  cleaning_log.csv      every change made to a museum value (nothing is cleaned silently)
  card_build_report.txt counts you can check by eye
  card_errors.csv       objects whose card could not be built (should be empty)
  sample_cards.txt      the review text of the three sample objects
"""
import argparse
import csv
import json
import sys
import time
import traceback
from collections import Counter
from pathlib import Path

from cardlib import Sources, build_card, load_config

SAMPLES = ["met:548942", "cleveland:135656", "louvre:cl010006582"]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(Path(__file__).with_name("config.toml")))
    ap.add_argument("--only", default="", help="comma list like met:548942,louvre:cl010006582")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args(argv)

    cfg = load_config(a.config)
    out = Path(cfg["paths"]["out_dir"])
    out.mkdir(parents=True, exist_ok=True)

    t0 = time.time()
    print("loading sources ...", flush=True)
    src = Sources(cfg)
    flat = src.flat
    wanted = {w.strip() for w in a.only.split(",") if w.strip()}
    cards, log_rows, errors = [], [], []
    stats = Counter()
    print(f"building cards for {len(flat):,} objects ...", flush=True)

    for i, row in enumerate(flat.itertuples(index=False)):
        cid = {"Met": "met", "Cleveland": "cleveland", "Louvre": "louvre"}[row.museum_name] + f":{row.source_key}"
        if wanted and cid not in wanted:
            continue
        if a.limit and len(cards) >= a.limit:
            break
        try:
            card = build_card(row, src)
        except Exception:
            errors.append({"card_id": cid, "error": traceback.format_exc().strip().splitlines()[-1]})
            continue
        cards.append(card)
        for c in card.cleaning:
            log_rows.append({"card_id": card.card_id, **c})
        stats[card.museum] += 1
        for f in card.derived:
            if f.label == "Ruler" and "named in the museum" in f.value:
                stats[f"{card.museum}: ruler shown"] += 1
            if f.label == "Site" and "exact match" in f.value:
                stats[f"{card.museum}: site with coordinates"] += 1
            if f.label == "Site" and "approximate match" in f.value:
                stats[f"{card.museum}: site approximate"] += 1
        if any(f.kind == "translation" for f in card.museum_fields):
            stats[f"{card.museum}: has an English line"] += 1
        if card.not_recorded:
            stats[f"{card.museum}: has a not-recorded field"] += 1

    with open(out / "cards.jsonl", "w", encoding="utf-8") as f:
        for c in cards:
            f.write(json.dumps(c.to_json(), ensure_ascii=False) + "\n")
    with open(out / "cleaning_log.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["card_id", "field", "before", "after", "rule"])
        w.writeheader()
        w.writerows(log_rows)
    with open(out / "card_errors.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["card_id", "error"])
        w.writeheader()
        w.writerows(errors)

    by_id = {c.card_id: c for c in cards}
    with open(out / "sample_cards.txt", "w", encoding="utf-8") as f:
        for s in SAMPLES:
            if s in by_id:
                f.write(by_id[s].review_text() + "\n\n" + "-" * 70 + "\n\n")

    rule_counts = Counter(r["rule"] for r in log_rows)
    lines = [f"cards built: {len(cards):,}   errors: {len(errors)}   seconds: {time.time() - t0:.0f}", ""]
    lines += [f"{k}: {v:,}" for k, v in sorted(stats.items())]
    lines += ["", "cleaning rules applied:"] + [f"  {v:,} x {k}" for k, v in rule_counts.most_common()]
    lines += ["", "share of objects with a value, per museum (what 'not in this dataset' is computed from):"]
    for m, d in src.fill.items():
        lines.append(f"  {m}: " + ", ".join(f"{k} {v:.1%}" for k, v in d.items()))
    (out / "card_build_report.txt").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
