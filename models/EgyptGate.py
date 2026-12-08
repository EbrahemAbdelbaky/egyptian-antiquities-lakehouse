#!/usr/bin/env python3
r"""
EgyptGate.py   (numpy only - no torch, no sklearn)

The "is this an Egyptian museum piece?" check, as a small module the Viewer imports.
Train-EgyptGate.py learns it and saves egypt_gate.npz; this file only APPLIES it.

VERSION 2 (Train-EgyptGate2.py) keeps only B and D, with a big CLIP model (L/14) and ~250 descriptions: the trained checks A and C
learned how a museum takes photographs and failed on a museum they had not seen. A version-1 model file (with A and C) still loads.

Four independent signals look at one photo (version 1; version 2 uses only B and D):
  A  DINOv2 check      logistic model on the 1536-number DINOv2 fingerprint (the same one the Viewer already uses)
  B  CLIP zero-shot    does the photo look more like "an ancient Egyptian artifact" or like a Greek statue, a cat, a car ...?
  C  CLIP check        logistic model on the 512-number CLIP fingerprint
  D  collection        how close is the photo to the nearest pieces of OUR collection (top-1 and mean of top-5 similarity)
A small stacker combines them into one probability p, and ONE threshold t makes the answer - there is no "unsure":
  p >= t               "egyptian"   looks like an Egyptian museum piece
  p <  t               "outside"    does not look like one
"""
import json

import numpy as np

SIGNALS = ["A_dino", "B_zeroshot", "C_clip", "D_top1", "D_top5"]


def l2(x, axis=-1):
    x = np.asarray(x, np.float32)
    return x / np.maximum(np.linalg.norm(x, axis=axis, keepdims=True), 1e-9)


def sigmoid(z):
    return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))


def logit(p, eps=1e-6):
    p = np.clip(p, eps, 1 - eps)
    return np.log(p / (1 - p))


def zero_shot(clip_l2, text_l2, is_pos, scale=100.0):
    """clip_l2 (n,512), text_l2 (P,512) -> (logit of P(egyptian), index of the closest prompt, softmax over prompts)."""
    z = scale * (clip_l2 @ text_l2.T)
    z = z - z.max(1, keepdims=True)
    e = np.exp(z)
    sm = e / e.sum(1, keepdims=True)
    p_pos = np.clip(sm[:, is_pos].sum(1), 1e-6, 1 - 1e-6)
    return logit(p_pos), sm.argmax(1), sm


def signal_matrix(model, dino_l2, clip_l2, top1, top5):
    """Returns (n,5) matrix of the raw signals, in the order of SIGNALS, plus the closest prompt index."""
    a = ((dino_l2 - model["a_mu"]) / model["a_sd"]) @ model["a_w"] + model["a_b"]
    c = ((clip_l2 - model["c_mu"]) / model["c_sd"]) @ model["c_w"] + model["c_b"]
    b, closest, _ = zero_shot(clip_l2, model["text_emb"], model["text_is_pos"], float(model["logit_scale"]))
    X = np.stack([a, b, c, np.asarray(top1, np.float32), np.asarray(top5, np.float32)], 1).astype(np.float32)
    return X, closest


def signal_matrix_v2(model, clip_l2, top1, top5):
    """Version 2: (n,3) matrix [description match logit, top-1 closeness, top-5 closeness] + the softmax over all descriptions."""
    b, closest, sm = zero_shot(clip_l2, model["text_emb"], model["text_is_pos"], float(model["logit_scale"]))
    X = np.stack([b, np.asarray(top1, np.float32), np.asarray(top5, np.float32)], 1).astype(np.float32)
    return X, closest, sm


def stack_probability(model, X, cols=None):
    cols = list(range(X.shape[1])) if cols is None else cols
    z = ((X[:, cols] - model["s_mu"][cols]) / model["s_sd"][cols]) @ model["s_w"] + model["s_b"]
    return sigmoid(z)


def outcome(p, t):
    return np.where(p >= t, "egyptian", "outside")


class Gate:
    def __init__(self, model):
        self.m = model
        self.prompts = [str(s) for s in model["prompts"]]
        if "t" in model:
            self.t = float(model["t"])
        else:                                            # a model file from the older two-threshold version: use the middle of its unsure zone
            self.t = float((float(model["t_lo"]) + float(model["t_hi"])) / 2)
        self.info = json.loads(str(model["meta_json"])) if "meta_json" in model else {}
        self.v2 = "a_w" not in model                     # version 2: no trained DINOv2 / CLIP checks
        self.clip_model = self.info.get("clip_model", "clip-b16")   # which CLIP model the Viewer must run on the query photo

    @staticmethod
    def load(path):
        z = np.load(path, allow_pickle=False)
        return Gate({k: z[k] for k in z.files})

    def predict(self, dino_l2, clip_l2, top1, top5):
        """One photo (or a batch). dino_l2 is the l2-normalised 1536-d Viewer fingerprint, clip_l2 the l2-normalised 512-d CLIP one."""
        d = np.atleast_2d(dino_l2)
        c = np.atleast_2d(clip_l2)
        ref = self.m["d1_ref"]
        if self.v2:
            X, closest, sm = signal_matrix_v2(self.m, c, np.atleast_1d(top1), np.atleast_1d(top5))
            p = stack_probability(self.m, X)
            kind = outcome(p, self.t)
            out = []
            for i in range(len(p)):
                top = np.argsort(-sm[i])[:8]                  # the Viewer shows the first few different ones
                out.append(dict(
                    p=float(p[i]), kind=str(kind[i]), t=self.t,
                    closest_prompt=self.prompts[int(closest[i])], closest_is_egyptian=bool(self.m["text_is_pos"][int(closest[i])]),
                    closest=[dict(prompt=self.prompts[int(j)], share=float(sm[i, j]), egyptian=bool(self.m["text_is_pos"][int(j)])) for j in top],
                    n_prompts=len(self.prompts),
                    signals=dict(zeroshot=float(sigmoid(X[i, 0])), top1=float(X[i, 1]), top5=float(X[i, 2]),
                                 top1_percentile=float(np.searchsorted(ref, X[i, 1]) / max(1, len(ref))))))
            return out
        X, closest = signal_matrix(self.m, d, c, np.atleast_1d(top1), np.atleast_1d(top5))
        p = stack_probability(self.m, X)
        kind = outcome(p, self.t)
        out = []
        for i in range(len(p)):
            out.append(dict(
                p=float(p[i]), kind=str(kind[i]), t=self.t,
                closest_prompt=self.prompts[int(closest[i])], closest_is_egyptian=bool(self.m["text_is_pos"][int(closest[i])]),
                signals=dict(
                    dino=float(sigmoid(X[i, 0])), zeroshot=float(sigmoid(X[i, 1])), clip=float(sigmoid(X[i, 2])),
                    top1=float(X[i, 3]), top5=float(X[i, 4]),
                    top1_percentile=float(np.searchsorted(ref, X[i, 3]) / max(1, len(ref))))))
        return out
