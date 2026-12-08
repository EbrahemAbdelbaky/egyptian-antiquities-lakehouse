r"""retrieval_eval.py - Phase 2: does the text retrieval put the question's own record in front of the model?

  py -3.14 retrieval_eval.py                      validation questions, writes data\runs\retrieval_validation.txt / .json
  py -3.14 retrieval_eval.py --split test --final  the test questions (once, for the final report)

For every question without a photo that has a gold record: search the cards with the visitor's question and look at the first 1, 3 and 5
hits. The result is reported per question type (fact, explain, missing, premise, followup) and for the type "nomatch" the score
of the best hit is shown instead (there is no gold record; the model must say the records do not cover it).
It also shows why decide() has no score cut-off: the score ranges of good and out-of-scope questions overlap.
"""
import argparse
import json
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

import retrieval as R
from cardlib import load_config
from evallib import file_sha

HERE = Path(__file__).parent


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(HERE / "config.toml"))
    ap.add_argument("--split", default="validation", choices=["validation", "test"])
    ap.add_argument("--final", action="store_true")
    a = ap.parse_args(argv)
    if a.split == "test" and not a.final:
        raise SystemExit("the test questions are used once for the final report: add --final")
    out = Path(load_config(a.config)["paths"]["out_dir"])
    runs = out / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    ix = R.TextIndex.build(out / "cards.jsonl")
    built = time.time() - t0
    exs = [json.loads(l) for l in (out / f"examples_{a.split}.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]

    rec = defaultdict(lambda: {"n": 0, "r1": 0, "r3": 0, "r5": 0, "number_found": 0, "number_n": 0})
    tops_nomatch, tops_good_no_number, misses = [], [], []
    t1 = time.time()
    nq = 0
    for e in exs:
        if e["images"]:
            continue
        q = R.first_question_of(e) if e["type"] == "followup" else R.question_of(e)
        hits = ix.search(q, 5)
        nq += 1
        top = hits[0].score if hits else 0.0
        if e["type"] == "nomatch" or not e["gold"]:
            tops_nomatch.append(top)
            continue
        ids = [h.card_id for h in hits]
        r = rec[e["type"]]
        r["n"] += 1
        for kk, key in ((1, "r1"), (3, "r3"), (5, "r5")):
            r[key] += any(g in ids[:kk] for g in e["gold"])
        has_number = any(h.number_hit for h in hits)
        r["number_n"] += has_number
        if has_number:
            r["number_found"] += any(h.number_hit and h.card_id in e["gold"] for h in hits)
        else:
            tops_good_no_number.append(top)
        if not any(g in ids for g in e["gold"]) and len(misses) < 12:
            misses.append({"id": e["id"], "type": e["type"], "question": q[:160], "gold": e["gold"][0], "got": ids[:3]})
    per_q_ms = (time.time() - t1) / max(nq, 1) * 1000

    tot = {k: sum(v[k] for v in rec.values()) for k in ("n", "r1", "r3", "r5", "number_found", "number_n")}
    rows = {t: {**v, **{k: round(v[k] / v["n"], 3) for k in ("r1", "r3", "r5")}} for t, v in sorted(rec.items())}
    res = {
        "split": a.split, "cards": str(out / "cards.jsonl"), "cards_sha": file_sha(out / "cards.jsonl"),
        "examples_sha": file_sha(out / f"examples_{a.split}.jsonl"), "n_cards": len(ix.ids),
        "build_seconds": round(built, 1), "ms_per_question": round(per_q_ms, 2),
        "by_type": rows,
        "overall": {"n": tot["n"], **{k: round(tot[k] / tot["n"], 3) for k in ("r1", "r3", "r5")}},
        "number_in_question": {"questions": tot["number_n"], "found_right_card": tot["number_found"]},
        "nomatch_top_score": _pct(tops_nomatch), "good_without_number_top_score": _pct(tops_good_no_number),
        "misses": misses,
    }
    (runs / f"retrieval_{a.split}.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    (runs / f"retrieval_{a.split}.txt").write_text(report(res), encoding="utf-8")
    print(report(res))


def _pct(v):
    if not v:
        return {}
    p = np.percentile(v, [0, 10, 50, 90, 100])
    return {"n": len(v), "min": round(float(p[0]), 1), "p10": round(float(p[1]), 1), "median": round(float(p[2]), 1),
            "p90": round(float(p[3]), 1), "max": round(float(p[4]), 1)}


def report(res) -> str:
    L = [f"Text retrieval (BM25 + object numbers) - {res['split']} questions without a photo",
         f"{res['n_cards']:,} cards indexed in {res['build_seconds']} s; {res['ms_per_question']} ms per question",
         "", "Is the question's own record among the first 1 / 3 / 5 hits?", ""]
    L.append(f"{'type':10}{'n':>6}{'@1':>8}{'@3':>8}{'@5':>8}")
    for t, v in res["by_type"].items():
        L.append(f"{t:10}{v['n']:>6}{v['r1']:>8.3f}{v['r3']:>8.3f}{v['r5']:>8.3f}")
    o = res["overall"]
    L.append(f"{'all':10}{o['n']:>6}{o['r1']:>8.3f}{o['r3']:>8.3f}{o['r5']:>8.3f}")
    nn = res["number_in_question"]
    L += ["", f"Questions that write an object number: {nn['questions']}; the number led to the right card in {nn['found_right_card']}.",
          "", "Why decide() has no score cut-off (best-hit score):"]
    g, n = res["good_without_number_top_score"], res["nomatch_top_score"]
    L.append(f"  good questions without a number: {g}")
    L.append(f"  out-of-scope questions (nomatch):  {n}")
    L.append("  the two ranges overlap, so a cut-off would refuse good questions; the model says 'the records do not cover this'.")
    if res["misses"]:
        L += ["", "First misses (the right card is not in the first 5):"]
        for m in res["misses"]:
            L.append(f"  [{m['type']}] {m['question']}  | gold {m['gold']}  | got {m['got']}")
    L.append(f"\ncards sha {res['cards_sha'][:16]}  examples sha {res['examples_sha'][:16]}")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
