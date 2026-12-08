"""colab_data.py - Phase 3: turns one example (a line of examples_*.jsonl) into what the trainer / generator needs.

Pure Python + Pillow, no torch, so it is tested on the computer (tests/test_colab_data.py) and then imported unchanged by
the Colab notebook (it travels inside colab_pack.zip).

An example's user turn has one "<image>" marker per photo and an `images` list in the same order. A model processor wants
the photo itself in the message, in the place of the marker, so build_messages() splits the text at the markers and puts
a PIL image there. Nothing else about the text is changed: the model sees the same RECORDS / QUESTION text that was checked.
"""
import json
import os
import random
from pathlib import Path

IMAGE_MARK = "<image>"


def load_jsonl(path) -> list[dict]:
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out


def apply_augment(img, spec: dict):
    """the same recipes as examplelib.apply_augment (blur / crop / dark), copied so the notebook needs no other file"""
    from PIL import Image, ImageEnhance, ImageFilter
    t = spec["type"]
    w, h = img.size
    if t == "blur":
        return img.filter(ImageFilter.GaussianBlur(radius=max(2.0, spec["radius_frac"] * min(w, h))))
    if t == "crop":
        x0, y0, x1, y1 = spec["box"]
        box = (int(x0 * w), int(y0 * h), max(int(x0 * w) + 8, int(x1 * w)), max(int(y0 * h) + 8, int(y1 * h)))
        return img.crop(box).resize((w, h), Image.BICUBIC)
    if t == "dark":
        return ImageEnhance.Brightness(img).enhance(spec["factor"])
    raise ValueError(t)


def resize_max_side(img, max_side: int):
    w, h = img.size
    s = max(w, h)
    if s <= max_side:
        return img
    k = max_side / s
    from PIL import Image
    return img.resize((max(1, round(w * k)), max(1, round(h * k))), Image.LANCZOS)


def load_image(pack_dir, im: dict, max_side: int = 448):
    """the example's photo: the resized copy from the pack, degraded by the recipe if the example has one"""
    from PIL import Image
    p = Path(pack_dir) / im["pack"]
    img = Image.open(p).convert("RGB")
    img = resize_max_side(img, max_side)
    if im.get("augment"):
        img = apply_augment(img, im["augment"])
    return img


def split_marks(text: str) -> tuple[int, str]:
    """-> (number of <image> markers at the start, the text after them). Examples put every marker first, one per line."""
    n = text.count(IMAGE_MARK)
    body = text.replace(IMAGE_MARK, "")
    return n, body.lstrip("\n")


def build_messages(ex: dict, image_loader=None, system_mode: str = "system", upto: int | None = None) -> list[dict]:
    """The example as chat messages with content parts: [{"type":"text","text":..}, {"type":"image","image":PIL}].

    image_loader(im_dict) -> PIL image (or anything the processor takes). None = leave a {"type":"image"} placeholder.
    system_mode: "system" keeps the system turn; "prepend" puts the system text at the top of the first user turn
                 (for chat templates that have no system role).
    upto: include messages[:upto] only (a generation prompt stops before the last answer).
    """
    msgs = ex["messages"] if upto is None else ex["messages"][:upto]
    images = list(ex.get("images") or [])
    cursor = 0
    out, system_text, first_user = [], None, True
    for m in msgs:
        role, text = m["role"], m["content"]
        if role == "system":
            if system_mode == "system":
                out.append({"role": "system", "content": [{"type": "text", "text": text}]})
            else:
                system_text = text
            continue
        if role == "user":
            n, body = split_marks(text)
            parts = []
            for _ in range(n):
                if cursor >= len(images):
                    raise ValueError(f"{ex.get('id')}: more <image> markers than images")
                im = images[cursor]
                cursor += 1
                parts.append({"type": "image", "image": image_loader(im) if image_loader else None})
            if system_text is not None and first_user:
                body = system_text + "\n\n" + body
            first_user = False
            parts.append({"type": "text", "text": body})
            out.append({"role": "user", "content": parts})
        else:
            out.append({"role": "assistant", "content": [{"type": "text", "text": text}]})
    if upto is None and cursor != len(images):
        raise ValueError(f"{ex.get('id')}: {len(images)} images but {cursor} markers")
    return out


def training_item(ex: dict, pack_dir, system_mode="system", max_side=448) -> dict:
    loader = lambda im: load_image(pack_dir, im, max_side)
    return {"id": ex["id"], "messages": build_messages(ex, loader, system_mode)}


def generation_item(ex: dict, pack_dir, system_mode="system", max_side=448) -> tuple[list[dict], str]:
    """-> (messages up to the last user turn, the reference answer). For a follow-up the first answer stays in the prompt
    (the model is asked only for the last answer)."""
    last = len(ex["messages"]) - 1
    assert ex["messages"][last]["role"] == "assistant"
    loader = lambda im: load_image(pack_dir, im, max_side)
    return build_messages(ex, loader, system_mode, upto=last), ex["messages"][last]["content"]


def shuffled(examples: list[dict], seed: int) -> list[dict]:
    """a fixed shuffle: any prefix is an unbiased sample of the file (so 'first 4,000' is a fair training subset)"""
    r = random.Random(seed)
    out = list(examples)
    r.shuffle(out)
    return out
