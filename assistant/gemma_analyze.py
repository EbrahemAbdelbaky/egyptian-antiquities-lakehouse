r"""gemma_analyze.py - the assistant's photo step done by Gemma alone (no DINOv2, no CLIP, no EgyptGate).

  analyze(photo_bytes) -> {"verdict": {...}, "gate": {...}, "neighbours": [5 closest objects]}      (the shape ask_api.py already reads)

1. Egyptian check   the language model looks at the photo and answers Yes / No ("is this an ancient Egyptian museum piece?").
2. Closest objects  Gemma's vision tower gives the photo a fingerprint; the 5 closest OBJECTS of the collection (by their closest photo) are returned.
3. Verdict          "exact" when the closest photo is so close that it is almost surely the same object (cut-off measured on VALIDATION photos).

Needs: D:\data\gemma_index\gemma_index.npz (build_gemma_index.py), the model server running (model_server.py, for the Egyptian check; without it the
check is off and every photo is passed on), and the calibration file gemma_calib.json written by:
    py -3.14 gemma_analyze.py --fit            (reads the index, writes D:\data\gemma_index\gemma_calib.json, takes a minute)
Quick test:
    py -3.14 gemma_analyze.py --test "D:\path\to\photo.jpg"
"""
import argparse
import base64
import hashlib
import io
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

os.environ.setdefault("HF_HOME", r"D:\hf_cache")
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
INDEX = r"D:\data\gemma_index\gemma_index.npz"
CALIB = r"D:\data\gemma_index\gemma_calib.json"
SPLITS = str(HERE / "data" / "splits.csv")
GOLD = r"C:\Users\ebrahem\OneDrive\Desktop\egyptain lakehouse\2_Flattened_Gold_Layer_Dataset\gold_flat_artifact.csv"
SERVER = "http://127.0.0.1:8770/generate"
GATE_PROMPT = ("<image>\nThis is a photograph of an ancient museum object. Which ancient culture made it? "
               "Answer with one word only: Egyptian, Greek, Roman, Etruscan, NearEastern or Other.")   # the way of asking that won (eval_gate_prompts.py, 'culture')


def l2(x):
    x = np.asarray(x, np.float32)
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-9)


class Cleaner:
    """centre (and optionally whiten) a fingerprint, learned from TRAIN photos only - the same cleaning eval_gemma_identify.py tested"""

    def __init__(self, X, kind, dims=256):
        self.kind = kind
        self.mu = X.mean(0)
        self.P = None
        if kind == "whitened":
            d = X.shape[1]                                              # the covariance in small pieces: one (n, d) float64 copy of the photos needs over 1 GB of memory
            C = np.zeros((d, d), np.float64)
            for i in range(0, len(X), 4000):
                c = (np.asarray(X[i:i + 4000], np.float32) - self.mu).astype(np.float64)
                C += c.T @ c
            C /= max(len(X) - 1, 1)
            w, V = np.linalg.eigh(C)
            o = np.argsort(w)[::-1][:min(dims, X.shape[1])]
            self.P = (V[:, o] / np.sqrt(np.maximum(w[o], 1e-6) + 1e-3 * w[o].max())).astype(np.float32)

    def __call__(self, X):
        if self.kind == "raw":
            return l2(X)
        X = np.asarray(X, np.float32)
        mu = self.mu.astype(np.float32)
        if self.P is None:
            return l2(X - mu)
        out = np.empty((len(X), self.P.shape[1]), np.float32)           # in pieces: a float64 copy of all the photos at once needs over 1.5 GB
        for i in range(0, len(X), 4000):
            out[i:i + 4000] = (X[i:i + 4000] - mu) @ self.P
        return l2(out)


