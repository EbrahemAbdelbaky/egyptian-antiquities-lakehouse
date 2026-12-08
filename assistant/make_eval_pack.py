r"""make_eval_pack.py - packs ALL 2,000 test questions (and their photos) + the trained adapter into ONE zip for Kaggle.

  cd D:\gold_app\assistant
  py -3.14 make_eval_pack.py                 -> data\eval_pack.zip   (upload it to Kaggle as a private Dataset)

Why: the paper's assistant numbers come from the first 300 test questions only. This pack lets the same model answer all 2,000,
in the SAME fixed order (shuffle seed 7), so the 300 already answered are the first 300 and are reused, not answered again.
The script stops if the order does not match the old pack or the old answers.
Louvre photos are inside the zip: keep the Kaggle dataset PRIVATE.
"""
import json
import shutil
import sys
import zipfile
from pathlib import Path

import colab_data as CD
import make_train_package as MP
from cardlib import load_config

HERE = Path(__file__).parent


def main():
    out_dir = Path(load_config(str(HERE / "config.toml"))["paths"]["out_dir"])
    run1 = out_dir / "runs" / "run1"
    lora = run1 / "lora"
    for p in (lora / "adapter_config.json", lora / "adapter_model.safetensors",
              run1 / "preds_finetuned_test.jsonl", run1 / "preds_zeroshot_test.jsonl"):
        if not p.exists():
            raise SystemExit(f"missing: {p}")
    work = out_dir / "eval_pack"
    if work.exists():
        shutil.rmtree(work)
    pack = work / "pack"
    MP.SPLIT_FILES = {"test": "examples_test.jsonl"}          # test only, ALL of it (no limit), same shuffle as before
    rep = MP.build_pack(out_dir, pack, seed=7, max_side=448, limits={})
    if rep["missing"]:
        raise SystemExit(f"{len(rep['missing'])} test questions lost a photo, e.g. {rep['missing'][:3]} - order would shift, stopped")
    new_ids = [json.loads(l)["id"] for l in (pack / "test.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    # check 1: the old pack's 400 test questions are the first 400 of the new order
    old_pack = out_dir / "colab_pack" / "test.jsonl"
    if old_pack.exists():
        old_ids = [json.loads(l)["id"] for l in old_pack.read_text(encoding="utf-8").splitlines() if l.strip()]
        if new_ids[:len(old_ids)] != old_ids:
            raise SystemExit("the new order does not start with the old pack's questions - stopped")
        print(f"check 1 ok: the first {len(old_ids)} questions are the old pack's, in the same order")
    # check 2: the 300 answered questions are exactly the first 300
    for name in ("finetuned", "zeroshot"):
        ids = [json.loads(l)["id"] for l in (run1 / f"preds_{name}_test.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
        if sorted(ids) != sorted(new_ids[:len(ids)]):
            raise SystemExit(f"preds_{name}_test.jsonl is not the first {len(ids)} questions - stopped")
        print(f"check 2 ok: preds_{name}_test.jsonl = the first {len(ids)} questions")
    shutil.copy(HERE / "colab_data.py", pack / "colab_data.py")
    shutil.copy(HERE / "system_prompt.txt", pack / "system_prompt.txt")
    manifest_src = out_dir / "examples_manifest.json"
    dv = json.loads(manifest_src.read_text(encoding="utf-8"))["data_version"] if manifest_src.exists() else "unknown"
    (pack / "pack_manifest.json").write_text(json.dumps({"data_version": dv, "seed": 7, "max_side": 448, "examples": rep["examples"],
        "images": rep["images"], "purpose": "evaluation of run1 on all test questions"}, indent=2), encoding="utf-8")
    shutil.copytree(lora, work / "lora")
    if (run1 / "run_info.json").exists():
        shutil.copy(run1 / "run_info.json", work / "lora" / "run_info.json")
    (work / "seed_preds").mkdir()
    for name in ("finetuned", "zeroshot"):
        shutil.copy(run1 / f"preds_{name}_test.jsonl", work / "seed_preds" / f"preds_{name}_test.jsonl")
    zpath = out_dir / "eval_pack.zip"
    with zipfile.ZipFile(zpath, "w") as z:
        for p in sorted(work.rglob("*")):
            if p.is_file():
                comp = zipfile.ZIP_STORED if p.suffix.lower() in (".jpg", ".safetensors") else zipfile.ZIP_DEFLATED
                z.write(p, p.relative_to(work).as_posix(), compress_type=comp)
    photos = sum(1 for l in (pack / "test.jsonl").read_text(encoding="utf-8").splitlines() if l.strip() and json.loads(l).get("images"))
    print(f"\ntest questions: {len(new_ids)}  (with a photo: {photos})   photos in the pack: {rep['images']}")
    print(f"zip: {zpath}  ({zpath.stat().st_size / 1e6:.0f} MB)  -> upload to Kaggle as a PRIVATE dataset")
    return 0


if __name__ == "__main__":
    sys.exit(main())
