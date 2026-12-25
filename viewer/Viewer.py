#!/usr/bin/env python3
"""
Viewer.py
=========
STEP 8 of the image model - the VIEWER.  A small local web app: drop any photo, see what the model finds.

  photo  ->  Gemma's own vision fingerprint  ->  5 closest objects of the collection
         ->  Egyptian check (Gemma's culture question): does it look like an Egyptian museum piece at all? yes / no (no third answer; on 'no' nothing else is returned).
             When the answer is "no" the viewer holds back its guesses instead of inventing a period for a Greek vase.
         ->  verdict (exact photo / probably the same object / similar objects / unlike the collection)
         ->  the Tutor's explanation (Tutor.py), a Nile map, a timeline of periods

It runs on THIS computer (GPU if PyTorch sees one) and needs no internet once the model files are in the Hugging Face cache.
Nothing you drop is saved: the photo is read into memory, fingerprinted, and forgotten.

Run (PowerShell):
    python Viewer.py
then open  http://127.0.0.1:8765  (it opens by itself).  Stop with Ctrl+C.

The "3D" button: several photos of one object turn in a ring (two photos flip like a coin); a single photo is tilted a little
with a depth map from Depth Anything V2 Small (Apache-2.0, ~100 MB, downloaded the first time it is used - see Depth3D.py).

Needs: the Gemma fingerprint files (D:\\data\\gemma_index\\viewer) and
Tutor.py + Depth3D.py next to this file (or in the folder above it).  No new package: only the standard library,
numpy, pandas, Pillow, torch and transformers that you already have.
"""
import argparse
import hashlib
import importlib.util
import io
import json
import mimetypes
import os
import re
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(HERE, "static")
MAX_UPLOAD = 30 * 1024 * 1024

# same-object rate by closeness of the closest photo. Used only if the Gemma retrieval file (retrieval_gemma_per_query.csv) is not found.  (from, to, share that was the SAME object, number of searches)
SAME_OBJECT_FALLBACK = [(0.0, 0.80, 0.30, 2903), (0.80, 0.85, 0.339, 3807), (0.85, 0.90, 0.478, 6602),
                        (0.90, 0.95, 0.645, 9500), (0.95, 1.01, 0.743, 5095)]
SAMPLE_KEYS = ["6079", "2428", "1551", "3250", "1376", "3827", "4128", "8127"]   # objects used for the "try one" row


# --------------------------------------------------------------------------- the order of the museums everywhere in the viewer: Met, Cleveland, ..., the Louvre LAST
def museum_rank(name):
    """Sort key for museum names: Metropolitan first, Cleveland next, any other museum after them, the Louvre always last
    (it is the newest and the largest part of the collection, so the other museums are listed before it, never after it)."""
    n = str(name).lower()
    return (2 if "louvre" in n else 0 if ("metropolitan" in n or n.strip() == "met") else 1, n)


# --------------------------------------------------------------------------- the Louvre: English title first, the museum's French beside it, photo credits
class LouvreText:
    """English titles (written for this project: data\\louvre_title_en.csv, NOT the museum's own text), the French period text and the photo
    credits of the Louvre. All of it is optional: without the files the viewer shows the museum's own (French) text, as before."""

    def __init__(self, gold, titles_csv, flat_csv, credit_files):
        import csv
        csv.field_size_limit(10 ** 9)
        self.part_en = {}
        if os.path.exists(titles_csv):
            with open(titles_csv, encoding="utf-8-sig", newline="") as f:
                for r in csv.DictReader(f):
                    self.part_en[r["title_part_fr"].strip()] = r["title_part_en"].strip()
        lou = gold[gold["museum"] == "louvre"]
        self.n = int(len(lou))
        self.title_en, self.period_fr, self.type_en, self.type_fr = {}, {}, {}, {}
        for key, t in zip(lou["artifact_key"], lou["title"]):
            e = self.translate(t)
            if e and e.strip().lower() != str(t).strip().lower():            # a title that is the same word in both languages is shown once
                self.title_en[key] = e
        tf = lou["type_fr"] if "type_fr" in lou.columns else pd.Series("", index=lou.index)
        for key, t, f in zip(lou["artifact_key"], lou["type"], tf):          # Tutor.load_gold has put the type into English already (the French is in type_fr);
            if f:                                                            # an older Tutor.py has not: then the viewer's own word list does it (99.9% are covered)
                self.type_en[key], self.type_fr[key] = t, f
                continue
            e = self.translate(t) if t else None
            if e and e.strip().lower() != str(t).strip().lower():
                self.type_en[key], self.type_fr[key] = e, t
        if self.n:
            try:                                                              # the French period text is not among the columns Tutor.load_gold keeps
                pt = pd.read_csv(flat_csv, encoding="utf-8-sig", dtype=str, usecols=["artifact_key", "museum_name", "period_text"])
                pt = pt[pt["museum_name"].fillna("").str.lower() == "louvre"]
                era = dict(zip(lou["artifact_key"], lou["era"]))
                for key, p in zip(pt["artifact_key"], pt["period_text"].fillna("")):
                    p = p.strip()
                    if p and p.lower() != str(era.get(key, "")).strip().lower():
                        self.period_fr[key] = p
            except Exception as ex:
                print("Louvre: the French period text could not be read (%s: %s)" % (type(ex).__name__, ex), flush=True)
        self.credits = self.load_credits(credit_files)

    @staticmethod
    def parts(t):
        return [p.strip() for p in re.split(r"\s*;\s*", str(t or "")) if p.strip()]

    def translate(self, title):
        ps = self.parts(title)
        out = [self.part_en.get(p) for p in ps]
        return None if (not ps or any(o is None for o in out)) else " ; ".join(out)

    @staticmethod
    def load_credits(files):
        """(object_key, view_no) -> credit text, record link, view name. The download log is read as well as the credits file,
        so photos that are already downloaded have their credit while the download is still running."""
        import csv
        by_view, by_obj = {}, {}
        for p in files:
            if not p or not os.path.exists(p):
                continue
            with open(p, encoding="utf-8-sig", newline="") as f:
                for r in csv.DictReader(f):
                    st = r.get("status")
                    if st is not None and st not in ("downloaded", "already_downloaded"):
                        continue
                    ok = (r.get("object_key") or r.get("ark") or "").strip()
                    cr, pl = (r.get("credit") or "").strip(), (r.get("permalink") or "").strip()
                    if not ok or not (cr or pl):
                        continue
                    try:
                        vn = int(float(r.get("view_no") or 0))
                    except ValueError:
                        vn = 0
                    rec = dict(credit=cr, permalink=pl, view_label=(r.get("view_type") or "").strip())
                    by_view[(ok, vn)] = rec
                    by_obj.setdefault(ok, rec)
        return by_view, by_obj

    def credit(self, object_key, view_no):
        by_view, by_obj = self.credits
        try:
            vn = int(float(view_no))
        except (TypeError, ValueError):
            vn = 0
        return by_view.get((str(object_key), vn)) or by_obj.get(str(object_key))

    def extra(self, key):
        return dict(title=self.title_en.get(key), period_fr=self.period_fr.get(key), type=self.type_en.get(key), type_fr=self.type_fr.get(key))


def find_file(name):
    for d in (HERE, os.path.dirname(HERE)):
        p = os.path.join(d, name)
        if os.path.exists(p):
            return p
    raise SystemExit("Cannot find %s next to Viewer.py or in the folder above it." % name)


def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def l2(a):
    a = np.asarray(a, dtype=np.float32)
    if a.ndim == 1:
        return a / max(float(np.linalg.norm(a)), 1e-12)
    return a / np.maximum(np.linalg.norm(a, axis=1, keepdims=True), 1e-12)


def fmt_n(n):
    try:
        return "{:,}".format(int(n))
    except Exception:
        return "many"


