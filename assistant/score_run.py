r"""score_run.py - Phase 5: score a downloaded Kaggle run with one command.

  py -3.14 score_run.py                 the validation answers of the fine-tuned and of the plain (zero-shot) model, with a paired comparison
  py -3.14 score_run.py --final         also the TEST answers (the test set is scored once per final model; the ledger marks the run FINAL)
  py -3.14 score_run.py --dir D:\gold_app\assistant\data\runs\run1

It looks in the run folder (default data\runs\run1) for preds_finetuned_<split>.jsonl and preds_zeroshot_<split>.jsonl, scores each file it finds with
evaluate.py (the frozen protocol), and prints the headline rates and where the full reports are. Nothing is scored twice by accident: a missing file is skipped and said.
"""
import argparse
import json
import sys
from pathlib import Path

import evaluate as EVAL
from cardlib import load_config

HERE = Path(__file__).parent
SYSTEMS = (("finetuned", "gemma4-e4b-qlora"), ("zeroshot", "gemma4-e4b-zeroshot"))
HEADLINE = ("success_rate", "hallucination_rate", "boundary_pass_rate", "misattribution_rate", "over_refusal_rate", "id_accuracy")


def headline(report_txt: Path, n: int = 12) -> str:
    return "\n".join(report_txt.read_text(encoding="utf-8").splitlines()[:n])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(HERE / "config.toml"))
    ap.add_argument("--dir", default="", help="the run folder (default: <out_dir>\\runs\\run1)")
    ap.add_argument("--final", action="store_true", help="also score the test split (once, FINAL)")
    ap.add_argument("--no-ledger", action="store_true")
    a = ap.parse_args(argv)
    out = Path(load_config(a.config)["paths"]["out_dir"])
    run = Path(a.dir) if a.dir else out / "runs" / "run1"
    if not run.exists():
        print(f"The run folder {run} does not exist. Download the Kaggle output into it first.")
        return 1
    info = run / "run_info.json"
    if info.exists():
        print("run_info.json:", json.dumps(json.loads(info.read_text(encoding="utf-8")), ensure_ascii=False)[:1200], "\n")
    else:
        print("(no run_info.json in the folder: the training numbers are missing from the record)\n")
    scored = 0
    for split in ("validation", "test"):
        if split == "test" and not a.final:
            print("test split: skipped (add --final to score it; it is scored once per final model)\n")
            continue
        files = {k: run / f"preds_{k}_{split}.jsonl" for k, _ in SYSTEMS}
        for key, name in SYSTEMS:
            f = files[key]
            if not f.exists():
                print(f"[{split}] {f.name}: not found, skipped\n")
                continue
            args = ["--config", a.config, "--split", split, "--name", name, "--predictions", str(f)]
            if key == "finetuned" and files["zeroshot"].exists():
                args += ["--compare", str(files["zeroshot"])]
            if split == "test":
                args.append("--final")
            if a.no_ledger:
                args.append("--no-ledger")
            print(f"=== {name} on {split} ===")
            try:
                EVAL.main(args)
            except SystemExit as e:
                print("stopped:", e)
                continue
            scored += 1
            rep = out / "runs" / f"eval_{name}_{split}.txt"
            if rep.exists():
                print(headline(rep), "\n")
    print(f"{scored} file(s) scored. The full reports are in {out / 'runs'}.")
    return 0 if scored else 1


if __name__ == "__main__":
    sys.exit(main())
