"""build_splits.py - splits the objects into train / validation / test BY LOT (Phase 1, step 1.8).

Run:   py -3.14 build_splits.py             (about 3 seconds; read splitlib.py first)
       py -3.14 build_splits.py --freeze    (also freezes the test set: later runs that would change it are refused)

Writes, into out_dir from config.toml:
  splits.csv          one row per object: card_id, museum, object_number, lot, split
  lot_splits.csv      one row per lot. THIS FILE IS THE TRUTH: a lot already in it never moves.
  splits_report.txt   counts you can check by eye (uses image_manifest.csv if it is there)
  splits_freeze.json  only after --freeze: the fingerprint of the test set
"""
import argparse
import sys
from pathlib import Path

import pandas as pd

from cardlib import load_config
from splitlib import assign_splits, check_freeze, lot_table, report


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(Path(__file__).with_name("config.toml")))
    ap.add_argument("--freeze", action="store_true")
    a = ap.parse_args(argv)

    cfg = load_config(a.config)
    out = Path(cfg["paths"]["out_dir"])
    out.mkdir(parents=True, exist_ok=True)
    sp_cfg = cfg["split"]
    fractions = {k: float(sp_cfg[k]) for k in ("train", "validation", "test")}
    assert abs(sum(fractions.values()) - 1) < 1e-9, "train + validation + test must add up to 1"
    seed = int(sp_cfg["seed"])

    flat = pd.read_csv(cfg["paths"]["gold_flat"], low_memory=False, dtype={"source_key": str})
    lots_file = out / "lot_splits.csv"
    existing = None
    if lots_file.exists():
        old = pd.read_csv(lots_file)
        existing = dict(zip(old["lot"], old["split"]))
        print(f"keeping the {len(existing):,} lots already decided in lot_splits.csv")

    splits = assign_splits(flat, seed, fractions, existing)
    freeze_msg = check_freeze(splits, out / "splits_freeze.json", seed, fractions, a.freeze)

    splits.to_csv(out / "splits.csv", index=False, encoding="utf-8")
    lot_table(splits).to_csv(lots_file, index=False, encoding="utf-8")
    manifest = None
    mfile = out / "image_manifest.csv"
    if mfile.exists():
        manifest = pd.read_csv(mfile, usecols=["card_id", "show"], encoding="utf-8-sig")
        manifest["show"] = manifest["show"].astype(str).str.lower().isin(["true", "1"])
    text = report(splits, manifest) + f"\n\nseed {seed}   fractions {fractions}\n{freeze_msg}"
    (out / "splits_report.txt").write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
