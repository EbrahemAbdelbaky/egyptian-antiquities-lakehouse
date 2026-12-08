r"""evaluate.py - Phase 5: score an assistant's answers and write the run ledger.

  py -3.14 evaluate.py --predictions data\runs\run1\preds_finetuned_validation.jsonl --split validation --name gemma4-qlora
  py -3.14 evaluate.py --baseline oracle --split validation              (a trivial system: oracle shuffled refuse_all first_card)
  py -3.14 evaluate.py --predictions ... --split test --name ... --final   (the test set needs --final: a conscious act, logged)
  py -3.14 evaluate.py --predictions A.jsonl --compare B.jsonl --split validation --name A     paired comparison of A against B

Predictions file: one JSON object per line, {"id": "<example id>", "answer": "<text>"} - the answer to the LAST user turn.
It may hold only a subset of the questions (the report says so). Writes data\runs\eval_<name>_<split>.json / .txt and a ledger line.
"""
import argparse
import json
import sys
from pathlib import Path

import baselines as BL
import claimlib as C
import evallib as EV
import examplelib as E
from cardlib import load_config
from ledger import Ledger

HERE = Path(__file__).parent


def load_preds(path) -> dict[str, str]:
    preds = {}
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        d = json.loads(line)
        if d["id"] in preds:
            raise SystemExit(f"{path}: id {d['id']} appears twice (line {n})")
        preds[d["id"]] = d.get("answer", "")
    return preds


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(HERE / "config.toml"))
    ap.add_argument("--split", required=True, choices=["validation", "test"])
    ap.add_argument("--name", default="")
    ap.add_argument("--predictions", default="")
    ap.add_argument("--baseline", default="", choices=[""] + BL.NAMES)
    ap.add_argument("--compare", default="")
    ap.add_argument("--final", action="store_true", help="required for the test split; the run is marked FINAL in the ledger")
    ap.add_argument("--no-ledger", action="store_true")
    a = ap.parse_args(argv)
    if not a.predictions and not a.baseline:
        raise SystemExit("give --predictions FILE or --baseline NAME")
    if a.split == "test" and not a.final and not a.baseline:
        raise SystemExit("the test set is scored once per final model: add --final (it is written to the ledger)")
    out = Path(load_config(a.config)["paths"]["out_dir"])
    runs = out / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    examples = E.load_jsonl_file(out / f"examples_{a.split}.jsonl") if hasattr(E, "load_jsonl_file") else \
        [json.loads(l) for l in (out / f"examples_{a.split}.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    store = E.CardStore(out / "cards.jsonl")
    ck = C.Checker(C.Lexicon.load(out / "claim_lexicon.json"), domain="error", visual="error", evaluative="error")
    name = a.name or a.baseline
    if a.baseline:
        preds = BL.make(a.baseline, examples, store)
        pfile = runs / f"preds_{a.baseline}_{a.split}.jsonl"
        pfile.write_text("\n".join(json.dumps({"id": k, "answer": v}, ensure_ascii=False) for k, v in preds.items()) + "\n", encoding="utf-8")
    else:
        pfile = Path(a.predictions)
        preds = load_preds(pfile)
    ids = {e["id"] for e in examples}
    unknown = [i for i in preds if i not in ids]
    if unknown:
        raise SystemExit(f"{len(unknown)} predictions are not questions of the {a.split} set, e.g. {unknown[:3]}")
    recs = EV.score_predictions(examples, preds, store, ck)
    summ = EV.summarize(recs)
    note = "" if len(recs) == len(examples) else f"   [SUBSET: {len(recs)} of {len(examples)} questions]"
    text = EV.format_report(name, a.split, summ, note)
    if a.compare:
        other = EV.score_predictions(examples, load_preds(a.compare), store, ck)
        text += "\n\n  paired comparison with " + Path(a.compare).name + " (this system minus the other, same questions):"
        for field in ("success", "fabricated"):
            c = EV.compare(recs, other, field)
            text += f"\n    {field:<11} {100 * c['diff']:+6.1f} points  [{100 * c['low']:+.1f}, {100 * c['high']:+.1f}]  n={c['n']}" + \
                    ("  (the interval excludes 0)" if c["significant"] else "  (not clearly different)")
    stem = f"eval_{name}_{a.split}"
    (runs / f"{stem}.txt").write_text(text, encoding="utf-8")
    (runs / f"{stem}.json").write_text(json.dumps({"summary": summ, "records": recs}, ensure_ascii=False), encoding="utf-8")
    print(text)
    if not a.no_ledger:
        manifest = out / "examples_manifest.json"
        entry = {"name": name, "split": a.split, "n": len(recs), "final": bool(a.final), "kind": "baseline" if a.baseline else "system",
                 "data_version": json.loads(manifest.read_text(encoding="utf-8"))["data_version"] if manifest.exists() else "unknown",
                 "protocol_sha": EV.protocol_sha(), "code_sha": EV.code_sha(HERE), "predictions_sha": EV.file_sha(pfile),
                 "metrics": {k: round(v["value"], 4) for k, v in summ["metrics"].items()}}
        e = Ledger(runs / "run_ledger.jsonl").append(entry)
        print(f"\nledger: {e['run_id']} written ({runs / 'run_ledger.jsonl'})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