class ServerEncoder:
    """Gemma's eyes in the running model server (POST /embed); same output shape as gemma_vision.VisionEncoder.embed"""

    def __init__(self, server, soft):
        self.url = server.rsplit("/", 1)[0] + "/embed"
        self.soft = soft

    @staticmethod
    def up(server):
        try:
            with urllib.request.urlopen(server.rsplit("/", 1)[0] + "/health", timeout=3) as r:
                return bool(json.loads(r.read()).get("ok"))
        except Exception:
            return False

    def embed(self, images):
        out = []
        for im in images:
            b = io.BytesIO()
            im.convert("RGB").save(b, "JPEG", quality=95)
            out.append(base64.b64encode(b.getvalue()).decode())
        body = json.dumps({"images": out, "soft_tokens": self.soft}).encode()
        req = urllib.request.Request(self.url, data=body, headers={"Content-Type": "application/json"})
        j = json.loads(urllib.request.urlopen(req, timeout=300).read().decode())
        if "error" in j:
            raise RuntimeError("model server /embed: " + j["error"])
        return {k: np.asarray(j[k], np.float32) for k in ("pre", "post")}


class GemmaAnalyzer:
    def __init__(self, index=INDEX, calib=CALIB, splits=SPLITS, gold=GOLD, server=SERVER, load_encoder=True):
        cal = json.load(open(calib)) if os.path.exists(calib) else {}
        self.layer = cal.get("layer", "pre")
        self.clean_kind = cal.get("clean", "whitened")
        self.exact_t = cal.get("exact_t")
        self.unusual_below = cal.get("unusual_below")
        # The cleaned fingerprints are kept in a small cache file next to the index. Building them reads the whole photo matrix
        # into memory, which did not fit next to the language model on this 16 GB laptop; the cache is much smaller.
        cache = Path(index).with_name("gemma_index_clean_%s_%s.npz" % (self.layer, self.clean_kind))
        if cache.exists() and cache.stat().st_mtime >= os.path.getmtime(index):
            c = np.load(cache, allow_pickle=False)
            self.cid = c["cid"].astype(str)
            self.soft = int(c["soft"])
            self.clean = Cleaner.__new__(Cleaner)
            self.clean.kind = self.clean_kind
            self.clean.mu = c["mu"]
            self.clean.P = c["P"] if c["P"].size else None
            self.V = c["V"]
        else:
            z = np.load(index, allow_pickle=False)
            self.cid = z["card_id"].astype(str)
            self.soft = int(z["soft"]) if "soft" in z.files else 280
            X = z[self.layer].astype(np.float32)
            sp = pd.read_csv(splits, dtype=str).set_index("card_id")["split"]
            fit = (pd.Series(self.cid).map(sp).fillna("none").values == "train")
            self.clean = Cleaner(X[fit], self.clean_kind)
            self.V = self.clean(X)
            del X                                                      # the full-size photo matrix is not needed again: only the cleaned 256 numbers per photo stay
            try:
                np.savez(cache, cid=self.cid, soft=np.int64(self.soft), mu=np.asarray(self.clean.mu, np.float32),
                         P=(self.clean.P if self.clean.P is not None else np.zeros((0,), np.float32)), V=self.V)
                print("gemma photo index: cache written", cache, flush=True)
            except Exception as e:
                print("gemma photo index: cache not written (%s)" % e, flush=True)
        # photos of one object are next to each other in the file: per-object start positions
        self.starts = np.r_[0, np.flatnonzero(self.cid[1:] != self.cid[:-1]) + 1]
        self.obj_ids = self.cid[self.starts]
        g = pd.read_csv(gold, dtype=str, low_memory=False, usecols=["museum_name", "source_key", "artifact_key", "object_number", "title"])
        g["card_id"] = g["museum_name"].str.lower() + ":" + g["source_key"]
        self.meta = g.drop_duplicates("card_id").set_index("card_id")
        self.server = server
        self.enc = None
        if load_encoder:
            # the model server already holds Gemma (eyes included): ask it for the fingerprint instead of loading a second copy here,
            # which does not fit in memory next to it on this laptop. Without the server, the eyes are loaded here as before.
            self.enc = ServerEncoder(server, self.soft) if ServerEncoder.up(server) else None
            if self.enc is None:
                from gemma_vision import VisionEncoder
                self.enc = VisionEncoder(soft_tokens=self.soft)
            else:
                print("gemma photo step: fingerprints from the model server", flush=True)
        self.gate_cache = {}
        self.heads = None                                             # the trained heads of assistant_heads.py (Egyptian check + era / type / site / material); without them the old checks are used
        try:
            sys.path.insert(0, str(HERE))
            from assistant_heads import Heads
            self.heads = Heads.load(str(HERE / "assistant_heads_out"))
            print("assistant heads: loaded (Egyptian check + era / type / site / material)", flush=True)
        except Exception as e:
            print("assistant heads: not used (%s: %s). Run  py -3.14 assistant_heads.py all" % (type(e).__name__, str(e)[:120]), flush=True)
        self.clf = None                                               # the Egyptian check learned on Gemma's fingerprint (train_gemma_gate.py); without it the language model is asked
        cp = Path(index).parent / "gate_clf.json"
        c = json.load(open(cp)) if cp.exists() else {}
        if c.get("use"):                                              # used only when it was measured better than the language model's own question (set by hand, after eval_gate_mix.py)
            self.clf = (np.asarray(c["coef"], np.float32), float(c["intercept"]), float(c["threshold"]))

    # --- the fingerprint of a photo
    def fingerprint(self, im):
        v = self.enc.embed([im])[self.layer]
        return self.clean(v)[0]

    def closest_objects(self, q, k=5):
        S = self.V @ q
        best = np.maximum.reduceat(S, self.starts)                       # per object: its best photo
        top = np.argpartition(-best, k)[:k]
        top = top[np.argsort(-best[top])]
        return [(int(i), float(best[i])) for i in top]

    # --- the Egyptian check, asked of the language model
    def egyptian_fp(self, q, jpeg=None, closeness=None):
        """the learned check on the photo's fingerprint -> (is Egyptian, text), or None when it has not been trained"""
        if self.heads is not None:                                    # the trained final check (assistant_heads.py): head + Gemma's culture word + closeness to the collection
            word = None
            if jpeg is not None and self.heads.g.get("fusion"):
                w_, _t = self.egyptian(jpeg)                                # Gemma's one-word culture answer; None when the model server is not ready (then head + closeness decide)
                word = w_
            yes, sc = self.heads.egyptian(q, word, closeness)
            L = getattr(self.heads, "last", {}) or {}
            wtxt = "word=%s" % ("Egyptian" if word else "NOT Egyptian") if word is not None else "word=not asked"
            return (bool(yes), "final check: head %.2f | %s | closeness %s | score %.2f (Egyptian if >= %.2f)" % (
                L.get("head", float("nan")), wtxt, ("%.2f" % L["closeness"]) if L.get("closeness") is not None else "-", sc, L.get("cutoff", float("nan"))))
        if self.clf is None:
            return None
        w, b, t = self.clf
        s = float(np.asarray(q, np.float32) @ w + b)
        return (s >= t, "classifier score %.2f (cut-off %.2f)" % (s, t))

    def predict_fields(self, q):
        """era / type / site / material guessed by the trained heads: {field: {answer, confidence, top3, sure}}; {} when the heads are not there"""
        if self.heads is None:
            return {}
        try:
            return self.heads.predict(q)
        except Exception as e:
            print("assistant heads: prediction failed (%s)" % e, flush=True)
            return {}

    def egyptian(self, jpeg: bytes):
        md5 = hashlib.md5(jpeg).hexdigest()
        if md5 in self.gate_cache:
            return self.gate_cache[md5]
        body = json.dumps({"messages": [{"role": "user", "content": GATE_PROMPT}], "images": [base64.b64encode(jpeg).decode()], "no_adapter": True}).encode()   # the adapter was trained on record questions: the base model judges the culture of a photo
        try:
            req = urllib.request.Request(self.server, data=body, headers={"Content-Type": "application/json"})
            txt = json.loads(urllib.request.urlopen(req, timeout=180).read().decode()).get("text", "")
            ans = txt.strip().lower().startswith("egypt")      # only the word Egyptian lets a photo through
            res = (ans, txt.strip()[:40])
        except Exception as e:                                          # server not running: the check is off, the photo is passed on
            return (None, f"check off: {type(e).__name__}")            # a failure is NOT remembered: the same photo is checked again next time
        self.gate_cache[md5] = res
        return res

    def analyze(self, photo, **_):
        from PIL import Image
        jpeg = photo if isinstance(photo, (bytes, bytearray)) else photo.read()
        im = Image.open(io.BytesIO(jpeg)).convert("RGB")
        q = self.fingerprint(im)
        near = self.closest_objects(q)
        top1 = near[0][1]
        yes, why = self.egyptian_fp(q, jpeg, top1) or self.egyptian(jpeg)
        nbs = []
        for oi, s in near:
            cid = self.obj_ids[oi]
            museum = cid.split(":", 1)[0]
            m = self.meta.loc[cid] if cid in self.meta.index else None
            nbs.append({"museum": (m["museum_name"] if m is not None else museum.title()), "object_number": (m["object_number"] if m is not None else ""),
                        "title": (m["title"] if m is not None and isinstance(m["title"], str) else ""), "artifact_key": (m["artifact_key"] if m is not None else None),
                        "row": None, "similarity": round(s, 4)})
        exact = self.exact_t is not None and top1 >= self.exact_t
        if exact:
            verdict = {"kind": "exact", "sim": round(top1, 4), "object": nbs[0]}
            nbs = nbs[1:]
        else:
            kind = "unusual" if (self.unusual_below is not None and top1 < self.unusual_below) else "similar"
            verdict = {"kind": kind, "sim": round(top1, 4)}
        if yes is False:                                                # not Egyptian (another culture, or "Other"): no guesses leave this function
            nbs, verdict = [], {"kind": "outside", "sim": round(top1, 4)}
        gate = {"on": yes is not None, "fixed": True, "kind": ("egyptian" if yes else "outside") if yes is not None else None,
                "in_collection": bool(exact), "answer": why}
        preds = {} if (yes is False or exact) else self.predict_fields(q)      # a photo already in the collection shows its record; a non-Egyptian one gets no guesses
        return {"verdict": verdict, "gate": gate, "neighbours": nbs, "predictions": preds}


