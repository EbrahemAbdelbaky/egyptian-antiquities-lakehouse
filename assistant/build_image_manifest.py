"""build_image_manifest.py - which photos each card may use (Phase 1, step 1.7).

Run:   py -3.14 build_image_manifest.py            (reads the index; opens no image; about 10 seconds)
       py -3.14 build_image_manifest.py --dhash    (also opens the photos of objects that have 2 or more
                                                    photos, to catch near-identical pictures; needs Pillow;
                                                    results are cached, so the second run is fast)

Writes, into out_dir from config.toml:
  image_manifest.csv          one row per photo file (all columns are explained in imagelib.py)
  image_manifest_report.txt   counts you can check by eye
  dhash_cache.csv             only with --dhash: md5 -> perceptual hash
"""
import argparse
import csv
import sys
import time
from pathlib import Path

import pandas as pd

from cardlib import load_config
from imagelib import build_manifest, dhash, summary, classify_photos


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(Path(__file__).with_name("config.toml")))
    ap.add_argument("--dhash", action="store_true")
    a = ap.parse_args(argv)

    cfg = load_config(a.config)
    p = cfg["paths"]
    out = Path(p["out_dir"])
    out.mkdir(parents=True, exist_ok=True)

    t0 = time.time()
    index = pd.read_csv(p["photo_index"], encoding="utf-8-sig", dtype={"object_key": str, "md5": str})
    credits = pd.read_csv(p["louvre_credits"], encoding="utf-8-sig", dtype=str)
    flat = pd.read_csv(p["gold_flat"], low_memory=False, dtype={"source_key": str})

    hashes = {}
    if a.dhash:
        cache_file = out / "dhash_cache.csv"
        if cache_file.exists():
            c = pd.read_csv(cache_file, dtype=str)
            hashes = dict(zip(c["md5"], c["dhash"]))
        base = classify_photos(index)
        keep = base[base["keep"]]
        multi = keep[keep.groupby("card_id")["row"].transform("size") > 1]
        todo = multi[~multi["md5"].isin(hashes)]
        print(f"hashing {len(todo):,} photos ({len(multi):,} belong to objects with 2+ photos) ...", flush=True)
        failed = 0
        for i, r in enumerate(todo.itertuples(index=False), 1):
            try:
                hashes[r.md5] = dhash(r.file)
            except Exception:
                failed += 1
            if i % 2000 == 0:
                print(f"  {i:,} / {len(todo):,}", flush=True)
        with open(cache_file, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["md5", "dhash"])
            w.writerows(hashes.items())
        print(f"hashes: {len(hashes):,}   could not open: {failed}")

    man = build_manifest(index, credits, flat, cfg, hashes or None)
    man.to_csv(out / "image_manifest.csv", index=False, encoding="utf-8-sig")
    text = summary(man) + f"\n\nnear-duplicate check: {'run' if hashes else 'not run (use --dhash)'}\nseconds: {time.time() - t0:.0f}"
    (out / "image_manifest_report.txt").write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
