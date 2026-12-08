#!/usr/bin/env python3
"""
Embed-Images.py
===============
Turns every object photo (main photo + extra angles) into an "embedding":
a list of numbers (a fingerprint) produced by a vision model from Hugging Face.
Two photos of the same object should get fingerprints that are close to each other.

What it does
  1. Finds the photos of the 14,817 Gold-matched objects (list: extra_views_jobs.csv)
        main photo : <root>\\images\\<museum>\\<object_key>.<ext>
        extra views: <root>\\images_extra\\<museum>\\<object_key>_v<N>.<ext>
  2. Opens each photo, fixes colour mode (grey / CMYK / transparent -> RGB), keeps the aspect ratio
     (letterbox: shrink to fit a square and pad with neutral colour; NO cropping, so thin photos lose nothing).
  3. Runs the model on the GPU (falls back to CPU, much slower) and saves the fingerprints.
  4. Also saves the md5 of every file (to find identical photos shared by different objects).

Run (PowerShell, from any folder):
    python Embed-Images.py --limit 200                 quick test (200 photos, ~1 min incl. model download)
    python Embed-Images.py                             full run with DINOv2 (default)
    python Embed-Images.py --model clip-b16            the same with CLIP, for the comparison

Needs: pip install torch torchvision (CUDA build)  +  pip install transformers pillow numpy pandas
It only READS the photos. It writes only into --out.
"""
import argparse
import hashlib
import io
import os
import re
import sys
import time

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import numpy as np

try:
    import torch
    from torch.utils.data import DataLoader, Dataset
except ImportError:  # lets the helper functions be imported/tested without torch
    torch, DataLoader, Dataset = None, None, object

try:
    from PIL import Image, ImageOps
except ImportError:
    print("Pillow is missing. Run:  pip install pillow")
    sys.exit(1)

# name -> (family, Hugging Face id, mean, std)
IMAGENET = ((0.485, 0.456, 0.406), (0.229, 0.224, 0.225))
CLIPNORM = ((0.48145466, 0.4578275, 0.40821073), (0.26862954, 0.26130258, 0.27577711))
MODELS = {
    "dinov2-base": ("dinov2", "facebook/dinov2-base") + IMAGENET,
    "dinov2-small": ("dinov2", "facebook/dinov2-small") + IMAGENET,
    "dinov2-large": ("dinov2", "facebook/dinov2-large") + IMAGENET,
    "clip-b16": ("clip", "openai/clip-vit-base-patch16") + CLIPNORM,
    "clip-b32": ("clip", "openai/clip-vit-base-patch32") + CLIPNORM,
    "clip-l14": ("clip", "openai/clip-vit-large-patch14") + CLIPNORM,                       # bigger CLIP (about 1.7 GB download)
    "clip-h14": ("clip", "laion/CLIP-ViT-H-14-laion2B-s32B-b79K") + CLIPNORM,              # biggest one tried (about 3.9 GB download)
}
EXTRA_RE = re.compile(r"^(.+)_v(\d+)\.[A-Za-z0-9]+$")


# --------------------------------------------------------------------------- index of photos
def build_index(root, jobs_csv):
    """One record per photo: museum, object_key, view_no (1 = main photo), kind, file."""
    import csv
    wanted = set()
    with open(jobs_csv, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            wanted.add((r["museum"], str(r["object_key"])))
    recs = []
    for museum in sorted({m for m, _ in wanted}):
        d = os.path.join(root, "images", museum)
        if os.path.isdir(d):
            for e in os.scandir(d):
                if e.is_file():
                    stem = os.path.splitext(e.name)[0]
                    if (museum, stem) in wanted:
                        recs.append((museum, stem, 1, "main", e.path))
        d = os.path.join(root, "images_extra", museum)
        if os.path.isdir(d):
            for e in os.scandir(d):
                m = EXTRA_RE.match(e.name) if e.is_file() else None
                if m and (museum, m.group(1)) in wanted:
                    recs.append((museum, m.group(1), int(m.group(2)), "extra", e.path))
    recs.sort(key=lambda r: (r[0], r[1], r[2]))
    return recs


# --------------------------------------------------------------------------- one photo -> tensor
def to_rgb(im):
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, mask=im.split()[-1])
        return bg
    return im.convert("RGB")


def preprocess(data, size, mean, std):
    """bytes of a photo -> float32 array (3,size,size), letterboxed. Padding = 0 after normalisation (neutral)."""
    im = Image.open(io.BytesIO(data))
    im = ImageOps.exif_transpose(im)
    w0, h0 = im.size
    im = to_rgb(im)
    scale = size / float(max(w0, h0))
    nw, nh = max(1, int(round(w0 * scale))), max(1, int(round(h0 * scale)))
    im = im.resize((nw, nh), Image.BICUBIC)
    arr = (np.asarray(im, dtype=np.float32) / 255.0 - np.array(mean, np.float32)) / np.array(std, np.float32)
    canvas = np.zeros((size, size, 3), np.float32)
    y, x = (size - nh) // 2, (size - nw) // 2
    canvas[y:y + nh, x:x + nw] = arr
    return canvas.transpose(2, 0, 1), w0, h0


