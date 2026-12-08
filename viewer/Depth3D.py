#!/usr/bin/env python3
"""
Depth3D.py
==========
The depth layers behind the "3D" button of the Viewer (a single photo that is turned a little).

  photo  ->  a depth map  ->  three layers the browser draws in WebGL:
              depth.png  how far each point of the object is from the backdrop (white = near)
              fg.png     the object cut out of its backdrop (with soft edges)
              bg.jpg     the backdrop with the object removed (filled in), seen behind the object when it is tilted

The depth map comes from Depth Anything V2 Small  (Apache-2.0, 24.8 M parameters, ~100 MB, Hugging Face id
depth-anything/Depth-Anything-V2-Small-hf).  It is downloaded once, the first time the 3D button is used on a single
photo, and then runs on the same GPU as the Viewer.  If the model cannot be loaded (no internet on the first use, no
transformers) the Viewer still works: the depth is then a rough estimate from the outline of the object, and the answer
says so ("source": "outline").

Nothing is invented: only the photo itself is bent a little.  The back and the sides that were never photographed stay
unseen - that is why the turn is limited to about 25 degrees.

Only numpy and Pillow are needed here (torch and transformers are used only for the model).
"""
import base64
import io
import os
import threading
import time
from collections import OrderedDict

import numpy as np
from PIL import Image, ImageDraw

MODEL_ID = "depth-anything/Depth-Anything-V2-Small-hf"


# --------------------------------------------------------------------------- small image helpers (numpy only)
def box_blur(a, r):
    """Three passes of a box blur ~ a Gaussian of radius r (pixels). Works on (h, w) or (h, w, c)."""
    r = int(round(r))
    if r < 1:
        return a.astype(np.float32)
    out = a.astype(np.float32)
    for axis in (0, 1):
        for _ in range(3):
            k = r
            n = out.shape[axis]
            pad = [(0, 0)] * out.ndim
            pad[axis] = (k + 1, k)
            p = np.pad(out, pad, mode="edge")
            c = np.cumsum(p, axis=axis, dtype=np.float64)
            hi = np.take(c, np.arange(2 * k + 1, 2 * k + 1 + n), axis=axis)
            lo = np.take(c, np.arange(0, n), axis=axis)
            out = ((hi - lo) / (2 * k + 1)).astype(np.float32)
    return out


def run_max(a, k, axis):
    out = a.copy()
    n = a.shape[axis]
    for s in range(1, k + 1):
        sl_a = [slice(None)] * a.ndim
        sl_b = [slice(None)] * a.ndim
        sl_a[axis], sl_b[axis] = slice(s, n), slice(0, n - s)
        out[tuple(sl_a)] = np.maximum(out[tuple(sl_a)], a[tuple(sl_b)])
        out[tuple(sl_b)] = np.maximum(out[tuple(sl_b)], a[tuple(sl_a)])
    return out


def dilate(m, k):
    return run_max(run_max(m, k, 0), k, 1) if k > 0 else m


def erode(m, k):
    return ~dilate(~m, k) if k > 0 else m


def fill_holes(m):
    """Pixels of the mask that are not connected to the frame's border (the holes inside the object) become part of it."""
    im = Image.fromarray(np.pad((m * 255).astype(np.uint8), 1), "L").copy()      # copy: the flood fill needs a writable image
    ImageDraw.floodfill(im, (0, 0), 128)
    a = np.asarray(im)[1:-1, 1:-1]
    return m | (a == 0)


def span_fill(m):
    """Fill each row between its first and last object pixel (used when there is no depth map to say what is object and what is not)."""
    before = np.cumsum(m, 1) > 0
    after = np.cumsum(m[:, ::-1], 1)[:, ::-1] > 0
    return m | (before & after)


def otsu(x, bins=64):
    h, _ = np.histogram(x, bins=bins, range=(0, 1))
    p = h / max(h.sum(), 1)
    w0 = np.cumsum(p)
    mu = np.cumsum(p * np.arange(bins))
    sb = (mu[-1] * w0 - mu) ** 2 / np.maximum(w0 * (1 - w0), 1e-9)
    return (int(np.argmax(sb)) + 1) / bins


