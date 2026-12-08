"""make_train_package.py - Phase 3: packs the examples + their photos into ONE zip you upload to Google Drive for Colab.

  py -3.14 make_train_package.py                     everything (about 1-2 minutes, 150-300 MB)
  py -3.14 make_train_package.py --max-side 384      smaller photos (faster training, a little less detail)

What it does
  1. reads data\\examples_train / validation / test .jsonl (step 1.10);
  2. puts every example list in a fixed random order, so "the first N" is always a fair sample (the notebook trains on the first TRAIN_N);
  3. copies each photo the examples use ONCE, resized so the longest side is --max-side, as images\\<md5>.jpg;
  4. writes train.jsonl / validation.jsonl / test.jsonl (same examples, each photo now has "pack" = its file in the zip; your local path is dropped);
  5. adds colab_data.py, system_prompt.txt and pack_manifest.json (data version, counts, sizes) and zips it all to data\\colab_pack.zip.

Louvre photos are inside the zip: keep it in your PRIVATE Drive, never publish it (decision D6 / licences.md).
"""
import argparse
import hashlib
import json
import shutil
import sys
import zipfile
from pathlib import Path

import colab_data as CD
from cardlib import load_config

HERE = Path(__file__).parent
SPLIT_FILES = {"train": "examples_train.jsonl", "validation": "examples_validation.jsonl", "test": "examples_test.jsonl"}


def image_key(im: dict) -> str:
    return im.get("md5") or hashlib.md5(str(im.get("path", "")).encode("utf-8")).hexdigest()


def build_pack(out_dir: Path, pack_dir: Path, seed: int = 7, max_side: int = 448, limits: dict | None = None,
               path_map=None) -> dict:
    """returns a report dict. path_map(path) -> the real path to open (used only by the tests)."""
    from PIL import Image
    limits = limits or {}
    pack_dir.mkdir(parents=True, exist_ok=True)
    (pack_dir / "images").mkdir(exist_ok=True)
    report = {"examples": {}, "images": 0, "missing": [], "bytes_images": 0}
    seen: dict[str, str] = {}
    for split, fname in SPLIT_FILES.items():
        exs = CD.shuffled(CD.load_jsonl(out_dir / fname), seed)
        n = int(limits.get(split) or 0)
        if n:
            exs = exs[:n]
        kept = []
        for ex in exs:
            ok = True
            for im in ex.get("images") or []:
                k = image_key(im)
                rel = f"images/{k}.jpg"
                if k not in seen:
                    src = Path(path_map(im["path"]) if path_map else im["path"])
                    try:
                        img = Image.open(src).convert("RGB")
                        img = CD.resize_max_side(img, max_side)
                        img.save(pack_dir / rel, "JPEG", quality=88)
                        seen[k] = rel
                        report["bytes_images"] += (pack_dir / rel).stat().st_size
                    except Exception as e:  # a photo that cannot be read: the example is dropped, and said so
                        report["missing"].append((ex["id"], str(im.get("path")), repr(e)[:80]))
                        ok = False
                        break
                im["pack"] = rel
            if not ok:
                continue
            for im in ex.get("images") or []:
                im.pop("path", None)
            kept.append(ex)
        with open(pack_dir / f"{split}.jsonl", "w", encoding="utf-8", newline="\n") as f:
            for ex in kept:
                f.write(json.dumps(ex, ensure_ascii=False) + "\n")
        report["examples"][split] = len(kept)
    report["images"] = len(seen)
    return report


def zip_pack(pack_dir: Path, zip_path: Path) -> int:
    with zipfile.ZipFile(zip_path, "w") as z:
        for p in sorted(pack_dir.rglob("*")):
            if p.is_file():
                comp = zipfile.ZIP_STORED if p.suffix.lower() == ".jpg" else zipfile.ZIP_DEFLATED
                z.write(p, p.relative_to(pack_dir).as_posix(), compress_type=comp)
    return zip_path.stat().st_size


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(HERE / "config.toml"))
    ap.add_argument("--max-side", type=int, default=448)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--train-n", type=int, default=0, help="0 = all")
    ap.add_argument("--val-n", type=int, default=0)
    ap.add_argument("--test-n", type=int, default=0)
    a = ap.parse_args(argv)
    out_dir = Path(load_config(a.config)["paths"]["out_dir"])
    pack_dir = out_dir / "colab_pack"
    if pack_dir.exists():
        shutil.rmtree(pack_dir)
    rep = build_pack(out_dir, pack_dir, a.seed, a.max_side, {"train": a.train_n, "validation": a.val_n, "test": a.test_n})
    shutil.copy(HERE / "colab_data.py", pack_dir / "colab_data.py")
    shutil.copy(HERE / "system_prompt.txt", pack_dir / "system_prompt.txt")
    manifest_src = out_dir / "examples_manifest.json"
    data_version = json.loads(manifest_src.read_text(encoding="utf-8"))["data_version"] if manifest_src.exists() else "unknown"
    manifest = {"data_version": data_version, "seed": a.seed, "max_side": a.max_side, "examples": rep["examples"],
                "images": rep["images"], "image_mb": round(rep["bytes_images"] / 1e6, 1), "dropped_for_missing_photo": len(rep["missing"])}
    (pack_dir / "pack_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (pack_dir / "README.txt").write_text(
        "Training pack for the museum assistant. Contains Louvre photos: keep it private, do not publish.\n", encoding="utf-8")
    zip_path = out_dir / "colab_pack.zip"
    size = zip_pack(pack_dir, zip_path)
    print(json.dumps(manifest, indent=2))
    print(f"zip: {zip_path}  ({size / 1e6:.0f} MB)")
    if rep["missing"]:
        print(f"WARNING: {len(rep['missing'])} examples dropped because a photo could not be opened, e.g. {rep['missing'][:3]}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