class Photos(Dataset):
    def __init__(self, recs, size, mean, std):
        self.recs, self.size, self.mean, self.std = recs, size, mean, std

    def __len__(self):
        return len(self.recs)

    def __getitem__(self, i):
        path = self.recs[i][4]
        try:
            with open(path, "rb") as f:
                data = f.read()
            md5 = hashlib.md5(data).hexdigest()
            arr, w, h = preprocess(data, self.size, self.mean, self.std)
            return torch.from_numpy(arr), i, md5, w, h, 1
        except Exception:
            return torch.zeros(3, self.size, self.size), i, "", 0, 0, 0


# --------------------------------------------------------------------------- model
def load_model(name, device):
    from transformers import AutoModel, CLIPModel
    family, hf_id = MODELS[name][0], MODELS[name][1]
    print("loading %s  (%s) - the first time this downloads the weights from Hugging Face" % (name, hf_id), flush=True)
    model = (CLIPModel if family == "clip" else AutoModel).from_pretrained(hf_id)
    return family, model.to(device).eval()


def embed_batch(family, model, x, device):
    with torch.no_grad(), torch.autocast(device_type="cuda", dtype=torch.float16, enabled=(device == "cuda")):
        if family == "dinov2":
            h = model(pixel_values=x).last_hidden_state          # (B, 1+patches, D), already layer-normed
            return {"cls": h[:, 0].float(), "mean": h[:, 1:].mean(1).float()}
        out = model.get_image_features(pixel_values=x)
        if not torch.is_tensor(out):                              # newer transformers may return an object
            out = out.image_embeds if getattr(out, "image_embeds", None) is not None else out.pooler_output
        return {"emb": out.float()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=r"D:\data\bronze")
    ap.add_argument("--jobs", default="", help="default: <root>\\extra_views_jobs.csv")
    ap.add_argument("--model", default="dinov2-base", choices=sorted(MODELS))
    ap.add_argument("--out", default="", help="default: <root>\\embeddings")
    ap.add_argument("--size", type=int, default=224)
    ap.add_argument("--batch", type=int, default=64)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--limit", type=int, default=0, help="only the first N photos (quick test)")
    a = ap.parse_args()
    if torch is None:
        print("PyTorch is missing. Run the torch install command first.")
        return 1
    try:
        import transformers  # noqa
    except ImportError:
        print("transformers is missing. Run:  pip install transformers")
        return 1

    jobs = a.jobs or os.path.join(a.root, "extra_views_jobs.csv")
    out = a.out or os.path.join(a.root, "embeddings")
    os.makedirs(out, exist_ok=True)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    if device == "cuda":
        print("device: GPU - %s" % torch.cuda.get_device_name(0))
    else:
        print("WARNING: no GPU found by PyTorch -> running on CPU (about 10x slower). Tell Claude.")

    t0 = time.time()
    recs = build_index(a.root, jobs)
    if a.limit:
        step = max(1, len(recs) // a.limit)          # spread the test over museums/objects
        recs = recs[::step][: a.limit]
    n_main = sum(r[3] == "main" for r in recs)
    print("photos: %d  (main %d, extra views %d)  |  objects: %d" % (len(recs), n_main, len(recs) - n_main, len({(r[0], r[1]) for r in recs})))
    if not recs:
        print("No photos found under %s" % a.root)
        return 1

    family, model = load_model(a.model, device)
    mean, std = MODELS[a.model][2], MODELS[a.model][3]
    dl = DataLoader(Photos(recs, a.size, mean, std), batch_size=a.batch, num_workers=a.workers, shuffle=False,
                    pin_memory=(device == "cuda"))
    parts, md5, wid, hei, okf = {}, [""] * len(recs), [0] * len(recs), [0] * len(recs), [0] * len(recs)
    done, t1 = 0, time.time()
    for bi, (x, idx, hs, ws, hs_, oks) in enumerate(dl):
        e = embed_batch(family, model, x.to(device, non_blocking=True), device)
        for k, v in e.items():
            parts.setdefault(k, []).append(v.cpu().numpy())
        for j, i in enumerate(idx.tolist()):
            md5[i], wid[i], hei[i], okf[i] = hs[j], int(ws[j]), int(hs_[j]), int(oks[j])
        done += len(idx)
        if bi % 25 == 0 or done == len(recs):
            rate = done / max(1e-6, time.time() - t1)
            print("  %6d / %d   %.0f photos/s   about %.0f s left" % (done, len(recs), rate, (len(recs) - done) / max(rate, 1e-6)), flush=True)

    tag = a.model + ("_test%d" % a.limit if a.limit else "")
    arrays = {k: np.concatenate(v).astype(np.float32) for k, v in parts.items()}
    np.savez(os.path.join(out, tag + ".npz"), **arrays)
    import csv
    with open(os.path.join(out, tag + "_index.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, quoting=csv.QUOTE_ALL)
        w.writerow(["row", "museum", "object_key", "view_no", "kind", "file", "md5", "width", "height", "ok"])
        for i, r in enumerate(recs):
            w.writerow([i, r[0], r[1], r[2], r[3], r[4], md5[i], wid[i], hei[i], okf[i]])
    bad = len(recs) - sum(okf)
    print("\nDone in %.0f s | unreadable photos: %d | saved: %s" % (time.time() - t0, bad, os.path.join(out, tag + ".npz")))
    print("arrays saved:", {k: v.shape for k, v in arrays.items()})
    return 0


if __name__ == "__main__":
    sys.exit(main())
