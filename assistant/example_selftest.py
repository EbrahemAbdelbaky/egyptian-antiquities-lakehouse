"""example_selftest.py - Phase 1, step 1.10: do the answer templates stay faithful to the cards?

For N real cards it asks every answer builder (each fact topic, "explain", every missing-field answer and every
wrong-premise answer) for an answer, and runs the claim checker on it. Every answer is built from the card's own
values, so every one must pass. A failure is a bug in a template (or a card shape the templates did not expect).

  py -3.14 example_selftest.py                  6,000 random cards
  py -3.14 example_selftest.py --sample 20000
  py -3.14 example_selftest.py --all

Writes data\\example_selftest_report.txt.
"""
import argparse
import json
import random
import time
from collections import Counter, defaultdict
from pathlib import Path

import claimlib as C
import examplefacts as X
import examplewords as W
from cardlib import load_config

HERE = Path(__file__).parent


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(HERE / "config.toml"))
    ap.add_argument("--sample", type=int, default=6000)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args(argv)
    data = Path(load_config(a.config)["paths"]["out_dir"])
    t0 = time.time()
    r = random.Random(a.seed)
    cards = []
    with open(data / "cards.jsonl", encoding="utf-8") as f:
        for i, line in enumerate(f):
            if a.all or r.random() < a.sample / 69250 * 1.0:
                cards.append(json.loads(line))
    if not a.all:
        r.shuffle(cards)
        cards = cards[:a.sample]
    ck = C.Checker(C.Lexicon.load(data / "claim_lexicon.json"), domain="error", visual="error", evaluative="error")
    tot, bad = Counter(), defaultdict(list)
    crash = []

    def test(kind, museum, card, text):
        text = X.tidy(text)
        tot[(kind, museum)] += 1
        v = ck.check(text, [card])
        if not v.ok or v.warnings:
            bad[(kind, museum)].append((card["card_id"], text, v.reasons()))

    for c in cards:
        try:
            f = X.Facts(c)
            for t in X.available_topics(f):
                for found in ([False, True] if t == "place" else [False]):
                    ans = X.fact_answer(f, t, r, ask_found=found)
                    if ans:
                        test("fact:" + t, f.museum, c, ans)
            ans, _ = X.explain_answer(f, r)
            if ans:
                test("explain", f.museum, c, ans)
            for canon, st in X.missing_topics(f):
                test("missing:" + st, f.museum, c, X.missing_answer(f, canon, st, r))
            for k in W.GENERIC_MISSING:
                test("missing:generic", f.museum, c, X.generic_missing_answer(f, k, r))
            for kind in X.premise_options(f):
                res = X.premise(f, kind, r)
                if res:
                    test("premise:" + kind, f.museum, c, res[1])
        except Exception as e:  # a card shape the builders did not expect
            crash.append((c["card_id"], repr(e)))
    L = [f"example templates self-test: {len(cards):,} cards, seed {a.seed}, {time.time() - t0:.0f} seconds", ""]
    n_all, n_bad = sum(tot.values()), sum(len(v) for v in bad.values())
    L.append(f"answers built: {n_all:,};  rejected by the claim checker (error or hedge warning): {n_bad:,} ({100 * n_bad / max(n_all, 1):.3f}%);  crashes: {len(crash)}")
    L.append("")
    L.append("  kind                      museum      answers   rejected")
    for k in sorted(tot):
        L.append(f"  {k[0]:<25} {k[1]:<9} {tot[k]:>8} {len(bad.get(k, [])):>10}")
    L.append("")
    for k, rows in sorted(bad.items()):
        L.append(f"--- {k[0]} / {k[1]}: {len(rows)} rejected; first three")
        for cid, text, why in rows[:3]:
            L.append(f"  {cid}: {text[:300]}")
            L.append(f"      {why}")
    for cid, e in crash[:10]:
        L.append(f"CRASH {cid}: {e}")
    out = "\n".join(L)
    (data / "example_selftest_report.txt").write_text(out, encoding="utf-8")
    print(out[:6000])


if __name__ == "__main__":
    main()