def clean(v):
    """Make a value JSON-safe (numpy numbers, NaN)."""
    if isinstance(v, (np.floating, float)):
        return None if np.isnan(v) else float(v)
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, dict):
        return {k: clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [clean(x) for x in v]
    return v


# --------------------------------------------------------------------------- the engine: collection + model
RERANK = True             # False: the five closest objects are simply the five closest fingerprints
RERANK_MIN_CONF = 0.60    # a head that is less sure than this does not move the closest objects (a wrong guess would pull in wrong objects)
RERANK_WEIGHT = 0.10      # similarity points an object gains for agreeing with the heads' type / material (times the head's confidence)
NEAR_SAME = 0.97          # fingerprint similarity from which a dropped photo counts as the same photo as one in the collection (a first value, not yet measured; the viewer prints the real similarity of every photo)


class Engine:
    def __init__(self, a):
        t0 = time.time()
        self.a = a
        self.T = load_module(find_file("Tutor.py"), "TutorModule")
        self.gem = True                                                        # the photo step is Gemma's alone
        emb = a.emb
        print("loading Gold ...", flush=True)
        self.gold = self.T.load_gold(a.flat)
        cpath = os.path.join(a.out, "tutor_calibration.json")
        if not os.path.exists(cpath):
            raise SystemExit("tutor_calibration.json not found in %s - run Tutor.py --calibrate first." % a.out)
        self.calib = json.load(open(cpath, encoding="utf-8"))
        self.eras = self.T.eras_table(self.gold)

        print("loading fingerprints ...", flush=True)
        base = os.path.splitext(emb)[0]
        self.meta = pd.read_csv(os.path.join(os.path.dirname(emb), "gemma_fp_index.csv"), encoding="utf-8-sig", dtype={"object_key": str, "md5": str})
        z = np.load(emb)
        self.E = z["fp"].astype(np.float32)                                    # one row per photo
        obj = (self.meta["museum"].astype(str) + "|" + self.meta["object_key"].astype(str)).values
        md5 = self.meta["md5"].fillna("").astype(str).values
        ok = (self.meta["ok"].astype(int).values == 1) & (md5 != "")
        shared = pd.Series(md5).map(pd.Series(obj).groupby(md5).nunique()).values > 1
        self.valid = ok & ~shared                                              # usable photos (same rule as step 3)
        idx = np.where(self.valid)[0]
        codes, names = pd.factorize(pd.Series(obj[idx]))
        self.Osum = np.zeros((len(names), self.E.shape[1]), np.float32)
        np.add.at(self.Osum, codes, self.E[idx])
        self.O = l2(self.Osum)                                                 # one fingerprint per object
        self.cnt = np.bincount(codes)
        self.obj_names = np.asarray(names, dtype=object)                       # 'museum|object_key' of each object row
        self.load_rerank_labels()
        self.head = None                                                       # no separate trained photo head: the answers come from the five closest objects
        t = pd.DataFrame({"obj": np.asarray(names, dtype=object)})
        t[["museum", "object_key"]] = t["obj"].str.split("|", n=1, expand=True)
        t = t.merge(self.gold[["museum", "source_key", "artifact_key"]], left_on=["museum", "object_key"],
                    right_on=["museum", "source_key"], how="left")
        self.keys = t["artifact_key"].values                                   # artifact_key of each object row
        self.obj_museum = t["museum"].astype(str).str.lower().values           # museum of each object row
        self.obj_of_key = {k: i for i, k in enumerate(self.keys)}
        self.photos_of = {}                                                    # artifact_key -> photo rows (readable ones)
        okrows = np.where((self.meta["ok"].astype(int).values == 1))[0]
        row_obj = pd.Series(obj)
        key_by_obj = dict(zip(t["obj"], t["artifact_key"]))
        for r in okrows:
            self.photos_of.setdefault(key_by_obj.get(obj[r]), []).append(int(r))
        self.row_of_md5 = {md5[r]: int(r) for r in np.where(self.valid)[0]}
        self.row_key = {int(r): key_by_obj.get(obj[r]) for r in range(len(obj))}
        self.gold_i = self.gold.set_index("artifact_key")
        self.lou = LouvreText(self.gold, os.path.join(HERE, "data", "louvre_title_en.csv"), a.flat,
                              [getattr(a, "credits", "") or os.path.join(a.root, "louvre_photos", "louvre_image_credits.csv"),
                               os.path.join(a.root, "louvre_photos", "louvre_photo_log.csv")])
        if self.lou.n:
            print("Louvre text: %d objects in Gold, %d English titles, %d French periods, credits for %d photos"
                  % (self.lou.n, len(self.lou.title_en), len(self.lou.period_fr), len(self.lou.credits[0])), flush=True)

        nnp = os.path.join(a.out, "object_neighbors_top5.csv")
        if os.path.exists(nnp):
            r1 = pd.read_csv(nnp, encoding="utf-8-sig")
            r1 = r1[r1["rank"] == 1]["similarity"].values
        else:
            s = self.O[np.random.default_rng(0).choice(len(self.O), 1500, replace=False)] @ self.O.T
            s[np.arange(len(s)), :] = np.where(s > 0.9999, -1, s)
            r1 = s.max(1)
        self.unusual_below = float(np.percentile(r1, 1))                       # below this: unlike the collection
        self.same_bins = self.same_object_table(emb)
        self.samples = self.pick_samples()

        self.lock = threading.Lock()
        self.model = None
        self.device = "mock"
        self.gate, self.gate_why_off = None, "the Egyptian check is Gemma's (culture question)"
        self.gate_groups, self.gate_abl = [], []
        self.gate_mask = None
        if not a.mock:
            import torch
            self.torch = torch
            self.device = "cuda" if torch.cuda.is_available() else "cpu"
            self.model = None
            print("photo models: Gemma only", flush=True)
            self.gpu = torch.cuda.get_device_name(0) if self.device == "cuda" else "CPU"
        else:
            self.gpu = "mock (no model)"
        self.depth = load_module(find_file("Depth3D.py"), "Depth3DModule").DepthMaker(device=self.device, mock=a.mock)
        self.thumbs, self.n_requests = {}, 0
        self.emb_cache = {}                                                    # md5 -> (fingerprint, width, height) of photos dropped in this session
        self.cand_rows = idx[self.cnt[codes] >= 2]                             # photos of objects with 2+ photos: used by the challenge
        self.vno = self.meta["view_no"].fillna(0).astype(int).values
        self.atlas_pos, self.atlas_lock = None, threading.Lock()
        self.build_catalog()
        self.build_pair_tables()
        print("ready: %d objects, %d photos (%.0f s)" % (len(self.O), len(self.E), time.time() - t0), flush=True)

    # ---- calibration of "same object" by closeness
    def load_rerank_labels(self):
        """object type / material of every object (labels.csv of assistant_heads.py): used only to put the closest objects that agree with the heads' answer first"""
        self.obj_lab = {}
        for p in (os.path.join(HERE, "..", "assistant", "assistant_heads_out", "labels.csv"), r"D:\gold_app\assistant\assistant_heads_out\labels.csv"):
            if os.path.exists(p):
                try:
                    j = pd.read_csv(p, dtype=str).drop_duplicates("obj")
                    self.obj_lab = {str(o).lower(): (t if isinstance(t, str) else None, m if isinstance(m, str) else None) for o, t, m in zip(j["obj"], j["type"], j["material"])}
                    hit = sum(1 for n_ in self.obj_names if str(n_).lower() in self.obj_lab)
                    print("closest objects: re-ranked by the heads' type and material (%d of %d objects labelled)" % (hit, len(self.obj_names)), flush=True)
                except Exception as e:
                    print("closest objects: labels not read (%s), plain ranking" % e, flush=True)
                return
        print("closest objects: labels.csv not found, plain ranking", flush=True)

    def nearest5(self, S, P_):
        """the five closest objects. The 40 closest by fingerprint are re-ordered: an object whose type / material is the one the heads answered moves up, in proportion to the head's confidence. The similarity shown stays the real one."""
        plain = np.argpartition(-S, 5)[:5]
        plain = plain[np.argsort(-S[plain])]
        try:
            if not RERANK or not self.obj_lab or not P_:
                return plain
            cand = np.argpartition(-S, 40)[:40]
            bonus = np.zeros(len(cand), np.float32)
            for f, k in (("type", 0), ("material", 1)):
                p_ = P_.get(f)
                if not p_ or float(p_["confidence"]) < RERANK_MIN_CONF:
                    continue
                for n, i in enumerate(cand):
                    lab = self.obj_lab.get(str(self.obj_names[i]).lower())
                    if lab and lab[k] == p_["answer"]:
                        bonus[n] += RERANK_WEIGHT * float(p_["confidence"])
            sc = S[cand] + bonus
            sc[~np.isfinite(S[cand])] = -np.inf
            return cand[np.argsort(-sc)[:5]]
        except Exception as e:
            print("closest objects: re-ranking failed (%s), plain ranking" % e, flush=True)
            return plain

    def same_object_table(self, emb):
        p = os.path.join(os.path.dirname(emb), "retrieval_gemma_per_query.csv")
        edges = [0.0, 0.80, 0.85, 0.90, 0.95, 1.01]
        if os.path.exists(p):
            q = pd.read_csv(p, encoding="utf-8-sig")
            edges = [-9.0] + [float(x) for x in np.quantile(q["top1_sim"], [.2, .4, .6, .8])] + [9.0]      # Gemma's closeness has its own scale: five bands with the same number of photos in each
            out = []
            for lo, hi in zip(edges[:-1], edges[1:]):
                m = (q["top1_sim"] >= lo) & (q["top1_sim"] < hi)
                out.append((lo, hi, float(q.loc[m, "correct_at_1"].mean()), int(m.sum())))
            return out
        return SAME_OBJECT_FALLBACK

    def pick_samples(self):
        """Photos used for the 'try one' row: an extra view of a few objects (its own photo is left out of the search)."""
        out = []
        for key in SAMPLE_KEYS:
            rows = [r for r in self.photos_of.get(key, []) if self.valid[r]]
            if len(rows) >= 3 and key in self.gold_i.index:
                r = rows[1]
                out.append(dict(row=int(r), artifact_key=key, title=self.gold_i.loc[key, "title"], period=self.gold_i.loc[key, "era"]))
        return out

    # ---- embedding of a photo
    def embed(self, data, md5):
        if self.a.mock:                                                        # only for testing the interface without a model
            seed = int(md5[:8], 16)
            v = np.random.default_rng(seed).normal(size=self.E.shape[1]).astype(np.float32)
            j = seed % len(self.O)
            return l2(l2(self.O[j]) * 0.9 + l2(v) * 0.45), 800, 600
        if True:                                                               # Gemma's own vision tower: the same fingerprint as the index
            from PIL import Image
            im = Image.open(io.BytesIO(data)).convert("RGB")
            if Handler.gemma is None:                                          # it did not start with the Viewer: try once more now (memory may be free), and say the real reason if it fails again
                try:
                    import gemma_analyze
                    Handler.gemma = gemma_analyze.GemmaAnalyzer()
                    print("gemma photo step: ready (started on the first photo)", flush=True)
                except Exception as ex:
                    Handler.gemma_why = "%s: %s" % (type(ex).__name__, str(ex)[:300])
                    print("Gemma could not start: " + Handler.gemma_why, flush=True)
                    raise RuntimeError("Gemma could not start - " + Handler.gemma_why)
            with self.lock:
                v = Handler.gemma.fingerprint(im)
            return l2(np.asarray(v, np.float32)), im.size[0], im.size[1]
    @staticmethod
    def quality(data):
        """Photos too small, too flat or too elongated to be judged. Returned as a list of {code, text}."""
        out = []
        try:
            from PIL import Image, ImageOps, ImageStat
            im = ImageOps.exif_transpose(Image.open(io.BytesIO(data)))
            w, h = im.size
            if min(w, h) < 120:
                out.append(dict(code="small", text="The photo is very small (%d \u00d7 %d pixels): there is too little detail to judge it." % (w, h)))
            if max(w, h) > 4 * max(1, min(w, h)):
                out.append(dict(code="shape", text="The photo is a very long strip (%d \u00d7 %d pixels); the viewer was trained on ordinary museum photos." % (w, h)))
            g = im.convert("L")
            g.thumbnail((128, 128))
            if ImageStat.Stat(g).stddev[0] < 8:
                out.append(dict(code="flat", text="The picture is almost one flat colour: there is nothing to look at."))
        except Exception:
            pass
        return out

    # ---- the Egyptian check: Gemma's culture question, applied in analyze()
    def gate_result(self, items, verdict_kind, n_in=0, seed=0):
        return dict(on=False, why=self.gate_why_off)

    # ---- analysis
    def same_object_rate(self, sim):
        for lo, hi, rate, n in self.same_bins:
            if lo <= sim < hi:
                return rate, n, lo
        return self.same_bins[-1][2], self.same_bins[-1][3], self.same_bins[-1][0]

    def embed_cached(self, data):
        """Fingerprint of a dropped photo; kept for this session so a photo is never embedded twice."""
        md5 = hashlib.md5(data).hexdigest()
        row = self.row_of_md5.get(md5)
        if row is not None:                                                    # the very same file is in the collection
            return md5, self.E[row], int(self.meta.loc[row, "width"]), int(self.meta.loc[row, "height"]), row
        if md5 not in self.emb_cache:
            if len(self.emb_cache) > 300:
                old = next(iter(self.emb_cache))
                self.emb_cache.pop(old)
            self.emb_cache[md5] = self.embed(data, md5)
        if self.gem:                                                           # the same photo saved again (other bytes, same picture) is still that collection photo
            q0 = self.emb_cache[md5][0]
            sims = self.E @ q0
            j = int(np.argmax(sims))
            print("  closest collection photo: similarity %.3f (treated as the same photo from %.2f)" % (float(sims[j]), NEAR_SAME), flush=True)
            if float(sims[j]) >= NEAR_SAME:
                return md5, self.E[j], int(self.meta.loc[j, "width"]), int(self.meta.loc[j, "height"]), j
        q, w, h = self.emb_cache[md5]
        return md5, q, w, h, None

    def vec_of(self, ref):
        """Fingerprint of a photo named by {"md5": ...} (dropped earlier) or {"row": N} (a collection photo)."""
        if ref.get("row") is not None:
            r = int(ref["row"])
            return self.E[r], int(self.meta.loc[r, "width"]), int(self.meta.loc[r, "height"]), r
        m = ref["md5"]
        if m in self.row_of_md5:
            r = self.row_of_md5[m]
            return self.E[r], int(self.meta.loc[r, "width"]), int(self.meta.loc[r, "height"]), r
        if m not in self.emb_cache:
            raise KeyError("This photo is no longer held by the viewer - drop it again.")
        q, w, h = self.emb_cache[m]
        return q, w, h, None

    def analyze(self, data=None, sample_row=None, md5s=None, force=False):
        t0 = time.time()
        own_obj, own_photo = None, None
        g_items, g_in, g_seed = [], 0, 0                                       # photos already in the collection
        if sample_row is not None:                                             # a collection photo, its own file is left out
            row = int(sample_row)
            q, w, h = self.E[row], int(self.meta.loc[row, "width"]), int(self.meta.loc[row, "height"])
            own_photo, md5 = row, self.meta.loc[row, "md5"]
        elif md5s:                                                             # several photos of one object: one fingerprint
            vs = [self.vec_of({"md5": m}) for m in md5s]
            for m, v in zip(md5s, vs):
                if v[3] is not None:
                    g_in += 1
            q = l2(np.mean([v[0] for v in vs], axis=0))
            w, h, row = vs[0][1], vs[0][2], None
            md5 = hashlib.md5("".join(md5s).encode()).hexdigest()
        else:
            md5, q, w, h, row = self.embed_cached(data)
            if row is not None:
                g_in = 1                                                       # the very same file is in the collection
        if sample_row is not None:
            g_in = 1
        g_seed = int(hashlib.md5((str(md5)).encode()).hexdigest()[:8], 16)
        exact_key = self.row_key.get(row) if (row is not None and sample_row is None) else None
        S = self.O @ q
        own_key = self.row_key.get(own_photo) if own_photo is not None else exact_key
        if own_key is not None and own_key in self.obj_of_key:
            oi = self.obj_of_key[own_key]
            if own_photo is not None and self.cnt[oi] > 1:                     # leave this one photo out of its object
                S[oi] = float(l2(self.Osum[oi] - self.E[own_photo]) @ q)
            elif own_photo is not None:
                S[oi] = -np.inf                                                # its only photo: the object cannot be its own answer
            elif exact_key is not None:
                S[oi] = -np.inf                                                # exact photo: the object itself is shown apart
        P_ = Handler.gemma.predict_fields(q) if (Handler.gemma is not None and exact_key is None) else {}
        top = self.nearest5(S, P_)
        rows = pd.DataFrame({"neighbor_artifact_key": [self.keys[i] for i in top], "similarity": [float(S[i]) for i in top]})
        res, text = self.T.explain(self.gold, rows, self.calib, truth=None, n_collection=len(self.O))
        if Handler.gemma is not None and exact_key is None:                    # the trained heads (assistant_heads.py) answer era / type / material / findspot from the photo; the percentage is measured on lots never seen
            for f_ui, f_h in (("era", "era"), ("type", "type"), ("medium", "material"), ("site", "site")):
                p_ = P_.get(f_h)
                if p_:
                    res["guesses"][f_ui] = dict(value=p_["answer"], p=p_["confidence"], top=[dict(value=a_, p=b_) for a_, b_ in p_["top3"]], source="model",
                                                measured_accuracy=p_["measured_accuracy"], confidence="trained head")

        top1 = float(np.max(S))                                                 # the real closest similarity (re-ranking does not change it)
        if exact_key is not None:
            verdict = dict(kind="exact", sim=1.0)
        else:
            rate, n, lo = self.same_object_rate(top1)
            kind = "unusual" if top1 < self.unusual_below else "strong" if top1 >= 0.95 else "good" if top1 >= 0.90 else "similar"
            verdict = dict(kind=kind, sim=top1, same_object_rate=rate, n=n, band_from=lo, unusual_below=self.unusual_below)
        gate = self.gate_result(g_items, verdict["kind"], n_in=g_in, seed=g_seed)
        if Handler.gemma is not None and data is not None:                  # the Egyptian check of the Identify screen is Gemma's culture question
            r_ = Handler.gemma.egyptian_fp(q, data, top1 if (exact_key is None and sample_row is None) else 1.0)                                  # the learned check (train_gemma_gate.py) when it exists, else the language model's question
            yes_, why_ = r_ if r_ is not None else Handler.gemma.egyptian(data)
            if yes_ is not None:
                gate = dict(gate or {})
                gate.update(on=True, kind=("egyptian" if yes_ else "outside"), in_collection=(exact_key is not None), answer=why_, fixed=True, reasons=[], quality=[], p=None)
            else:                                                              # the check did not run (model server not ready): say so, do not let the photo look checked
                gate = dict(gate or {})
                gate.update(on=False, why="THE EGYPTIAN CHECK DID NOT RUN (%s). The model server is not ready: wait for 'warm-up done' and send the photo again." % why_, answer=why_)
                print("Egyptian check did not run:", why_, flush=True)
        if exact_key is not None:
            verdict["object"] = self.card(exact_key, row, 1.0)
        if sample_row is not None and verdict["kind"] != "exact":
            verdict["demo"] = True
        nbs = []
        for n_, i in zip(res["neighbours"], top):
            key = self.keys[i]
            mine = [r for r in self.photos_of.get(key, []) if self.valid[r] and r != own_photo]
            best = mine[int(np.argmax(self.E[mine] @ q))] if mine else None
            c = self.card(key, best, float(S[i]))
            c.update({k: n_[k] for k in ("type", "medium", "source_url") if not (k == "type" and c.get("type_fr"))})   # a Louvre object keeps its English type
            nbs.append(c)
        pts = {}
        for nb in nbs:
            if nb["latitude"] is not None and nb["longitude"] is not None and nb["findspot"]:
                d = pts.setdefault(nb["findspot"], dict(name=nb["findspot"], lat=nb["latitude"], lon=nb["longitude"], count=0))
                d["count"] += 1
        head = None
        out = dict(verdict=verdict, gate=gate, head=head, atlas=self.where_on_atlas(top, S), fp=[round(float(x), 3) for x in q[:self.E.shape[1] // 2:8]], guesses=res["guesses"], neighbours=nbs, about_period=res.get("about_period"),
                   why=res["why"], limits=res["limits"], text=text, eras=self.eras,
                   neighbour_periods=[n_["period"] for n_ in res["neighbours"]], sites=list(pts.values()),
                   photo=dict(width=w, height=h, md5=md5, own_row=own_photo, exact_row=row if exact_key else None),
                   ms=int((time.time() - t0) * 1000))
        if gate.get("on") and gate.get("kind") == "outside" and force and not gate.get("in_collection"):
            # the person pressed "Analyse it anyway": the answers are kept, and the screen says plainly that the check said no
            gate["was"] = gate["kind"]
            gate["kind"] = "forced"
        elif gate.get("on") and gate.get("kind") == "outside" and not gate.get("in_collection"):
            # not an Egyptian museum piece: no period, material, findspot, neighbours or map leave the server for it
            out.update(head=None, guesses={}, neighbours=[], about_period=None, why=[], limits=[], text="", neighbour_periods=[], sites=[], atlas=None)
        self.n_requests += 1
        return clean(out)

    def views_of(self, key):
        """The usable photos of one object, in the museum's view order."""
        rows = [r for r in self.photos_of.get(key, []) if self.valid[r]]
        return sorted(rows, key=lambda r: int(self.vno[r]))

    def card(self, key, photo_row, sim):
        g = self.gold_i.loc[key]
        views = self.views_of(key)
        lat = pd.to_numeric(g["latitude"], errors="coerce")
        lon = pd.to_numeric(g["longitude"], errors="coerce")
        c = dict(artifact_key=key, museum=g["museum_name"], object_number=g["object_number"], title=g["title"],
                 period=g["era"], findspot=g["site"], similarity=round(float(sim), 4), photo_row=photo_row,
                 n_photos=len(views), photos=views[:12], latitude=None if pd.isna(lat) else float(lat),
                 longitude=None if pd.isna(lon) else float(lon), source_url=g["source_url"], type=g["type"], medium=g["medium"])
        return self.louvre_fields(c, key, photo_row if photo_row is not None else (views[0] if views else None))

    def louvre_fields(self, c, key, row=None, types=True):
        """Louvre objects: the English title is the title, the museum's own French title and period go beside it (title_fr, period_fr),
        and the credit and record link of the photo that is shown (row) are added. Other museums are returned unchanged."""
        if not self.lou.n or str(c.get("museum", "")).lower() != "louvre":
            return c
        x = self.lou.extra(key)
        if x.get("title"):
            c["title_fr"], c["title"] = c["title"], x["title"]
        if x.get("period_fr"):
            c["period_fr"] = x["period_fr"]
        if types and x.get("type") and c.get("type"):
            c["type_fr"], c["type"] = x["type_fr"], x["type"]
        c["louvre"] = True
        if row is not None:
            cr = self.lou.credit(self.meta.loc[int(row), "object_key"], self.meta.loc[int(row), "view_no"])
            if cr:
                c["credit"], c["permalink"] = cr["credit"], cr["permalink"]
        return c

    def photo_info(self, r):
        p = dict(row=r, kind=str(self.meta.loc[r, "kind"]), view=int(self.meta.loc[r, "view_no"]))
        if self.lou.n and str(self.meta.loc[r, "museum"]).lower() == "louvre":
            cr = self.lou.credit(self.meta.loc[r, "object_key"], self.meta.loc[r, "view_no"])
            if cr:
                p.update(credit=cr["credit"], permalink=cr["permalink"], view_label=cr["view_label"])
        return p

    def record(self, key):
        if key not in self.gold_i.index:
            return None
        c = self.card(key, None, 0)
        c["photos"] = [self.photo_info(r) for r in self.views_of(key)]
        return clean(c)

    # ---- the collection as a list (the Collection screen)
    LOOK_MAX = 240
    FACETS = (("museum", "museum_name"), ("era", "era"), ("type", "type"), ("medium", "medium"), ("site", "site"))

    def build_catalog(self):
        cols = ["title", "era", "museum_name", "type", "medium", "site", "object_number"]
        keys = [k for k in self.keys if k is not None and k in self.gold_i.index]
        d = self.gold_i.loc[keys, cols].copy()
        d.insert(0, "key", keys)
        for c in cols:
            d[c] = d[c].fillna("").astype(str).str.replace(r"[\r\n]+", " ", regex=True).str.strip()
        d["era"] = d["era"].where(d["era"] != "", "Not recorded")
        te = d["key"].map(self.lou.title_en).fillna("")                        # Louvre: English title first, the museum's French title beside it
        d["title_fr"] = np.where(te != "", d["title"], "")
        d["title"] = np.where(te != "", te, d["title"])
        d["period_fr"] = d["key"].map(self.lou.period_fr).fillna("")
        tt = d["key"].map(self.lou.type_en).fillna("")
        d["type_fr"] = d["key"].map(self.lou.type_fr).fillna("")
        d["type"] = np.where(tt != "", tt, d["type"])
        views = [self.views_of(k) for k in keys]
        d["n_photos"] = [len(v) for v in views]
        d["row0"] = [v[0] if v else -1 for v in views]
        d = d[d["row0"] >= 0].reset_index(drop=True)
        self.cat = d
        self.cat_obj = np.array([self.obj_of_key.get(k, 0) for k in d["key"]], dtype=np.int64)     # row of this catalogue entry in the object fingerprints
        self.cat_text = (d["title"] + " " + d["title_fr"] + " " + d["period_fr"] + " " + d["type"] + " " + d["type_fr"] + " " + d["medium"] + " " + d["site"] + " " + d["era"] + " " +
                         d["object_number"] + " " + d["museum_name"]).str.lower()
        self.era_order = {e["name"]: i for i, e in enumerate(self.eras)}
        self.era_order["Not recorded"] = len(self.era_order)
        self.cat_era_i = d["era"].map(self.era_order).fillna(len(self.era_order)).astype(int).values
        self.cat_title_l = d["title"].str.lower().values

    def catalog_items(self, pairs, limit=24):
        """the Ask screen's list answers: (museum, object number) pairs -> catalog items with a photo, in the order given (objects without a photo are skipped)"""
        if getattr(self, "_cat_by_num", None) is None:
            d = self.cat
            self._cat_by_num = {}
            for i, (m, n) in enumerate(zip(d["museum_name"].values, d["object_number"].values)):
                self._cat_by_num.setdefault((str(m).strip().lower(), str(n).strip().lower()), i)
        out = []
        for m, n in pairs:
            i = self._cat_by_num.get((str(m).strip().lower(), str(n).strip().lower()))
            if i is None:
                continue
            r = self.cat.iloc[int(i)]
            out.append(dict(key=r["key"], title=r["title"], museum=r["museum_name"], object_number=r["object_number"], period=r["era"], row=int(r["row0"])))
            if len(out) >= limit:
                break
        return out

    def collection(self, q):
        d, n = self.cat, len(self.cat)
        masks = {}
        for f, col in self.FACETS:
            v = q.get(f, "")
            masks[f] = (d[col].values == v) if v else np.ones(n, bool)
        text = np.ones(n, bool)
        for wd in q.get("q", "").lower().split():
            text &= self.cat_text.str.contains(wd, regex=False).values
        keep = text.copy()
        for m in masks.values():
            keep &= m
        idx = np.where(keep)[0]
        sort = q.get("sort", "oldest")
        look = q.get("look", "").strip()
        scores = None
        if sort == "title":
            idx = idx[np.argsort(self.cat_title_l[idx], kind="stable")]
        elif sort == "photos":
            idx = idx[np.lexsort((self.cat_title_l[idx], -d["n_photos"].values[idx]))]
        else:
            idx = idx[np.lexsort((self.cat_title_l[idx], self.cat_era_i[idx]))]
        size = max(12, min(int(q.get("size", 48)), 96))
        pages = max(1, -(-len(idx) // size))
        page = max(0, min(int(q.get("page", 0)), pages - 1))
        items = []
        for i in idx[page * size:(page + 1) * size]:
            r = d.iloc[int(i)]
            it = dict(key=r["key"], title=r["title"], period=r["era"], museum=r["museum_name"], type=r["type"], medium=r["medium"],
                      findspot=r["site"], object_number=r["object_number"], n_photos=int(r["n_photos"]), row=int(r["row0"]))
            if self.lou.n and r["museum_name"].lower() == "louvre":
                it["louvre"] = True
                if r["title_fr"]:
                    it["title_fr"] = r["title_fr"]
                if r["period_fr"]:
                    it["period_fr"] = r["period_fr"]
                if r["type_fr"]:
                    it["type_fr"] = r["type_fr"]
                cr = self.lou.credit(self.meta.loc[int(r["row0"]), "object_key"], self.meta.loc[int(r["row0"]), "view_no"])
                if cr:
                    it["credit"], it["permalink"] = cr["credit"], cr["permalink"]
            if scores is not None:
                it["match"] = round(float(scores[int(i)]), 3)
            items.append(it)
        facets = {}
        for f, col in self.FACETS:
            other = text.copy()
            for g, m in masks.items():
                if g != f:
                    other &= m
            vc = pd.Series(d[col].values[other]).value_counts()
            vc = vc[vc.index != ""]
            pairs = [[k, int(c)] for k, c in vc.head(80 if f == "era" else 40).items()]
            if q.get(f) and q[f] not in [p[0] for p in pairs]:
                pairs.append([q[f], int(vc.get(q[f], 0))])
            if f == "era":
                pairs.sort(key=lambda p: self.era_order.get(p[0], 99))
            elif f == "museum":
                pairs.sort(key=lambda p: museum_rank(p[0]))                  # Met, Cleveland, then the Louvre last (not by size)
            facets[f] = pairs
        return dict(total=int(len(idx)), page=page, pages=pages, size=size, items=items, facets=facets)

    # ---- the atlas: every object as a point, near the objects that look like it (the Atlas screen)
    def load_atlas(self):
        with self.atlas_lock:
            if self.atlas_pos is not None:
                return self.atlas_pos
            pos, src = {}, "PCA"
            for p in (os.path.join(HERE, "data", "atlas.npz"), os.path.join(self.a.out, "atlas.npz")):
                if os.path.exists(p):
                    z = np.load(p, allow_pickle=False)
                    pos = {str(k): (float(x), float(y)) for k, (x, y) in zip(z["keys"], z["xy"])}
                    src = "t-SNE"
                    break
            have = sum(1 for k in self.keys if k is not None and str(k) in pos)
            if have < 0.95 * sum(1 for k in self.keys if k is not None):       # missing or from other data: a simpler map
                mu = self.O.mean(0, dtype=np.float64)                          # chunked: a whole-matrix copy (263 MB) is what ran the laptop out of memory
                C = np.zeros((self.O.shape[1],) * 2, np.float64)
                for i in range(0, len(self.O), 4000):
                    Xc = self.O[i:i + 4000] - mu
                    C += Xc.T @ Xc
                w, v = np.linalg.eigh(C)
                v2 = v[:, -2:][:, ::-1].astype(np.float32)
                Y = np.concatenate([(self.O[i:i + 4000] - mu.astype(np.float32)) @ v2 for i in range(0, len(self.O), 4000)])
                Y = Y / Y.std(0)
                pos = {str(k): (float(a), float(b)) for k, (a, b) in zip(self.keys, Y) if k is not None}
                src = "PCA"
            self.atlas_src, self.atlas_pos = src, pos
        return self.atlas_pos

    def where_on_atlas(self, top, S):
        """Where a photo lands on the map: between its closest objects, nearer the closer ones."""
        pos = self.load_atlas()
        pts = [(str(self.keys[i]), float(S[i])) for i in top if self.keys[i] is not None and str(self.keys[i]) in pos]
        if not pts:
            return None
        sims = np.array([p[1] for p in pts])
        w = np.exp((sims - sims.max()) * 25)
        w /= w.sum()
        xy = sum(wi * np.array(pos[k]) for wi, (k, _) in zip(w, pts))
        return dict(x=round(float(xy[0]), 4), y=round(float(xy[1]), 4),
                    near=[dict(key=k, x=round(pos[k][0], 4), y=round(pos[k][1], 4), sim=round(sv, 4)) for k, sv in pts])

    def atlas(self):
        if getattr(self, "_atlas_json", None):
            return self._atlas_json
        pos = self.load_atlas()
        d = self.cat[self.cat["key"].map(lambda k: str(k) in pos)]
        xy = np.array([pos[str(k)] for k in d["key"]])
        eras = [e["name"] for e in self.eras] + ["Not recorded"]
        e_idx = d["era"].map({n: i for i, n in enumerate(eras)}).fillna(len(eras) - 1).astype(int).values
        types = [t for t in d["type"].value_counts().index if t][:14]
        t_idx = d["type"].map({n: i for i, n in enumerate(types)}).fillna(len(types)).astype(int).values
        museums = sorted(d["museum_name"].unique(), key=museum_rank)       # the legend lists the Louvre last
        m_idx = d["museum_name"].map({n: i for i, n in enumerate(museums)}).astype(int).values
        cnt_e = np.bincount(e_idx, minlength=len(eras))
        self._atlas_json = clean(dict(
            source=self.atlas_src, n=int(len(d)), x=[round(float(v), 3) for v in xy[:, 0]], y=[round(float(v), 3) for v in xy[:, 1]],
            k=list(d["key"]), t=list(d["title"]), e=e_idx.tolist(), m=m_idx.tolist(), ty=t_idx.tolist(), r=d["row0"].astype(int).tolist(),
            eras=[dict(name=n, n=int(c)) for n, c in zip(eras, cnt_e) if c > 0 or n != "Not recorded"],
            museums=museums, types=types + ["Other"]))
        return self._atlas_json

    # ---- how close two photos are, against what is typical for the same object and for different ones
    def pair_sims(self, a, b):
        out = []
        for i in range(0, len(a), 2000):
            out.append(np.einsum("ij,ij->i", self.E[a[i:i + 2000]], self.E[b[i:i + 2000]]))
        return np.concatenate(out) if out else np.zeros(0)

    def build_pair_tables(self):
        rng = np.random.default_rng(1)
        idx = np.where(self.valid)[0]
        a, b = rng.choice(idx, 30000), rng.choice(idx, 30000)
        diff = np.array([self.row_key.get(int(x)) != self.row_key.get(int(y)) for x, y in zip(a, b)])
        self.diff_pairs = np.sort(self.pair_sims(a[diff], b[diff]))
        groups = {}
        for r in self.cand_rows:
            groups.setdefault(self.row_key.get(int(r)), []).append(int(r))
        gl = [v for v in groups.values() if len(v) >= 2]
        pa, pb = [], []
        for _ in range(20000):
            v = gl[int(rng.integers(len(gl)))]
            i, j = rng.choice(len(v), 2, replace=False)
            pa.append(v[i]); pb.append(v[j])
        self.same_pairs = np.sort(self.pair_sims(np.array(pa), np.array(pb)))

    def compare(self, ra, rb):
        qa, wa, ha, rowa = self.vec_of(ra)
        qb, wb, hb, rowb = self.vec_of(rb)
        sim = float(qa @ qb)
        rate, n, lo = self.same_object_rate(sim)
        same_obj = rowa is not None and rowb is not None and self.row_key.get(rowa) == self.row_key.get(rowb)
        return clean(dict(sim=sim, same_object_rate=rate, n=n, band_from=lo, same_object=bool(same_obj),
                          exact=bool(rowa is not None and rowa == rowb),
                          at_or_below_same=float(np.searchsorted(self.same_pairs, sim, side="right") / len(self.same_pairs)),
                          at_or_below_diff=float(np.searchsorted(self.diff_pairs, sim, side="right") / len(self.diff_pairs)),
                          a=self.row_card(rowa), b=self.row_card(rowb)))

    def row_card(self, row):
        if row is None:
            return None
        key = self.row_key.get(int(row))
        if key is None or key not in self.gold_i.index:
            return None
        g = self.gold_i.loc[key]
        return self.louvre_fields(dict(artifact_key=key, title=g["title"], period=g["era"], museum=g["museum_name"], object_number=g["object_number"], row=int(row)), key, int(row))

    # ---- a live test: a collection photo is left out of the search and the model is asked what it is
    def challenge(self):
        rng = np.random.default_rng()
        for _ in range(30):
            row = int(rng.choice(self.cand_rows))
            if os.path.exists(self.photo_path(row)) or self.a.mock:
                break
        key = self.row_key[row]
        g = self.gold_i.loc[key]
        out = self.analyze(sample_row=row)
        nk = [n["artifact_key"] for n in out["neighbours"]]
        truth = self.louvre_fields(dict(artifact_key=key, title=g["title"], period=g["era"], type=g["type"], medium=g["medium"], findspot=g["site"],
                                        museum=g["museum_name"], object_number=g["object_number"], row=row), key, row, types=False)   # the answers it is compared with are the museum's own words
        hit = {}
        for f, tv in (("era", g["era"]), ("type", g["type"]), ("medium", g["medium"]), ("site", g["site"])):
            gv = (out["guesses"].get(f) or {}).get("value")
            tn = str(tv or "").strip().lower()
            hit[f] = None if (not tn or not gv) else (str(gv).strip().lower() == tn)
        hit["object_rank"] = nk.index(key) + 1 if key in nk else None
        choices = None                                                         # "guess the period first": the true period and three others, oldest first
        if g["era"]:
            others = [e["name"] for e in self.eras if e["name"] != g["era"]]
            rng.shuffle(others)
            choices = sorted([g["era"]] + others[:3], key=lambda n_: self.era_order.get(n_, 99))
        return clean(dict(photo_row=row, truth=truth, analysis=out, hit=hit, era_choices=choices))

    # ---- the measured numbers of the trained heads (assistant_heads_out): the Reliability screen draws them
    def heads_reliability(self):
        import re as _re
        out = None
        for d in (os.path.join(HERE, "..", "assistant", "assistant_heads_out"), r"D:\gold_app\assistant\assistant_heads_out"):
            if os.path.exists(os.path.join(d, "results_predict.csv")):
                out = d
                break
        if out is None:
            return None
        try:
            R = pd.read_csv(os.path.join(out, "results_predict.csv"))
            names = [("era", "Period"), ("type", "Object type"), ("site", "Findspot"), ("material", "Material")]
            fields = []
            for k, lab in names:
                g = R[R["task"] == k]
                fields.append(dict(key=k, label=lab, top1=float(g["accuracy"].mean()), top3=float(g["top3"].mean()), baseline=float(g["majority_baseline"].mean()), n=int(round(g["n_objects"].mean()))))
            C = pd.read_csv(os.path.join(out, "confidence_table.csv"))
            conf = {k: [dict(n=int(r["objects"]), acc=float(r["accuracy"])) for _, r in C[C["task"] == k].iterrows()] for k, _ in names}
            G = pd.read_csv(os.path.join(out, "results_gate.csv"))
            fin, hd = G.iloc[-1], G.iloc[0]
            gate = dict(n_egyptian=int(fin["n_egyptian"]), n_other=int(fin["n_other"]),
                        accept=float(fin["accept_egyptian"]) / 100, accept_lo=float(fin["accept_ci_lo"]) / 100, accept_hi=float(fin["accept_ci_hi"]) / 100,
                        reject=float(fin["reject_other"]) / 100, reject_lo=float(fin["reject_ci_lo"]) / 100, reject_hi=float(fin["reject_ci_hi"]) / 100, auroc=float(fin["auroc"]),
                        head_accept=float(hd["accept_egyptian"]) / 100, head_reject=float(hd["reject_other"]) / 100, head_auroc=float(hd["auroc"]))
            groups = []
            txt = open(os.path.join(out, "report.md"), encoding="utf-8").read()
            for m in _re.finditer(r"^(web_(?:egypt|other)_\w+)\s+n=\s*(\d+)\s+([\d.]+)% / ([\d.]+)%", txt, _re.M):
                groups.append(dict(group=m.group(1), n=int(m.group(2)), head=float(m.group(3)) / 100, final=float(m.group(4)) / 100, egyptian=m.group(1).startswith("web_egypt")))
            return dict(fields=fields, confidence=conf, gate=gate, groups=groups)
        except Exception as e:
            print("reliability: heads results not read (%s)" % e, flush=True)
            return None

    # ---- the measured numbers (the Reliability screen)
    def reliability(self):
        rows, n_q = [], 27907
        emb_dir = os.path.dirname(self.a.emb or os.path.join(self.a.root, "embeddings", "gemma_fp.npz"))
        import glob
        for f in sorted(glob.glob(os.path.join(emb_dir, "retrieval_*_summary.csv"))):
            try:
                t = pd.read_csv(f, encoding="utf-8-sig")
                t = t[t["group"] == "all queries"]
                for _, r in t.iterrows():
                    rows.append((str(r["fingerprint"]), float(r["recall_at_1"]), float(r["recall_at_5"]), float(r["recall_at_10"]), float(r["MRR"])))
                    n_q = int(r["n_queries"])
            except Exception:
                pass
        rows.sort(key=lambda r: r[1])
        return clean(dict(
            retrieval=[dict(name=r[0], r1=r[1], r5=r[2], r10=r[3], mrr=r[4], chosen=(r[0] == "gemma")) for r in rows], n_queries=n_q,
            same_bins=[dict(lo=a, hi=b, rate=c, n=n) for a, b, c, n in self.same_bins], unusual_below=self.unusual_below,
            gate=dict(self.gate_status(), groups=self.gate_groups, ablation=self.gate_abl),
            heads=self.heads_reliability(),
            calib=self.calib, objects=int(len(self.O)), photos=int(self.valid.sum()),
            pairs=dict(same_median=float(np.median(self.same_pairs)), diff_median=float(np.median(self.diff_pairs)),
                       same_q=[float(np.quantile(self.same_pairs, q)) for q in (.1, .25, .5, .75, .9)],
                       diff_q=[float(np.quantile(self.diff_pairs, q)) for q in (.1, .25, .5, .75, .9)])))

    # ---- photo files
    def photo_path(self, row):
        parts = str(self.meta.loc[row, "file"]).replace("\\", "/").split("/")
        i = max(j for j, p in enumerate(parts) if p in ("images", "images_extra"))
        return os.path.join(self.a.root, *parts[i:])

    def mock_photo(self, row):
        from PIL import Image, ImageDraw
        rng = np.random.default_rng(int(row))
        c = tuple(int(x) for x in rng.integers(140, 235, 3))
        im = Image.new("RGB", (400, 400), (237, 231, 214))
        d = ImageDraw.Draw(im)
        d.ellipse((110, 50, 290, 250), fill=c, outline=(150, 120, 60), width=4)
        d.rectangle((120, 230, 280, 350), fill=c, outline=(150, 120, 60), width=4)
        d.rectangle((90, 350, 310, 372), fill=(200, 190, 170))
        d.text((12, 380), "mock photo", fill=(120, 120, 120))
        return im

    def thumb(self, row, width):
        from PIL import Image, ImageOps
        k = (row, width)
        if k not in self.thumbs:
            p = self.photo_path(row)
            try:
                im = ImageOps.exif_transpose(Image.open(p))
            except FileNotFoundError:
                if not self.a.mock:
                    raise
                im = self.mock_photo(row)                                      # only for testing the interface without the photo files
            im = im.convert("RGB")
            im.thumbnail((width, width))
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=88 if width > 900 else 84)
            if width > 900:                                                    # large views are not kept in memory
                return buf.getvalue()
            if len(self.thumbs) > 600:
                self.thumbs.clear()
            self.thumbs[k] = buf.getvalue()
        return self.thumbs[k]

    # ---- the "3D" view of one photo: depth layers (Depth3D.py); None while the depth model is still being prepared
    def depth_of_row(self, row, width):
        from PIL import Image, ImageOps
        try:
            im = ImageOps.exif_transpose(Image.open(self.photo_path(row)))
        except FileNotFoundError:
            if not self.a.mock:
                raise
            im = self.mock_photo(row)
        return self.depth.layers(im.convert("RGB"), key=("row", int(row)), max_side=width)

    def depth_of_bytes(self, data, width=640):
        from PIL import Image, ImageOps
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
        return self.depth.layers(im, key=("md5", hashlib.md5(data).hexdigest()), max_side=width)

    def gate_status(self):
        if self.gate is None:
            return dict(on=False, why=self.gate_why_off)
        return dict(on=False, why=self.gate_why_off)

    def status(self):
        museums = self.gold.loc[self.gold["artifact_key"].isin([k for k in self.keys if k is not None]), "museum_name"].value_counts()
        museums = museums.iloc[sorted(range(len(museums)), key=lambda i: museum_rank(museums.index[i]))]     # same order everywhere: the Louvre last
        return dict(model="Gemma 4 E4B (fine-tuned)", fingerprint="Gemma vision tower", device=self.gpu, gate=self.gate_status(), objects=int(len(self.O)), photos=int(self.valid.sum()),
                    museums={k: int(v) for k, v in museums.items()}, unusual_below=self.unusual_below, same_bins=self.same_bins,
                    head=None, text_search=False,
                    louvre=dict(titles_en=len(self.lou.title_en), types_en=len(self.lou.type_en), periods_fr=len(self.lou.period_fr), credits=len(self.lou.credits[0])),
                    samples=[dict(s, photo_row=s["row"]) for s in self.samples])


# --------------------------------------------------------------------------- web server
class Handler(BaseHTTPRequestHandler):
    engine = None
    ask = None                                                                   # the assistant (ask_api.AskService), or None when it is off or could not be loaded
    ask_why = ""
    server_version = "Viewer"

    def log_message(self, fmt, *args):
        pass

    def send(self, code, body, ctype, cache=False):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "max-age=3600" if cache else "no-store")
        self.end_headers()
        self.wfile.write(body)

    def json(self, obj, code=200):
        self.send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self):
        u = urlparse(self.path)
        e = Handler.engine
        try:
            if u.path in ("/", "/index.html"):
                return self.send(200, open(os.path.join(STATIC, "index.html"), "rb").read(), "text/html; charset=utf-8")
            if u.path.startswith("/static/"):
                p = os.path.normpath(os.path.join(STATIC, u.path[len("/static/"):]))
                if p.startswith(STATIC) and os.path.isfile(p):
                    return self.send(200, open(p, "rb").read(), mimetypes.guess_type(p)[0] or "application/octet-stream", cache=not p.lower().endswith((".js", ".css", ".html")))   # scripts and styles are never kept: an old script with a new Viewer.py shows the wrong screen
                return self.send(404, b"not found", "text/plain")
            if u.path == "/api/status":
                return self.json(clean(e.status()))
            if u.path == "/api/ask-status":
                return self.json(Handler.ask.status() if Handler.ask else dict(mode="off", note="The assistant is not loaded: " + (Handler.ask_why or "unknown reason")))
            if u.path == "/api/collection":
                return self.json(clean(e.collection({k: v[0] for k, v in parse_qs(u.query).items()})))
            if u.path == "/api/atlas":
                return self.json(e.atlas())
            if u.path == "/api/reliability":
                return self.json(e.reliability())
            if u.path == "/api/challenge":
                return self.json(e.challenge())
            if u.path == "/api/depth-status":
                if parse_qs(u.query).get("warm"):
                    e.depth.start()
                return self.json(e.depth.status())
            if u.path.startswith("/api/depth/"):
                row = int(u.path.rsplit("/", 1)[1].split(".")[0])
                w = int(parse_qs(u.query).get("w", ["640"])[0])
                r = e.depth_of_row(row, max(256, min(w, 900)))
                return self.json(r) if r else self.json(dict(state="loading", note="Getting the depth model ready (first time only)."), 202)
            if u.path.startswith("/api/object/"):
                r = e.record(u.path.rsplit("/", 1)[1])
                return self.json(r) if r else self.json({"error": "unknown object"}, 404)
            if u.path.startswith("/photo/"):
                row = int(u.path.rsplit("/", 1)[1].split(".")[0])
                w = int(parse_qs(u.query).get("w", ["480"])[0])
                return self.send(200, e.thumb(row, max(64, min(w, 1600))), "image/jpeg", cache=True)
            return self.send(404, b"not found", "text/plain")
        except FileNotFoundError:
            return self.send(404, b"photo file not found", "text/plain")
        except Exception as ex:
            return self.json({"error": "%s: %s" % (type(ex).__name__, ex)}, 500)

    def do_POST(self):
        e = Handler.engine
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if n <= 0 or n > MAX_UPLOAD:
                return self.json({"error": "The photo is empty or larger than %d MB." % (MAX_UPLOAD // 2 ** 20)}, 400)
            body = self.rfile.read(n)
            if self.path == "/api/compare":
                j = json.loads(body)
                return self.json(e.compare(j["a"], j["b"]))
            if self.path == "/api/embed":                                       # a photo to keep for later (compare, several photos)
                try:
                    from PIL import Image
                    Image.open(io.BytesIO(body)).verify()
                except Exception:
                    return self.json({"error": "This file is not a photo the viewer can read. Use a JPG, PNG or WEBP picture."}, 400)
                md5, q, w, h, row = e.embed_cached(body)
                return self.json(dict(md5=md5, width=w, height=h, in_collection=e.row_card(row)))
            if self.path == "/api/depth":                                       # the depth layers of a photo that is not in the collection
                try:
                    from PIL import Image
                    Image.open(io.BytesIO(body)).verify()
                except Exception:
                    return self.json({"error": "This file is not a photo the viewer can read. Use a JPG, PNG or WEBP picture."}, 400)
                r = e.depth_of_bytes(body)
                return self.json(r) if r else self.json(dict(state="loading", note="Getting the depth model ready (first time only)."), 202)
            if self.path == "/api/ask":                                         # the assistant: a question (and maybe a photo) -> an answer from the records
                if Handler.ask is None:
                    return self.json({"error": "The assistant is not loaded: " + (Handler.ask_why or "unknown reason")}, 503)
                return self.json(clean(Handler.ask.handle(json.loads(body), lambda data: (gemma_for_ask(e, data) if Handler.gemma else e.analyze(data=data)), lister=e.catalog_items, eras=e.eras)))
            if self.path == "/api/analyze":
                if "json" in (self.headers.get("Content-Type") or ""):
                    j = json.loads(body)
                    if j.get("md5s"):
                        return self.json(e.analyze(md5s=list(j["md5s"])))
                    return self.json(e.analyze(sample_row=int(j["sample_row"])))
                try:
                    from PIL import Image
                    Image.open(io.BytesIO(body)).verify()
                except Exception:
                    return self.json({"error": "This file is not a photo the viewer can read. Use a JPG, PNG or WEBP picture."}, 400)
                return self.json(e.analyze(data=body, force=self.headers.get("X-Analyse-Anyway") == "1"))
            return self.send(404, b"not found", "text/plain")
        except Exception as ex:
            return self.json({"error": "%s: %s" % (type(ex).__name__, ex)}, 500)


def gemma_for_ask(e, data):
    """the assistant's photo step by Gemma alone; the closest objects get their photo row so the Ask screen can show them"""
    r = Handler.gemma.analyze(data)
    row = e.row_of_md5.get(hashlib.md5(data).hexdigest())                       # the very same file is in the collection: it is that object, whatever the Egyptian check says
    if row is None:
        try:
            row = e.embed_cached(data)[4]                                         # or the same picture saved again (near-identical fingerprint)
        except Exception:
            row = None
    key0 = e.row_key.get(int(row)) if row is not None else None
    if key0 is not None and key0 in e.gold_i.index:
        g = e.gold_i.loc[key0]
        r["verdict"] = {"kind": "exact", "sim": 1.0, "object": dict(museum=g["museum_name"], object_number=g["object_number"], title=g["title"], artifact_key=key0, row=int(row), similarity=1.0)}
        r["gate"] = {"on": True, "kind": "egyptian", "in_collection": True, "fixed": True, "answer": "in the collection"}
        r["neighbours"] = [n for n in (r.get("neighbours") or []) if n.get("artifact_key") != key0]
    for nb in r.get("neighbours") or []:
        k = nb.get("artifact_key")
        try:
            vs = e.views_of(k) if k in e.gold_i.index else []
        except Exception:
            vs = []
        if vs:
            nb["row"] = int(vs[0])
    return r


def load_ask(a):
    """The assistant (Phase 4): text retrieval + the guard + the model server. It lives in its own folder; the Viewer only calls it.
    Returns (service, why_not). A failure here never stops the Viewer."""
    if a.no_ask:
        return None, "switched off with --no-ask"
    try:
        if a.ask_code not in sys.path:
            sys.path.append(a.ask_code)                                          # appended, so the Viewer's own modules always win a name clash
        import ask_api
        svc = ask_api.AskService(a.ask_out, a.ask_url)
        svc.engine()                                                             # reads the cards and builds the index now, so the first question is fast
        return svc, ""
    except Exception as ex:
        return None, "%s: %s" % (type(ex).__name__, ex)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=r"D:\data\bronze", help="folder with images, images_extra and embeddings")
    ap.add_argument("--emb", default=r"D:\data\gemma_index\viewer\gemma_fp.npz", help="Gemma fingerprints of Met + Cleveland + Louvre photos")
    ap.add_argument("--flat", default=r"C:\Users\ebrahem\OneDrive\Desktop\egyptain lakehouse\2_Flattened_Gold_Layer_Dataset\gold_flat_artifact.csv")
    ap.add_argument("--out", default=r"D:\data\gemma_index\viewer", help="folder with object_neighbors_top5.csv and tutor_calibration.json")
    ap.add_argument("--credits", default="", help="Louvre photo credits (default: <root>\\louvre_photos\\louvre_image_credits.csv; the download log in the same folder is read too)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--ask-code", default=r"D:\gold_app\assistant", help="folder with the assistant's code (ask_api.py, ask_engine.py, ...)")
    ap.add_argument("--ask-out", default=r"D:\gold_app\assistant\data", help="the assistant's data folder (cards.jsonl, claim_lexicon.json)")
    ap.add_argument("--ask-url", default="http://127.0.0.1:8770", help="the model server (model_server.py); without it the Ask screen runs in demo mode")
    ap.add_argument("--no-ask", action="store_true", help="do not load the assistant (the Ask screen then says it is off)")
    ap.add_argument("--cpu", action="store_true", help="keep the photo models on the processor, so the graphics card is free for the assistant's language model")
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--photo-gemma-later", action="store_true", help="do not load the photo step's own Gemma at start (it is loaded on the first photo); needed when the model server already holds Gemma on a 16 GB laptop")
    ap.add_argument("--mock", action="store_true", help="test the interface without the model (do not use for the doctor)")
    a, ignored = ap.parse_known_args()                                         # options of older shortcuts (the removed photo models) are ignored
    if ignored:
        print("ignored old options: %s" % " ".join(ignored), flush=True)
    if a.cpu:
        os.environ["CUDA_VISIBLE_DEVICES"] = "-1"                                # must be set before torch is imported (the engine does that)
    Handler.engine = Engine(a)
    Handler.ask, Handler.ask_why = load_ask(a)
    Handler.gemma = None
    Handler.gemma_why = "not loaded at start (--photo-gemma-later); it is tried on the first photo"
    if not a.photo_gemma_later:
        try:
            if a.ask_code not in sys.path:
                sys.path.insert(0, a.ask_code)
            import gemma_analyze
            Handler.gemma = gemma_analyze.GemmaAnalyzer()
            print("gemma photo step: ready (culture check + closest objects)", flush=True)
        except Exception as ex:
            Handler.gemma_why = "%s: %s" % (type(ex).__name__, str(ex)[:300])
            print("Gemma could not start: " + Handler.gemma_why + "  (it is tried again on the first photo)", flush=True)
    print("assistant: %s" % ("ready (%s)" % Handler.ask.mode() if Handler.ask else "OFF - " + Handler.ask_why), flush=True)
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    url = "http://127.0.0.1:%d" % a.port
    print("\nViewer is running:  %s   (Ctrl+C to stop)" % url, flush=True)
    if not a.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