def fit(index=INDEX, out=CALIB, splits=SPLITS, layer="", clean=""):
    """cut-offs from VALIDATION photos only: 'exact' = the closest other photo is so close that it shows the same object >= 95% of the time"""
    z = np.load(index, allow_pickle=False)
    cid = z["card_id"].astype(str)
    sp = pd.read_csv(splits, dtype=str).set_index("card_id")["split"]
    split = pd.Series(cid).map(sp).fillna("none").values
    layer = layer or "pre"
    clean = clean or "whitened"
    X = z[layer].astype(np.float32)
    C = Cleaner(X[split == "train"], clean)
    V = C(X)
    card = pd.factorize(cid)[0]
    cnt = np.bincount(card)[card]
    q = np.where((split == "validation") & (cnt >= 2))[0]
    rng = np.random.default_rng(7)
    q = rng.choice(q, size=min(5000, len(q)), replace=False)
    sims, hits = [], []
    for s in range(0, len(q), 1000):
        S = V[q[s:s + 1000]] @ V.T
        S[np.arange(len(S)), q[s:s + 1000]] = -9
        j = S.argmax(1)
        sims += list(S[np.arange(len(S)), j])
        hits += list(card[j] == card[q[s:s + 1000]])
    sims, hits = np.array(sims), np.array(hits)
    order = np.argsort(-sims)
    cum = np.cumsum(hits[order]) / (np.arange(len(order)) + 1)
    ok = np.where(cum >= 0.95)[0]
    exact_t = float(sims[order][ok.max()]) if len(ok) else None
    # 'unusual': below the 5th percentile of the closest-photo similarity of validation photos of objects with another photo
    unusual = float(np.percentile(sims, 5))
    cal = {"layer": layer, "clean": clean, "exact_t": exact_t, "unusual_below": unusual, "validation_queries": int(len(q)),
           "same_object_rate_overall": float(hits.mean()), "fitted": time.strftime("%Y-%m-%d %H:%M")}
    Path(out).write_text(json.dumps(cal, indent=1))
    print(json.dumps(cal, indent=1))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--fit", action="store_true")
    ap.add_argument("--layer", default="")
    ap.add_argument("--clean", default="", choices=["", "raw", "centred", "whitened"])
    ap.add_argument("--test", default="")
    a = ap.parse_args()
    if a.fit:
        fit(layer=a.layer, clean=a.clean)
    elif a.test:
        t = time.time()
        A = GemmaAnalyzer()
        r = A.analyze(open(a.test, "rb").read())
        print(json.dumps(r, indent=1, default=str)[:3000], f"\n{time.time() - t:.1f} s")
    else:
        ap.print_help()
