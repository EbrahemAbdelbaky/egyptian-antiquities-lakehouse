#!/usr/bin/env python3
"""
Viewer.py
=========
STEP 8 of the image model - the VIEWER.  A small local web app: drop any photo, see what the model finds.

  photo  ->  DINOv2-base fingerprint (cls+mean, the same code as Embed-Images.py)  ->  5 closest objects of the collection
         ->  Egyptian check (EgyptGate.py): does it look like an Egyptian museum piece at all? yes / no (no third answer; on 'no' nothing else is returned).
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

Needs: the files made in steps 2, 6 and 7 (embeddings, object_neighbors_top5.csv, tutor_calibration.json) and
Tutor.py + Embed-Images.py + Depth3D.py (+ EgyptGate.py and gate_output_v2\\egypt_gate.npz for the Egyptian check) next to this file (or in the folder above it).  No new package: only the standard library,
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

# same-object rate by closeness of the closest photo - measured in step 3 (retrieval_dinov2-base_per_query.csv, cls+mean).
# Used only if that file is not found.  (from, to, share that was the SAME object, number of searches)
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


def lean_fingerprints(z, step=4000):
    """l2(hstack([l2(cls), l2(mean)])) without the three or four full-size copies that run a small laptop out of memory."""
    cls, mean = z["cls"], z["mean"]
    n, d1, d2 = len(cls), cls.shape[1], mean.shape[1]
    E = np.empty((n, d1 + d2), np.float32)
    for i in range(0, n, step):
        E[i:i + step, :d1] = l2(cls[i:i + step])
        E[i:i + step, d1:] = l2(mean[i:i + step])
    del cls, mean
    for i in range(0, n, step):
        E[i:i + step] = l2(E[i:i + step])
    return E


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
# --------------------------------------------------------------------------- the trained head (period / kind of object / findspot from the photo)
class TrainedHead:
    """The model made by Train-ImageHead.py on Met + Cleveland + Louvre: PCA -> neural net, averaged with a 15-nearest-neighbour vote over the
    training photos.  Optional: without its file (or if it was trained on other fingerprints) the viewer simply does not show this block."""
    TASKS = (("era", "Period"), ("type", "Object type"), ("site", "Findspot"), ("material", "Material"))

    @classmethod
    def load(cls, path, E, meta, Ec=None):
        if not path or not os.path.exists(path):
            print("trained head: %s not found - the block 'What the trained model says' is off" % (path or "(no path)"), flush=True)
            return None
        try:
            import joblib
            m = joblib.load(path)
        except Exception as ex:
            print("trained head: could not be read (%s: %s) - skipped" % (type(ex).__name__, ex), flush=True)
            return None
        ihash = hashlib.md5("\n".join(meta["file"].astype(str)).encode("utf-8")).hexdigest()
        if m.get("n_rows") != len(E) or m.get("index_hash") != ihash:
            print("trained head: it was trained on a different list of photos (%s photos, this viewer has %d, or the files differ) - skipped. Use the same --emb or run Train-ImageHead.py again." % (m.get("n_rows"), len(E)), flush=True)
            return None
        feat = m.get("features", "dino")                                    # which fingerprint the head reads: dino (default), clip or both
        if feat != "dino" and Ec is None:
            print("trained head: it reads %s fingerprints but the CLIP fingerprints are not loaded (--clip-emb) - skipped" % feat, flush=True)
            return None
        h = cls()
        h.m, h.E, h.conf, h.feat, h.Ec = m, E, {}, feat, Ec
        cf = os.path.join(os.path.dirname(path), "confidence_table.csv")
        if os.path.exists(cf):
            for _, r in pd.read_csv(cf).iterrows():
                nums = [float(x) for x in re.findall(r"[0-9.]+", str(r["bin"]))]
                if len(nums) >= 2:
                    h.conf.setdefault(r["task"], []).append((nums[0], nums[1], float(r["accuracy"]), int(r["objects"])))
        print("trained head: loaded (%s; built %s; reads %s)" % (", ".join(k for k in sorted(m["tasks"]) if k != "year"), m.get("built"), feat), flush=True)
        return h

    def label_of(self, task, rows):
        """the label the head was trained with for ONE object, read from its photos (None when the object had none for this question)"""
        t = self.m["tasks"].get(task)
        rows = list(rows)
        if not t or not rows:
            return None
        if not hasattr(self, "_lab"):
            self._lab = {}
        if task not in self._lab:
            a = np.full(len(self.E), -1, np.int32)
            a[np.asarray(t["train_rows"])] = np.asarray(t["train_labels"])
            self._lab[task] = a
        labs = [int(x) for x in self._lab[task][rows] if x >= 0]
        return t["classes"][max(set(labs), key=labs.count)] if labs else None

    def measured(self, task, p):
        """how often an answer of this confidence was right in the lots-held-out test (None when the table is missing)"""
        for lo, hi, acc, n in self.conf.get(task, []):
            if lo < p <= hi and n >= 30:
                return acc
        return None

    def answer(self, qs, qcs=None):
        qs = np.asarray(qs, np.float32).reshape(-1, self.E.shape[1])      # one or more photos of ONE object (DINOv2 fingerprints); qcs = their CLIP fingerprints
        if self.feat == "dino":
            S, Xq = self.E @ qs.T, qs
        else:
            if qcs is None or any(c is None for c in qcs):
                return None                                                # this head needs the CLIP fingerprint of the photo too
            qc = np.asarray(qcs, np.float32).reshape(len(qs), -1)
            if self.feat == "clip":
                S, Xq = self.Ec @ qc.T, qc
            else:                                                          # both: cosine of the two fingerprints side by side = the mean of the two cosines
                S, Xq = (self.E @ qs.T + self.Ec @ qc.T) / 2, l2(np.hstack([qs, qc]))
        out = {}
        for task, label in self.TASKS:
            t = self.m["tasks"].get(task)
            if not t:
                continue
            C = len(t["classes"])
            Pm = np.zeros((len(qs), C), np.float32)
            Pm[:, t["mlp"].classes_] = t["mlp"].predict_proba(t["pca"].transform(Xq) / t["sd"])
            sims = S[t["train_rows"]]
            k = 15
            part = np.argpartition(-sims, k, axis=0)[:k]
            w = 1.0 / np.maximum(1.0 - np.take_along_axis(sims, part, axis=0), 1e-3)
            lab = t["train_labels"][part]
            Pk = np.zeros((len(qs), C), np.float32)
            for qi in range(len(qs)):
                np.add.at(Pk[qi], lab[:, qi], w[:, qi])
            Pk /= np.maximum(Pk.sum(1, keepdims=True), 1e-9)
            P = ((Pm + Pk) / 2).mean(0)
            order = np.argsort(-P)[:3]
            out[task] = dict(label=label, top=[dict(value=t["classes"][i], p=round(float(P[i]), 3)) for i in order], measured=self.measured(task, float(P[order[0]])))
        return out


class Engine:
    def __init__(self, a):
        t0 = time.time()
        self.a = a
        self.T = load_module(find_file("Tutor.py"), "TutorModule")
        self.EI = load_module(find_file("Embed-Images.py"), "EmbedModule")
        emb = a.emb or os.path.join(a.root, "embeddings", "dinov2-base.npz")
        print("loading Gold ...", flush=True)
        self.gold = self.T.load_gold(a.flat)
        cpath = os.path.join(a.out, "tutor_calibration.json")
        if not os.path.exists(cpath):
            raise SystemExit("tutor_calibration.json not found in %s - run Tutor.py --calibrate first." % a.out)
        self.calib = json.load(open(cpath, encoding="utf-8"))
        self.eras = self.T.eras_table(self.gold)

        print("loading fingerprints ...", flush=True)
        base = os.path.splitext(emb)[0]
        self.meta = pd.read_csv(base + "_index.csv", encoding="utf-8-sig", dtype={"object_key": str, "md5": str})
        self.lite = bool(getattr(a, "lite", False))                            # --lite: no photo models, no fingerprints: the assistant and the collection only
        z = np.load(emb)
        self.E = lean_fingerprints(z)                                          # one row per photo (built in place: a few hundred MB less memory than hstack + l2)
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
        self.Oc, self.clip_tok, self.Ec = None, None, None                                    # CLIP-L/14 fingerprint of every object: for "search by what it looks like" (optional)
        cp = "" if self.lite else getattr(a, "clip_emb", "")
        if self.lite:
            print("lite start: photo questions work (DINOv2 only); the Egyptian check, 'what it looks like' search and the trained head are OFF (about 2 GB less memory)", flush=True)
        elif cp and os.path.exists(cp):
            try:
                Ec = np.array(np.load(cp)["emb"], dtype=np.float32)                # one copy, normalised in place (l2() would make two more)
                for i in range(0, len(Ec), 4000):
                    Ec[i:i + 4000] = l2(Ec[i:i + 4000])
                cix = pd.read_csv(os.path.splitext(cp)[0] + "_index.csv", encoding="utf-8-sig", dtype=str, keep_default_na=False)
                if len(Ec) != len(self.E) or len(cix) != len(self.meta) or not (cix["file"].values == self.meta["file"].astype(str).values).all():
                    print("text search: %s is not the same list of photos as the DINOv2 fingerprints (%d vs %d rows, or the files differ) - OFF" % (cp, len(Ec), len(self.E)), flush=True)
                else:
                    Osc = np.zeros((len(names), Ec.shape[1]), np.float32)
                    np.add.at(Osc, codes, Ec[idx])
                    self.Oc, self.Ec = l2(Osc), Ec
                    print("text search: CLIP-L/14 fingerprints loaded (%d photos)" % len(Ec), flush=True)
            except Exception as ex:
                print("text search: could not load %s (%s: %s) - OFF" % (cp, type(ex).__name__, ex), flush=True)
        else:
            print("text search: %s not found - search by description is OFF (run RUN_CLIP_ALL.bat)" % (cp or "(no path)"), flush=True)
        self.head = None if self.lite else TrainedHead.load(getattr(a, "head", ""), self.E, self.meta, self.Ec)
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
        self.gate, self.gate_why_off, self.G, self.clip = None, "", None, None
        self.gate_groups, self.gate_abl = [], []
        if self.lite:
            self.gate_why_off = "lite start (the CLIP model is not loaded)"
        elif getattr(a, "no_gate", False):
            self.gate_why_off = "switched off with --no-gate"
        elif a.gate and os.path.exists(a.gate):
            self.G = load_module(find_file("EgyptGate.py"), "EgyptGateModule")
            self.gate = self.G.Gate.load(a.gate)
            if not self.gate.v2 and int(self.gate.m["a_mu"].shape[0]) != int(self.E.shape[1]):
                raise SystemExit("%s was trained on fingerprints of %d numbers, the viewer uses %d. Train the gate again." % (a.gate, self.gate.m["a_mu"].shape[0], self.E.shape[1]))
            self.load_gate_tables(os.path.dirname(a.gate))
        elif a.mock:
            self.gate = "mock"                                                 # only for testing the interface: the answer is picked from the photo's hash
        else:
            self.gate_why_off = "%s not found - run Train-EgyptGate.py" % a.gate
        if self.gate is None:
            print("Egyptian check: OFF (%s)" % self.gate_why_off, flush=True)
        else:
            print("Egyptian check: ON%s" % (" (mock)" if self.gate == "mock" else "  - says 'yes' from %.2f, otherwise 'no'" % self.gate.t), flush=True)
        # The gate's 'closeness to the collection' signal must be measured against the same museums it was trained against. A gate trained before the Louvre
        # was merged in (no 'collection' in its metadata) used Met + Cleveland only; a gate trained with --collection met cleveland louvre records that.
        self.gate_mask = None
        if self.gate is not None and self.gate != "mock":
            gm = [str(m).lower() for m in (getattr(self.gate, "info", {}) or {}).get("collection", ["met", "cleveland"])]
            mk = np.isin(self.obj_museum, gm)
            if not mk.all():
                self.gate_mask = mk
            print("Egyptian check: closeness is measured against %s (%d of %d objects)" % (", ".join(gm), int(mk.sum()), len(mk)), flush=True)
        if not a.mock:
            import torch
            self.torch = torch
            self.device = "cuda" if torch.cuda.is_available() else "cpu"
            print("loading DINOv2-base on %s ..." % self.device, flush=True)
            fam, self.model = self.EI.load_model("dinov2-base", self.device)
            self.mean, self.std = self.EI.MODELS["dinov2-base"][2], self.EI.MODELS["dinov2-base"][3]
            self.gpu = torch.cuda.get_device_name(0) if self.device == "cuda" else "CPU"
            if self.gate is not None:
                cname = self.gate.clip_model                                    # the CLIP model the gate was trained with (version 2: clip-l14)
                if cname not in self.EI.MODELS:
                    raise SystemExit("The Egyptian check needs the CLIP model %s, which Embed-Images.py does not know. Copy the newest Embed-Images.py to D:\\gold_app." % cname)
                print("loading %s for the Egyptian check ..." % cname, flush=True)
                try:
                    fam, self.clip = self.EI.load_model(cname, self.device)
                    self.clip_mean, self.clip_std = self.EI.MODELS[cname][2], self.EI.MODELS[cname][3]
                except MemoryError:                                             # out of memory: the Viewer still starts, with the Egyptian check OFF
                    import gc
                    self.clip, self.gate, self.gate_why_off = None, None, "not enough memory to load %s" % cname
                    gc.collect()
                    print("Egyptian check: OFF (%s)" % self.gate_why_off, flush=True)
        else:
            self.gpu = "mock (no model)"
        self.depth = load_module(find_file("Depth3D.py"), "Depth3DModule").DepthMaker(device=self.device, mock=a.mock)
        self.thumbs, self.n_requests = {}, 0
        self.emb_cache = {}                                                    # md5 -> (fingerprint, width, height) of photos dropped in this session
        self.clip_cache, self.qual_cache = {}, {}                              # md5 -> CLIP fingerprint / list of photo-quality problems (for the Egyptian check)
        self.cand_rows = idx[self.cnt[codes] >= 2]                             # photos of objects with 2+ photos: used by the challenge
        self.vno = self.meta["view_no"].fillna(0).astype(int).values
        self.atlas_pos, self.atlas_lock = None, threading.Lock()
        self.build_catalog()
        if self.lite:
            self.diff_pairs = self.same_pairs = np.zeros(1)                    # only the compare and reliability screens use these
        else:
            self.build_pair_tables()
        print("ready: %d objects, %d photos (%.0f s)" % (len(self.O), len(self.E), time.time() - t0), flush=True)

    # ---- calibration of "same object" by closeness
    def same_object_table(self, emb):
        p = os.path.join(os.path.dirname(emb), "retrieval_dinov2-base_per_query.csv")
        edges = [0.0, 0.80, 0.85, 0.90, 0.95, 1.01]
        if os.path.exists(p):
            q = pd.read_csv(p, encoding="utf-8-sig")
            q = q[q["fingerprint"] == "cls+mean"]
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
        arr, w, h = self.EI.preprocess(data, 224, self.mean, self.std)
        with self.lock:
            x = self.torch.from_numpy(arr)[None].to(self.device)
            e = self.EI.embed_batch("dinov2", self.model, x, self.device)
        v = np.hstack([l2(e["cls"].cpu().numpy()[0]), l2(e["mean"].cpu().numpy()[0])])
        return l2(v), w, h

    def embed_clip(self, data, md5):
        """CLIP fingerprint (512 numbers, l2) of a dropped photo - the second pair of eyes of the Egyptian check."""
        if self.a.mock:
            dim = int(self.gate.m["text_emb"].shape[1]) if hasattr(self.gate, "m") else 512          # 768 for a CLIP-L/14 gate
            return l2(np.random.default_rng(int(md5[8:16], 16)).normal(size=dim).astype(np.float32))
        arr, _, _ = self.EI.preprocess(data, 224, self.clip_mean, self.clip_std)
        with self.lock:
            x = self.torch.from_numpy(arr)[None].to(self.device)
            e = self.EI.embed_batch("clip", self.clip, x, self.device)
        return l2(e["emb"].cpu().numpy()[0])

    def can_search_text(self):
        return self.Oc is not None and self.clip is not None and getattr(self.gate, "clip_model", "") == "clip-l14"

    def clip_text(self, text):
        """CLIP-L/14 fingerprint (768 numbers, l2) of a few words, in the same space as the photos' fingerprints."""
        if not self.can_search_text():
            return None
        if self.clip_tok is None:
            try:
                from transformers import AutoTokenizer
                self.clip_tok = AutoTokenizer.from_pretrained(self.EI.MODELS["clip-l14"][1])
            except Exception as ex:
                raise RuntimeError("The CLIP word list (tokenizer) could not be loaded: %s. It is downloaded once from Hugging Face; connect to the internet and try again." % ex)
        with self.lock:
            t = self.clip_tok(["a photo of " + text[:200]], padding=True, truncation=True, max_length=77, return_tensors="pt").to(self.device)
            with self.torch.no_grad(), self.torch.autocast(device_type="cuda", dtype=self.torch.float16, enabled=(self.device == "cuda")):
                out = self.clip.get_text_features(**t)
            if not self.torch.is_tensor(out):
                out = out.text_embeds if getattr(out, "text_embeds", None) is not None else out.pooler_output
        return l2(out.float().cpu().numpy()[0])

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

    # ---- the Egyptian check (gate)
    def load_gate_tables(self, folder):
        """The measured results written by Train-EgyptGate.py, shown on the Reliability screen."""
        try:
            p = os.path.join(folder, "egypt_gate_groups.csv")
            if os.path.exists(p):
                t = pd.read_csv(p, encoding="utf-8-sig")
                self.gate_groups = [dict(group=str(r["group"]), truth=str(r["truth"]), n=int(r["photos"]), first=int(r["n_right"]),
                                         last=int(r["n_wrong"])) for _, r in t.iterrows()]
            p = os.path.join(folder, "egypt_gate_ablation.csv")
            if os.path.exists(p):
                t = pd.read_csv(p, encoding="utf-8-sig")
                self.gate_abl = [dict(name=str(r["signals"]), mean=float(r["mean_auroc"]), worst=float(r["worst_auroc"]), worst_group=str(r["worst_group"])) for _, r in t.iterrows()]
        except Exception as ex:
            print("note: could not read the gate result tables (%s)" % ex, flush=True)

    def top_stats(self, q):
        s = self.O @ q
        if self.gate_mask is not None:                                         # only the museums the gate was trained against
            s = s[self.gate_mask]
        t = np.partition(s, -5)[-5:]
        return float(t.max()), float(t.mean())

    def mock_pred(self, seed):
        """Interface test only: yes / no (and one in-between case near the cut-off) picked from the photo's hash."""
        k = seed % 3
        p = (0.93, 0.5, 0.06)[k]
        prompts = ("a photo of an ancient Egyptian artifact in a museum", "a museum photo of armor, a sword or a musical instrument", "a photo of a car, a ship or a plane")
        r = np.random.default_rng(seed)
        if os.environ.get("VIEWER_MOCK_GATE") == "v2":                          # interface test of a version-2 model: description match + collection only
            return dict(p=p, closest_prompt=prompts[k], closest_is_egyptian=(k == 0), n_prompts=246,
                        closest=[dict(prompt=prompts[k], share=0.4, egyptian=(k == 0)), dict(prompt="a photo of a Greek vase", share=0.2, egyptian=False), dict(prompt="an ancient Egyptian statue, museum photograph", share=0.1, egyptian=True)],
                        signals=dict(zeroshot=float(np.clip(p + r.normal() * .1, 0, 1)), top1=float(0.55 + 0.3 * p), top5=float(0.5 + 0.3 * p), top1_percentile=float(np.clip(p + r.normal() * .05, 0, 1))))
        return dict(p=p, closest_prompt=prompts[k], closest_is_egyptian=(k == 0),
                    signals=dict(dino=float(np.clip(p + r.normal() * .05, 0, 1)), zeroshot=float(np.clip(p + r.normal() * .1, 0, 1)), clip=float(np.clip(p + r.normal() * .08, 0, 1)),
                                 top1=float(0.55 + 0.3 * p), top5=float(0.5 + 0.3 * p), top1_percentile=float(np.clip(p + r.normal() * .05, 0, 1))))

    def gate_result(self, items, verdict_kind, n_in=0, seed=0):
        """items: (DINOv2 fingerprint, CLIP fingerprint, quality problems) of the photos that are NOT in the collection."""
        if self.gate is None:
            return dict(on=False, why=self.gate_why_off)
        if not items:
            if n_in:
                return dict(on=True, kind="egyptian", in_collection=True, reasons=[], quality=[], p=None)
            return dict(on=False, why="no CLIP fingerprint for this photo (drop it again)")
        quality = []
        for _, _, ql in items:
            for qd in ql:
                if qd["code"] not in [x["code"] for x in quality]:
                    quality.append(qd)
        if self.gate == "mock":
            preds, t, info = [self.mock_pred(seed)], 0.6, dict(rows_pos=40000, rows_neg=6000, clip_model="clip-l14")
        else:
            tops = [self.top_stats(q) for q, _, _ in items]
            preds = self.gate.predict(np.array([q for q, _, _ in items]), np.array([c for _, c, _ in items]), [t[0] for t in tops], [t[1] for t in tops])
            t, info = self.gate.t, self.gate.info
        p = float(np.mean([x["p"] for x in preds]))
        kind = "egyptian" if p >= t else "outside"                           # two answers only: there is no "unsure"
        ev = preds[int(np.argmin([abs(x["p"] - p) for x in preds]))]
        sig = {k: float(np.mean([x["signals"][k] for x in preds])) for k in ev["signals"]}
        note = ""
        if quality:                                                             # a photo that cannot be judged is not called Egyptian; the screen says WHY (it is not a claim about the piece)
            kind, note = "outside", "quality"
        pc_ = lambda x: int(round(100 * x))
        tone = lambda v: "good" if v >= 0.66 else "bad" if v <= 0.33 else "mid"
        share = sig["top1_percentile"]
        short = lambda t: "\u201c" + re.sub(r", museum photograph$", "", re.sub(r"^a photo of ", "", t)) + "\u201d"
        near = (dict(name="Nearest object in the collection", value=share, tone=tone(share),
                     text=("Its nearest object has closeness %.2f. Only %d%% of real Egyptian museum photos are further from the collection than this." % (sig["top1"], pc_(share))) if share < 0.5
                     else ("Its nearest object has closeness %.2f, closer than %d%% of real Egyptian museum photos." % (sig["top1"], pc_(share)))))
        if "dino" in sig:                                                       # a version-1 model: two trained checks as well
            reasons = [
                dict(name="Fingerprint check", value=sig["dino"], tone=tone(sig["dino"]),
                     text="A model trained on %s Egyptian and %s other photos reads the DINOv2 fingerprint: %d%% Egyptian." % (fmt_n(info.get("rows_pos")), fmt_n(info.get("rows_neg")), pc_(sig["dino"]))),
                dict(name="Description match", value=sig["zeroshot"], tone="good" if ev["closest_is_egyptian"] else "bad",
                     text="CLIP compares the photo with written descriptions. The closest one is \u201c%s\u201d (%d%% Egyptian)." % (ev["closest_prompt"], pc_(sig["zeroshot"]))),
                dict(name="Second fingerprint check", value=sig["clip"], tone=tone(sig["clip"]),
                     text="A second trained check, on CLIP's fingerprint: %d%% Egyptian." % pc_(sig["clip"])), near]
        else:                                                                   # version 2: the description match and the collection
            cl = ev.get("closest")
            seen_, shown = set(), []                                            # two templates can give the same short name: show each name once
            for c_ in (cl or [dict(prompt=ev["closest_prompt"])]):
                n_ = short(c_["prompt"])
                if n_ not in seen_:
                    seen_.add(n_)
                    shown.append(n_)
            names = ", ".join(shown[:3])
            reasons = [
                dict(name="Description match", value=sig["zeroshot"], tone=tone(sig["zeroshot"]),
                     text="CLIP (%s) compares the photo with %s written descriptions of Egyptian and non-Egyptian things. The closest are %s. Together the Egyptian descriptions get %d%% of the match."
                          % (info.get("clip_model", "CLIP"), fmt_n(ev.get("n_prompts")) if ev.get("n_prompts") else "many", names, pc_(sig["zeroshot"]))), near]
        for qd in quality:
            reasons.append(dict(name="Photo quality", value=None, tone="warn", text=qd["text"]))
        return dict(on=True, kind=kind, note=note, in_collection=False, p=p, t=float(t), signals=sig,
                    closest_prompt=ev["closest_prompt"], closest_is_egyptian=bool(ev["closest_is_egyptian"]), reasons=reasons, quality=quality, n_photos=len(items))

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
                self.clip_cache.pop(old, None)
                self.qual_cache.pop(old, None)
            self.emb_cache[md5] = self.embed(data, md5)
        if self.gate is not None and md5 not in self.clip_cache:
            self.clip_cache[md5] = self.embed_clip(data, md5)
            self.qual_cache[md5] = self.quality(data)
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
        g_items, g_in, g_seed = [], 0, 0                                       # photos for the Egyptian check; photos already in the collection
        qs_head, qc_head = None, None                                          # the single fingerprints of a several-photo query (for the trained head), and their CLIP fingerprints
        if sample_row is not None:                                             # a collection photo, its own file is left out
            row = int(sample_row)
            q, w, h = self.E[row], int(self.meta.loc[row, "width"]), int(self.meta.loc[row, "height"])
            own_photo, md5 = row, self.meta.loc[row, "md5"]
        elif md5s:                                                             # several photos of one object: one fingerprint
            vs = [self.vec_of({"md5": m}) for m in md5s]
            for m, v in zip(md5s, vs):
                if v[3] is not None:
                    g_in += 1
                elif self.clip_cache.get(m) is not None:
                    g_items.append((v[0], self.clip_cache[m], self.qual_cache.get(m, [])))
            qs_head = [v[0] for v in vs]
            qc_head = [self.clip_cache.get(m) for m in md5s]
            q = l2(np.mean([v[0] for v in vs], axis=0))
            w, h, row = vs[0][1], vs[0][2], None
            md5 = hashlib.md5("".join(md5s).encode()).hexdigest()
        else:
            md5, q, w, h, row = self.embed_cached(data)
            qc_head = [self.clip_cache.get(md5)]
            if row is not None:
                g_in = 1                                                       # the very same file is in the collection
            elif self.clip_cache.get(md5) is not None:
                g_items.append((q, self.clip_cache[md5], self.qual_cache.get(md5, [])))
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
        top = np.argpartition(-S, 5)[:5]
        top = top[np.argsort(-S[top])]
        rows = pd.DataFrame({"neighbor_artifact_key": [self.keys[i] for i in top], "similarity": [float(S[i]) for i in top]})
        res, text = self.T.explain(self.gold, rows, self.calib, truth=None, n_collection=len(self.O))

        top1 = float(S[top[0]])
        if exact_key is not None:
            verdict = dict(kind="exact", sim=1.0)
        else:
            rate, n, lo = self.same_object_rate(top1)
            kind = "unusual" if top1 < self.unusual_below else "strong" if top1 >= 0.95 else "good" if top1 >= 0.90 else "similar"
            verdict = dict(kind=kind, sim=top1, same_object_rate=rate, n=n, band_from=lo, unusual_below=self.unusual_below)
        gate = self.gate_result(g_items, verdict["kind"], n_in=g_in, seed=g_seed)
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
        if self.head is not None and own_photo is None and exact_key is None and g_in == 0:     # a photo the model has never seen
            try:
                head = self.head.answer(qs_head if qs_head is not None else [q], qc_head)
            except Exception as ex:
                print("trained head failed: %s: %s" % (type(ex).__name__, ex), flush=True)
        if head:
            try:
                self.one_answer(res, head, [self.keys[i] for i in top])
                head = None                                                      # everything the model says is in res["guesses"] now
            except Exception as ex:
                print("one answer failed (the two blocks are shown instead): %s: %s" % (type(ex).__name__, ex), flush=True)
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

    ONE_FIELDS = (("era", "era", "Period"), ("type", "type", "Object type"), ("material", "medium", "Material"), ("site", "site", "Findspot (closest to)"))

    def one_answer(self, res, head, keys):
        """ONE answer per line: the trained model's (it already holds a vote of the nearest photos; merging in the vote of the five closest objects
        did not make it better on lots held out). The five closest objects stay as the evidence: how many of them agree, and the sentences under 'Why'."""
        new, why = {}, []
        for task, f, noun in self.ONE_FIELDS:
            h = head.get(task)
            if not h or not h.get("top"):
                continue
            t1 = h["top"][0]
            labs = [self.head.label_of(task, [r for r in self.photos_of.get(k, []) if self.valid[r]]) for k in keys]
            have, agree = sum(1 for l in labs if l is not None), sum(1 for l in labs if l == t1["value"])
            acc = h.get("measured")
            lvl = "low" if acc is None else "high" if acc >= 0.8 else "fair" if acc >= 0.6 else "low"
            new[f] = dict(value=t1["value"], agree=agree, of=len(keys), with_value=have, measured_accuracy=acc, confidence=lvl, source="model", p=t1["p"], top=h["top"])
            s = "%s: %s (%d%% sure)." % (noun, t1["value"], round(100 * t1["p"]))
            if acc is not None:
                s += " Answers this sure were right %d%% of the time in our tests." % round(100 * acc)
            nn_ = noun.split(" (")[0].lower()
            s += (" %d of the %d closest object%s with a recorded %s agree." % (agree, have, "" if have == 1 else "s", nn_)) if have else (" None of the %d closest objects has a recorded %s." % (len(keys), nn_))
            if acc is None or acc < 0.5:
                s += " Treat it as a hint only."
            why.append(s)
        if not new:
            return
        res["guesses"] = dict(res["guesses"], **new)
        res["why"] = why
        if "era" in new:
            res["about_period"] = self.T.period_facts(self.gold, new["era"]["value"])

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
        if look and self.can_search_text():                                    # "what it looks like": the objects whose photos are closest to these words (the best LOOK_MAX)
            tv = self.clip_text(look)
            scores = (self.Oc @ tv)[self.cat_obj]
            idx = idx[np.argsort(-scores[idx], kind="stable")][:self.LOOK_MAX]
        elif sort == "title":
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

    # ---- the measured numbers (the Reliability screen)
    RETRIEVAL_FALLBACK = [
        ("clip-b16:emb", .4789, .5927, .6308, .5324), ("dinov2-small:cls", .5219, .6326, .6668, .5729), ("dinov2-small:mean", .5315, .643, .676, .5829),
        ("dinov2-small:cls+mean", .5372, .6498, .6826, .5891), ("dinov2-base:cls", .5292, .631, .6646, .5764), ("dinov2-base:mean", .5425, .6457, .6757, .5902),
        ("dinov2-base:cls+mean", .5463, .6521, .6832, .5951), ("dinov2-large:cls", .5235, .6251, .6586, .5705), ("dinov2-large:mean", .527, .6309, .6645, .5754),
        ("dinov2-large:cls+mean", .5392, .6438, .6784, .5877)]

    def reliability(self):
        rows, n_q = [], 27907
        emb_dir = os.path.dirname(self.a.emb or os.path.join(self.a.root, "embeddings", "dinov2-base.npz"))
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
        if not rows:
            rows = list(self.RETRIEVAL_FALLBACK)
        rows.sort(key=lambda r: r[1])
        return clean(dict(
            retrieval=[dict(name=r[0], r1=r[1], r5=r[2], r10=r[3], mrr=r[4], chosen=(r[0] == "dinov2-base:cls+mean")) for r in rows], n_queries=n_q,
            same_bins=[dict(lo=a, hi=b, rate=c, n=n) for a, b, c, n in self.same_bins], unusual_below=self.unusual_below,
            gate=dict(self.gate_status(), groups=self.gate_groups, ablation=self.gate_abl),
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
        if self.gate == "mock":
            return dict(on=True, mock=True)
        i = self.gate.info
        return dict(on=True, t=self.gate.t, built=i.get("built"), rows_pos=i.get("rows_pos"), rows_neg=i.get("rows_neg"))

    def status(self):
        museums = self.gold.loc[self.gold["artifact_key"].isin([k for k in self.keys if k is not None]), "museum_name"].value_counts()
        museums = museums.iloc[sorted(range(len(museums)), key=lambda i: museum_rank(museums.index[i]))]     # same order everywhere: the Louvre last
        return dict(model="DINOv2-base", fingerprint="cls + mean", device=self.gpu, gate=self.gate_status(), objects=int(len(self.O)), photos=int(self.valid.sum()),
                    museums={k: int(v) for k, v in museums.items()}, unusual_below=self.unusual_below, same_bins=self.same_bins,
                    head=(dict(tasks=sorted(self.head.m["tasks"]), built=self.head.m.get("built")) if self.head is not None else None),
                    text_search=bool(self.can_search_text()),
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
                return self.json(clean(Handler.ask.handle(json.loads(body), lambda data: e.analyze(data=data), lister=e.catalog_items, eras=e.eras)))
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
    ap.add_argument("--emb", default=r"D:\data\bronze\embeddings_all\dinov2-base.npz", help="DINOv2-base fingerprints of Met + Cleveland + Louvre (made by Embed-Images.py and joined by Merge-Embeddings.py)")
    ap.add_argument("--flat", default=r"C:\Users\ebrahem\OneDrive\Desktop\egyptain lakehouse\2_Flattened_Gold_Layer_Dataset\gold_flat_artifact.csv")
    ap.add_argument("--out", default=r"D:\gold_app\image_model_output_v3", help="folder with object_neighbors_top5.csv and tutor_calibration.json")
    ap.add_argument("--gate", default=r"D:\gold_app\gate_output_v2\egypt_gate.npz", help="the Egyptian check (version 2, made by Train-EgyptGate2.py; the viewer runs without it, with the check OFF)")
    ap.add_argument("--no-gate", action="store_true", help="switch the Egyptian check off")
    ap.add_argument("--credits", default="", help="Louvre photo credits (default: <root>\\louvre_photos\\louvre_image_credits.csv; the download log in the same folder is read too)")
    ap.add_argument("--clip-emb", default=r"D:\data\bronze\embeddings_all_clip\clip-l14.npz", help="CLIP-L/14 fingerprints of the same photos (Embed-Images.py --model clip-l14, merged by Merge-Embeddings.py): turns on 'search by what it looks like'")
    ap.add_argument("--head", default=r"D:\gold_app\image_head_output\image_head_final.joblib", help="the period / kind / findspot model made by Train-ImageHead.py (optional)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--ask-code", default=r"D:\gold_app\assistant", help="folder with the assistant's code (ask_api.py, ask_engine.py, ...)")
    ap.add_argument("--ask-out", default=r"D:\gold_app\assistant\data", help="the assistant's data folder (cards.jsonl, claim_lexicon.json)")
    ap.add_argument("--ask-url", default="http://127.0.0.1:8770", help="the model server (model_server.py); without it the Ask screen runs in demo mode")
    ap.add_argument("--no-ask", action="store_true", help="do not load the assistant (the Ask screen then says it is off)")
    ap.add_argument("--cpu", action="store_true", help="keep the photo models on the processor, so the graphics card is free for the assistant's language model")
    ap.add_argument("--lite", action="store_true", help="lighter start: photo questions still work (DINOv2), but the CLIP model, the Egyptian check, 'what it looks like' search and the trained head are not loaded")
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--mock", action="store_true", help="test the interface without the model (do not use for the doctor)")
    a = ap.parse_args()
    if a.cpu:
        os.environ["CUDA_VISIBLE_DEVICES"] = "-1"                                # must be set before torch is imported (the engine does that)
    Handler.engine = Engine(a)
    Handler.ask, Handler.ask_why = load_ask(a)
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