def push_pull(rgb, valid):
    """Fill the pixels where valid is False from the valid ones around them (a pyramid of averages). rgb: float (h, w, 3)."""
    h, w, _ = rgb.shape
    if not valid.any():
        return np.broadcast_to(rgb.reshape(-1, 3).mean(0), rgb.shape).copy()
    L = 1
    while (1 << L) < max(h, w) and L < 9:
        L += 1
    H, W = -(-h // (1 << L)) * (1 << L), -(-w // (1 << L)) * (1 << L)
    c = np.zeros((H, W, 3), np.float32)
    n = np.zeros((H, W), np.float32)
    c[:h, :w] = rgb * valid[..., None]
    n[:h, :w] = valid
    levels = [(c, n)]
    for _ in range(L):
        c = c.reshape(c.shape[0] // 2, 2, c.shape[1] // 2, 2, 3).sum((1, 3))
        n = n.reshape(n.shape[0] // 2, 2, n.shape[1] // 2, 2).sum((1, 3))
        levels.append((c, n))
    c, n = levels[-1]
    est = c / np.maximum(n[..., None], 1e-6)
    est = np.where(n[..., None] > 0, est, rgb.reshape(-1, 3).mean(0))
    for c, n in reversed(levels[:-1]):
        H2, W2 = c.shape[:2]
        up = np.dstack([np.asarray(Image.fromarray(np.ascontiguousarray(est[..., k]), "F").resize((W2, H2), Image.BILINEAR)) for k in range(3)])
        own = c / np.maximum(n[..., None], 1e-6)
        est = np.where(n[..., None] > 0, own, up)
    return est[:h, :w]


def encode(im, fmt, **kw):
    buf = io.BytesIO()
    im.save(buf, fmt, **kw)
    return "data:image/%s;base64,%s" % ("jpeg" if fmt == "JPEG" else fmt.lower(), base64.b64encode(buf.getvalue()).decode("ascii"))


# --------------------------------------------------------------------------- the object matte from a plain backdrop
def backdrop_matte(a, close_frac=0.045):
    """a: uint8 (h, w, 3).  Fits a smooth surface (a quadratic in x and y) to the border of the photo, takes it as the backdrop
    and marks what differs from it.  Returns (matte bool, plain: True when the border really looks like a backdrop)."""
    h, w, _ = a.shape
    b = max(3, int(min(h, w) * 0.05))
    yy, xx = np.mgrid[0:h, 0:w]
    ring = np.zeros((h, w), bool)
    ring[:b], ring[-b:], ring[:, :b], ring[:, -b:] = True, True, True, True
    X = (xx / max(w - 1, 1) * 2 - 1).astype(np.float32)
    Y = (yy / max(h - 1, 1) * 2 - 1).astype(np.float32)
    feats = np.stack([np.ones_like(X), X, Y, X * Y, X * X, Y * Y], -1)
    idx = np.flatnonzero(ring.ravel())
    if len(idx) > 4000:
        idx = np.random.default_rng(0).choice(idx, 4000, replace=False)
    F = feats.reshape(-1, 6)
    A = a.reshape(-1, 3).astype(np.float32)
    coef = np.linalg.lstsq(F[idx], A[idx], rcond=None)[0]
    bg = (F @ coef).reshape(h, w, 3)
    res = np.abs(a.astype(np.float32) - bg).max(2)
    spread = float(np.median(res[ring])) + 1e-3
    plain = float(np.percentile(res[ring], 90)) < 22
    m = res > max(24.0, 5.0 * spread)                                              # shadows on the backdrop stay below this
    m = box_blur(m.astype(np.float32), max(2, int(min(h, w) * 0.012))) > 0.5          # remove specks, smooth the outline
    k = max(3, int(min(h, w) * close_frac))
    m = erode(dilate(m, k), k)                                                      # close gaps (dark parts of the object look like the backdrop)
    m = fill_holes(m)
    return m, plain


# --------------------------------------------------------------------------- the maker
class DepthMaker:
    def __init__(self, device="cpu", mock=False):
        self.device = device
        self.mock = mock
        self.state = "idle"                       # idle -> loading -> ready | missing
        self.note = ""
        self.model = self.proc = self.torch = None
        self.lock = threading.Lock()
        self.cache = OrderedDict()

    # ---- the model, loaded in the background the first time it is wanted
    def start(self):
        with self.lock:
            if self.state != "idle":
                return
            self.state = "loading"
        threading.Thread(target=self._load, daemon=True).start()

    def _load(self):
        t0 = time.time()
        try:
            time.sleep(float(os.environ.get("DEPTH_TEST_DELAY", "0")))
            if self.mock:
                raise RuntimeError("mock mode: the depth model is not loaded")
            import torch
            from transformers import AutoImageProcessor, AutoModelForDepthEstimation
            print("loading Depth Anything V2 Small on %s (the first time it is downloaded, ~100 MB) ..." % self.device, flush=True)
            self.proc = AutoImageProcessor.from_pretrained(MODEL_ID)
            dev = "cuda" if (torch.cuda.is_available() and self.device == "cuda") else "cpu"
            self.model = AutoModelForDepthEstimation.from_pretrained(MODEL_ID).to(dev).eval()
            self.torch, self.dev = torch, dev
            self.note = "Depth Anything V2 Small on %s" % dev
            self.state = "ready"
            print("depth model ready (%.0f s)" % (time.time() - t0), flush=True)
        except Exception as e:                    # no internet on the first use, no transformers, ...
            self.note = "%s: %s" % (type(e).__name__, str(e)[:160])
            self.state = "missing"
            print("depth model not available (%s) - the 3D view uses a rough depth from the outline." % self.note, flush=True)

    def status(self):
        return dict(state=self.state, note=self.note, model=MODEL_ID)

    # ---- depth of one photo, 0 (far) .. 1 (near)
    def model_depth(self, im):
        torch = self.torch
        with self.lock:
            inputs = self.proc(images=im, return_tensors="pt")
            inputs = {k: v.to(self.dev) for k, v in inputs.items()}
            with torch.no_grad():
                pd = self.model(**inputs).predicted_depth
            pd = torch.nn.functional.interpolate(pd.unsqueeze(1), size=(im.height, im.width), mode="bicubic", align_corners=False)[0, 0]
            pd = pd.float().cpu().numpy()
        lo, hi = np.percentile(pd, (1, 99))
        return np.clip((pd - lo) / max(float(hi - lo), 1e-6), 0, 1).astype(np.float32)

    # ---- the three layers
    def layers(self, im, key=None, max_side=640):
        """im: PIL RGB.  Returns a dict ready for JSON, or None while the model is still being prepared."""
        if self.state == "idle":
            self.start()
        if self.state == "loading":
            return None
        ck = (key, max_side) if key is not None else None
        if ck is not None and ck in self.cache:
            self.cache.move_to_end(ck)
            return self.cache[ck]
        im = im.convert("RGB")
        im.thumbnail((max_side, max_side))
        a = np.asarray(im)
        h, w, _ = a.shape
        matte, plain = backdrop_matte(a, 0.045 if self.state == "ready" else 0.085)    # without the depth map, close wider
        if self.state != "ready":
            matte = span_fill(matte)
        frac = float(matte.mean())
        d, source = None, "outline"
        if self.state == "ready":
            try:
                d, source = self.model_depth(im), "depth-anything-v2-small"
            except Exception as e:
                self.note = "inference failed: %s" % str(e)[:120]
        if source == "outline" or d is None:
            d = None
        # the object matte: the backdrop fit when the backdrop is plain (the depth map fills the parts that look like the backdrop),
        # otherwise the near part of the depth map
        if d is not None:
            m2 = fill_holes(box_blur((d > otsu(d)).astype(np.float32), max(2, int(min(h, w) * 0.012))) > 0.5)
            if plain and 0.03 < frac < 0.9:
                k = max(3, int(min(h, w) * 0.06))
                matte = fill_holes(matte | (m2 & dilate(matte, k)))
                frac = float(matte.mean())
            elif 0.03 < float(m2.mean()) < 0.9:
                matte, frac = m2, float(m2.mean())
        if not (0.03 < frac < 0.9):
            matte, frac = np.ones((h, w), bool), 1.0                                 # the whole photo is one relief
        soft = box_blur(erode(matte, 1).astype(np.float32), 1.2)                 # soft edge, slightly inside the outline
        # the relief that moves the object
        if d is not None:
            inside = d[matte] if matte.any() else d.ravel()
            lo, hi = np.percentile(inside, (4, 98))
            rel = np.clip((d - lo) / max(float(hi - lo), 1e-6), 0, 1)
            rel = 0.18 + 0.82 * rel
        else:                                                                      # a pillow from the outline
            pil = box_blur(matte.astype(np.float32), max(3, int(min(h, w) * 0.07)))
            pil = pil / max(float(pil.max()), 1e-6)
            rel = 0.18 + 0.82 * np.sqrt(np.clip(pil, 0, 1))
        rel = box_blur(rel, 2) * soft if frac < 1.0 else box_blur(rel, 2)
        # backdrop = the photo with the object removed and filled in; the cut-out takes its colours outside the object
        rgb = a.astype(np.float32)
        keep = ~dilate(matte, max(2, int(min(h, w) * 0.012)))
        bg = push_pull(rgb, keep)
        bg = box_blur(bg, max(2, int(min(h, w) * 0.01)))
        fgc = np.where((soft > 0.5)[..., None], rgb, bg)
        fg = np.dstack([np.clip(fgc, 0, 255), soft * 255]).astype(np.uint8)
        out = dict(width=w, height=h, source=source, object_share=round(frac, 3),
                   depth=encode(Image.fromarray(np.clip(rel * 255, 0, 255).astype(np.uint8), "L"), "PNG"),
                   fg=encode(Image.fromarray(fg, "RGBA"), "PNG"),
                   bg=encode(Image.fromarray(np.clip(bg, 0, 255).astype(np.uint8)), "JPEG", quality=88))
        if ck is not None:
            self.cache[ck] = out
            while len(self.cache) > 14:
                self.cache.popitem(last=False)
        return out
