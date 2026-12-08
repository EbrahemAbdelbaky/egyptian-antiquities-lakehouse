"""Tests of the Phase 3 data helpers (colab_data.py, make_train_package.py). No torch needed."""
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import colab_data as CD  # noqa: E402
import make_train_package as MP  # noqa: E402
from cardlib import load_config  # noqa: E402

CONFIG = os.environ.get("ASSISTANT_CONFIG", str(ROOT / "config.toml"))


def ex_text(i=0):
    return {"id": f"train-fact-{i:06d}", "type": "fact", "images": [],
            "messages": [{"role": "system", "content": "SYS"},
                         {"role": "user", "content": "RECORDS\n[RECORD a]\n\nQUESTION\nWhat is it?"},
                         {"role": "assistant", "content": "A scarab."}], "train_on": [2]}


def ex_photo(i=0, aug=None):
    e = ex_text(i)
    e["type"] = "photo"
    e["images"] = [{"card_id": "met:1", "md5": f"md5{i}", "path": f"/x/{i}.jpg", "augment": aug}]
    e["messages"][1]["content"] = "<image>\nRECORDS\n[RECORD a]\n\nQUESTION\nWhat is this?"
    return e


def ex_follow():
    e = ex_photo(3)
    e["messages"] += [{"role": "user", "content": "And its material?"}, {"role": "assistant", "content": "Faience."}]
    e["train_on"] = [2, 4]
    return e


def test_split_marks():
    assert CD.split_marks("<image>\n<image>\nRECORDS\nx") == (2, "RECORDS\nx")
    assert CD.split_marks("RECORDS\nx") == (0, "RECORDS\nx")


def test_build_messages_text_and_system_modes():
    m = CD.build_messages(ex_text())
    assert [x["role"] for x in m] == ["system", "user", "assistant"]
    assert m[1]["content"] == [{"type": "text", "text": "RECORDS\n[RECORD a]\n\nQUESTION\nWhat is it?"}]
    p = CD.build_messages(ex_text(), system_mode="prepend")
    assert [x["role"] for x in p] == ["user", "assistant"]
    assert p[0]["content"][-1]["text"].startswith("SYS\n\nRECORDS")


def test_build_messages_places_images_before_text():
    m = CD.build_messages(ex_photo(), image_loader=lambda im: f"IMG:{im['md5']}")
    parts = m[1]["content"]
    assert parts[0] == {"type": "image", "image": "IMG:md50"} and parts[-1]["type"] == "text"
    assert "<image>" not in parts[-1]["text"]


def test_marker_image_mismatch_is_an_error():
    e = ex_photo()
    e["images"] = []
    with pytest.raises(ValueError):
        CD.build_messages(e)
    e2 = ex_text()
    e2["images"] = [{"md5": "m"}]
    with pytest.raises(ValueError):
        CD.build_messages(e2)


def test_generation_item_stops_before_the_last_answer():
    e = ex_follow()
    last = len(e["messages"]) - 1
    m = CD.build_messages(e, lambda im: "I", upto=last)
    assert m[-1]["role"] == "user" and any(x["role"] == "assistant" for x in m)  # the first answer stays in the prompt
    assert e["messages"][last]["content"] == "Faience."


def test_shuffled_is_fixed_and_a_permutation():
    xs = [{"id": i} for i in range(50)]
    a, b = CD.shuffled(xs, 7), CD.shuffled(xs, 7)
    assert a == b and sorted(x["id"] for x in a) == list(range(50)) and a != xs
    assert CD.shuffled(xs, 8) != a


def test_load_image_resizes_and_augments(tmp_path):
    from PIL import Image
    (tmp_path / "images").mkdir()
    Image.new("RGB", (900, 600), (200, 100, 50)).save(tmp_path / "images" / "a.jpg")
    img = CD.load_image(tmp_path, {"pack": "images/a.jpg"}, max_side=300)
    assert max(img.size) == 300
    dark = CD.load_image(tmp_path, {"pack": "images/a.jpg", "augment": {"type": "dark", "factor": 0.05}}, 300)
    assert sum(dark.getpixel((5, 5))) < 0.2 * sum(img.getpixel((5, 5)))


def test_build_pack_end_to_end(tmp_path):
    from PIL import Image
    out = tmp_path / "data"
    out.mkdir()
    src = tmp_path / "src"
    src.mkdir()
    for i in range(3):
        Image.new("RGB", (800, 700), (i * 50, 20, 20)).save(src / f"{i}.jpg")
    for split, n in (("train", 6), ("validation", 2), ("test", 2)):
        exs = [ex_photo(j) if j % 2 == 0 else ex_text(j) for j in range(n)]
        for e in exs:
            e["split"] = split
            for im in e["images"]:
                im["path"] = f"X:/{int(im['md5'][3:]) % 3}.jpg"
        (out / f"examples_{split}.jsonl").write_text("\n".join(json.dumps(e) for e in exs) + "\n", encoding="utf-8")
    rep = MP.build_pack(out, tmp_path / "pack", seed=7, max_side=256, path_map=lambda p: src / p.split("/")[-1])
    assert rep["examples"] == {"train": 6, "validation": 2, "test": 2} and not rep["missing"] and rep["images"] >= 1
    tr = CD.load_jsonl(tmp_path / "pack" / "train.jsonl")
    assert all("path" not in im and im["pack"].startswith("images/") for e in tr for im in e["images"])
    it = CD.training_item(next(e for e in tr if e["images"]), tmp_path / "pack", max_side=256)
    assert it["messages"][1]["content"][0]["type"] == "image"
    z = MP.zip_pack(tmp_path / "pack", tmp_path / "p.zip")
    assert z > 0


def test_missing_photo_drops_the_example(tmp_path):
    out = tmp_path / "data"
    out.mkdir()
    e = ex_photo(1)
    e["split"] = "train"
    for s in ("train", "validation", "test"):
        (out / f"examples_{s}.jsonl").write_text(json.dumps(e) + "\n", encoding="utf-8")
    rep = MP.build_pack(out, tmp_path / "pack", path_map=lambda p: tmp_path / "nope.jpg")
    assert rep["examples"]["train"] == 0 and len(rep["missing"]) == 3


def _real():
    try:
        out = Path(load_config(CONFIG)["paths"]["out_dir"])
    except Exception:
        return None
    return out if (out / "examples_validation.jsonl").exists() else None


@pytest.mark.skipif(_real() is None, reason="examples not built")
def test_real_examples_all_convert():
    out = _real()
    n = 0
    for s in ("train", "validation", "test"):
        for e in CD.load_jsonl(out / f"examples_{s}.jsonl"):
            m = CD.build_messages(e, lambda im: "IMG")
            assert m[-1]["role"] == "assistant"
            assert sum(1 for x in m for p in x["content"] if p["type"] == "image") == len(e["images"])
            n += 1
    assert n >= 300
