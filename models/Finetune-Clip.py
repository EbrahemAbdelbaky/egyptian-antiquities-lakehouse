#!/usr/bin/env python3
r"""
Finetune-Clip.py     (Python 3.8+; torch, transformers, pillow, numpy, pandas, scikit-learn.  Nothing is downloaded.)

[Egyptian check] Can the check get better if the big CLIP model (L/14) is allowed to LEARN from our photos?
Until now the model's fingerprints were used as they are.  Here the LAST blocks of its image tower are trained
(everything else stays frozen) so that the "description match" -- the same number Z the check uses today: how much of
the CLIP probability falls on the Egyptian descriptions instead of the other 126 descriptions -- separates Egyptian
museum pieces from other things better.  The 246 written descriptions stay exactly as they are.

WHAT IS TRAINED ON, WHAT IS HELD OUT  (the whole point: nothing the model is judged on is seen in training)
  trained on   Egyptian: Met + Cleveland photos       not Egyptian: the 16 catalogue groups (Greek & Roman, Near Eastern, ...)
  held out     Egyptian: the LOUVRE photos            (a museum the model never saw)
               Egyptian + not Egyptian: ALL Commons web photos (a different kind of photo, 13 groups)
               web photos that nearly duplicate a training photo are left out of the test (--exclude-csv)

SAFETY AGAINST "LEARNING THE MUSEUM'S PHOTO STYLE" (which is what broke the first trained check on a new museum)
  * only the last --train-blocks blocks, a small learning rate, few steps
  * random crops, flips, colour changes, grey, blur on every training photo
  * after training the new weights are MIXED with the original ones (alpha = 0 original ... 1 fully trained);
    the report shows every alpha, so you can see whether a mix generalises better than the full change (WiSE-FT)

RUN (PowerShell).  Close the Viewer first (the graphics card needs the memory).
    py -3.14 D:\gold_app\Finetune-Clip.py --check-data      only count and check the photo files (no model, 10 s)
    py -3.14 D:\gold_app\Finetune-Clip.py --smoke           2-minute test of everything (tiny numbers, tells the speed)
    py -3.14 D:\gold_app\Finetune-Clip.py                   the real run

Writes to --out:  finetune_report.md   finetune_scores.csv   finetune_train_log.csv   clip_l14_finetuned.pt (only the trained tensors)
"""
import argparse
import csv
import importlib.util
import math
import os
import sys
import time

import numpy as np
import pandas as pd

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

try:
    from PIL import Image, ImageEnhance, ImageFilter, ImageOps
except ImportError:
    print("Pillow is missing. Run:  pip install pillow")
    sys.exit(1)

try:
    import torch
    from torch.utils.data import DataLoader, Dataset
except ImportError:                                  # lets the data and metric functions be tested without torch
    torch, DataLoader, Dataset = None, None, object

HERE = os.path.dirname(os.path.abspath(__file__))
CLIP_NAME = "clip-l14"


def load_embed_module():
    p = os.path.join(HERE, "Embed-Images.py")
    if not os.path.exists(p):
        raise SystemExit("Embed-Images.py must be next to this script (%s)." % HERE)
    spec = importlib.util.spec_from_file_location("EmbedModule", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


# =========================================================================== data (no torch needed)
def read_index(path):
    return pd.read_csv(path, encoding="utf-8-sig", dtype={"object_key": str, "md5": str})


def good_rows(ix):
    md5 = ix["md5"].fillna("").astype(str).values
    obj = (ix["museum"].astype(str) + "|" + ix["object_key"].astype(str)).values
    shared = pd.Series(md5).map(pd.Series(obj).groupby(md5).nunique()).values > 1          # the same file under several objects: not used
    return (ix["ok"].astype(int).values == 1) & (md5 != "") & ~shared


def build_data(a):
    """Returns dict: train_pos, train_neg, val_pos, val_neg (DataFrames: file, unit), test (DataFrame: file, unit, truth), notes (list of text)."""
    rng = np.random.default_rng(a.seed)
    notes = []
    ex = read_index(os.path.join(a.egypt, CLIP_NAME + "_index.csv"))
    ex = ex[good_rows(ex)].copy()
    ex["unit"] = ex["museum"].astype(str)
    ex["obj"] = ex["museum"].astype(str) + "|" + ex["object_key"].astype(str)
    ng = read_index(os.path.join(a.gate, CLIP_NAME + "_index.csv"))
    ng = ng[(ng["ok"].astype(int).values == 1) & (ng["md5"].fillna("").astype(str).values != "")].copy()
    ng["unit"] = ng["museum"].astype(str)
    wb = read_index(os.path.join(a.web, CLIP_NAME + "_index.csv"))
    wb = wb[(wb["ok"].astype(int).values == 1) & (wb["md5"].fillna("").astype(str).values != "")].copy()
    wb["unit"] = wb["museum"].astype(str)

    pos_all = ex[ex["unit"].isin(a.train_museums)]
    test_pos = ex[ex["unit"].isin(a.test_museums)][["file", "unit"]].assign(truth="yes")
    # a validation slice of the TRAINING sources, held out by object (only to watch the training; these sources are seen, so it is optimistic)
    objs = np.array(sorted(set(pos_all["obj"])))
    val_objs = set(rng.choice(objs, max(1, int(len(objs) * a.val_frac)), replace=False))
    is_val_p = pos_all["obj"].isin(val_objs).values
    neg_idx = np.arange(len(ng))
    val_n = set(rng.choice(neg_idx, max(1, int(len(ng) * a.val_frac)), replace=False))
    is_val_n = np.array([i in val_n for i in neg_idx])
    train_pos, val_pos = pos_all[~is_val_p][["file", "unit"]], pos_all[is_val_p][["file", "unit"]]
    train_neg, val_neg = ng[~is_val_n][["file", "unit"]], ng[is_val_n][["file", "unit"]]

    web = wb[wb["unit"].str.startswith(a.yes_prefix) | wb["unit"].str.startswith(a.no_prefix)][["file", "unit"]].copy()
    web["truth"] = np.where(web["unit"].str.startswith(a.yes_prefix), "yes", "no")
    if a.exclude_csv and os.path.exists(a.exclude_csv):
        bad = set(pd.read_csv(a.exclude_csv, encoding="utf-8-sig")["file"].astype(str))
        n0 = len(web)
        web = web[~web["file"].astype(str).isin(bad)]
        notes.append("web photos left out of the test because they nearly duplicate a training photo: %d of %d" % (n0 - len(web), n0))
    elif a.exclude_csv:
        notes.append("WARNING: --exclude-csv %s not found: near-duplicates of training photos stay in the web test" % a.exclude_csv)
    keep_units = web["unit"].value_counts()
    web = web[web["unit"].isin(keep_units[keep_units >= a.min_group].index)]
    test = pd.concat([test_pos, web], ignore_index=True)

    if a.smoke or a.limit:
        n = a.limit or 40
        sub = lambda d, k: d.sample(min(k, len(d)), random_state=a.seed)
        train_pos, train_neg, val_pos, val_neg = sub(train_pos, n), sub(train_neg, n), sub(val_pos, max(8, n // 4)), sub(val_neg, max(8, n // 4))
        test = pd.concat([sub(g, max(6, n // 5)) for _, g in test.groupby("unit")], ignore_index=True)
    # keep only the photos whose file is really there
    sets = dict(train_pos=train_pos, train_neg=train_neg, val_pos=val_pos, val_neg=val_neg, test=test)
    miss = {}
    for nm in list(sets):
        have = np.array([os.path.exists(f) for f in sets[nm]["file"].values], dtype=bool)
        miss[nm] = int((~have).sum())
        sets[nm] = sets[nm][have].reset_index(drop=True)
    if any(miss.values()):
        notes.append("photo files not found on disk (skipped): %s" % {k: v for k, v in miss.items() if v})
    sets["notes"] = notes
    return sets


# =========================================================================== one photo -> array (with or without random changes)
def letterbox(im, size, mean, std):
    """PIL RGB image -> float32 (3,size,size), the same letterbox as Embed-Images.preprocess (no cropping, padding = 0 after normalisation)."""
    w0, h0 = im.size
    scale = size / float(max(w0, h0))
    nw, nh = max(1, int(round(w0 * scale))), max(1, int(round(h0 * scale)))
    im = im.resize((nw, nh), Image.BICUBIC)
    arr = (np.asarray(im, dtype=np.float32) / 255.0 - np.array(mean, np.float32)) / np.array(std, np.float32)
    canvas = np.zeros((size, size, 3), np.float32)
    y, x = (size - nh) // 2, (size - nw) // 2
    canvas[y:y + nh, x:x + nw] = arr
    return canvas.transpose(2, 0, 1)


def augment(im, rng):
    """Random crop (45-100% of the area), flip (30%), brightness / contrast / colour, grey (10%), blur (20%)."""
    w, h = im.size
    if min(w, h) >= 16:
        area = w * h * rng.uniform(0.45, 1.0)
        ar = math.exp(rng.uniform(math.log(3 / 4), math.log(4 / 3)))
        cw, ch = min(w, max(8, int(round(math.sqrt(area * ar))))), min(h, max(8, int(round(math.sqrt(area / ar)))))
        x0, y0 = int(rng.integers(0, w - cw + 1)), int(rng.integers(0, h - ch + 1))
        im = im.crop((x0, y0, x0 + cw, y0 + ch))
    if rng.random() < 0.3:
        im = ImageOps.mirror(im)
    for enh in (ImageEnhance.Brightness, ImageEnhance.Contrast, ImageEnhance.Color):
        im = enh(im).enhance(float(rng.uniform(0.75, 1.25)))
    if rng.random() < 0.1:
        im = ImageOps.grayscale(im).convert("RGB")
    if rng.random() < 0.2:
        im = im.filter(ImageFilter.GaussianBlur(float(rng.uniform(0.3, 1.2))))
    return im


def load_pil(path):
    im = Image.open(path)
    im = ImageOps.exif_transpose(im)
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, mask=im.split()[-1])
        return bg
    return im.convert("RGB")


# =========================================================================== metrics (no torch needed)
def auroc(y, s):
    from sklearn.metrics import roc_auc_score
    return float(roc_auc_score(y, s)) if len(set(y)) == 2 else float("nan")


def unit_metrics(z, unit, truth):
    """z: score per photo (higher = more Egyptian); unit, truth ('yes' / 'no') per photo.  Every unit counts the same.
    The cut-off is the best balanced one ON THIS SET, the same rule for every model, so models are compared fairly."""
    z, unit, truth = np.asarray(z, float), np.asarray(unit), np.asarray(truth)
    ok = np.isfinite(z)
    z, unit, truth = z[ok], unit[ok], truth[ok]
    yes_u = sorted(u for u in set(unit) if (truth[unit == u] == "yes").all())
    no_u = sorted(u for u in set(unit) if (truth[unit == u] == "no").all())
    pairs = [auroc(np.r_[np.ones((unit == a).sum()), np.zeros((unit == b).sum())], np.r_[z[unit == a], z[unit == b]]) for a in yes_u for b in no_u]
    grid = np.unique(np.quantile(z, np.linspace(0.005, 0.995, 400)))
    rec = lambda th, us: float(np.mean([(z[unit == u] >= th).mean() for u in us]))
    spc = lambda th, us: float(np.mean([(z[unit == u] < th).mean() for u in us]))
    bal = np.array([0.5 * (rec(t, yes_u) + spc(t, no_u)) for t in grid])
    t = float(grid[int(np.argmax(bal))])

    def rej_at(target):
        best = 0.0
        for g in grid:
            if rec(g, yes_u) >= target:
                best = max(best, spc(g, no_u))
        return best
    per = {u: (rec(t, [u]) if u in yes_u else spc(t, [u])) for u in yes_u + no_u}
    return dict(auroc=float(np.nanmean(pairs)), t=t, accepted=rec(t, yes_u), rejected=spc(t, no_u), balanced=float(bal.max()),
                rej85=rej_at(0.85), rej90=rej_at(0.90), per_unit=per, yes_units=yes_u, no_units=no_u)


def write_report(path, M, alphas, notes, cfg, log_rows, data_counts):
    L = ["# Fine-tuning the big CLIP model for the Egyptian check: results", "",
         "Built %s. The model was trained on %s; the numbers below are measured ONLY on photos it never saw: %s." % (
             time.strftime("%Y-%m-%d %H:%M"), cfg["train_desc"], cfg["test_desc"]), "",
         "alpha = how much of the trained change is applied (0 = the original model, 1 = fully trained). 'cut-off' = the best balanced cut-off on this test set, "
         "the same rule for every row, so the rows can be compared; it is not the cut-off the Viewer would use.", ""]
    for n in notes:
        L.append("* " + n)
    L += ["", "## Data", "", "| set | photos |", "|---|---|"] + ["| %s | %s |" % (k, v) for k, v in data_counts.items()]
    base = M[alphas[0]]
    L += ["", "## Result: does training help? (Z alone = the description match)", "",
          "| alpha | pairwise AUROC | Egyptian accepted | non-Egyptian rejected | balanced | rejected when 85% of Egyptian are accepted | when 90% are accepted |", "|---|---|---|---|---|---|---|"]
    for al in alphas:
        m = M[al]
        L.append("| %s%s | %.3f | %.1f%% | %.1f%% | **%.1f%%** | %.1f%% | %.1f%% |" % (
            "%.2f" % al, " (original model)" if al == alphas[0] else "", m["auroc"], 100 * m["accepted"], 100 * m["rejected"], 100 * m["balanced"], 100 * m["rej85"], 100 * m["rej90"]))
    best = max(alphas, key=lambda al: M[al]["auroc"])
    d = M[best]["auroc"] - base["auroc"]
    L += ["", "Best alpha by AUROC: **%.2f** (%+.3f AUROC, %+.1f points balanced against the original model). "
          "Picking the best alpha on the test set is slightly optimistic; if the gain is only a point or two, treat it as no gain." % (best, d, 100 * (M[best]["balanced"] - base["balanced"]))]
    L += ["", "## Per group (right answers at each alpha's own best cut-off)", "", "| group | right answer | " + " | ".join("alpha %.2f" % al for al in alphas) + " |", "|---|---|" + "---|" * len(alphas)]
    for u in base["yes_units"] + base["no_units"]:
        L.append("| %s | %s | %s |" % (u, "egyptian" if u in base["yes_units"] else "outside", " | ".join("%.1f%%" % (100 * M[al]["per_unit"][u]) for al in alphas)))
    if log_rows:
        L += ["", "## Training curve (photos of the training sources, held out by object: optimistic, only to watch the training)", "", "| step | loss | validation AUROC |", "|---|---|---|"]
        L += ["| %d | %s | %.3f |" % (r["step"], ("%.4f" % r["loss"]) if r["loss"] == r["loss"] else "", r["val_auroc"]) for r in log_rows]
    L += ["", "## How to read this", "",
          "* Compare each alpha with the original (first row). A gain that holds on BOTH the Louvre (a new museum) and the web photos (a new kind of photo) is real.",
          "* If alpha = 1 is better than the original on the catalogue validation but not here, the model learned the catalogue photo style: use a smaller alpha or do not use it.",
          "* This is the description match alone. The check also uses the closeness to the collection, which adds about one more point.", ""]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(L))
    return "\n".join(L)


# =========================================================================== torch part
class Photos(Dataset):
    def __init__(self, files, labels, size, mean, std, train, seed, EI):
        self.files, self.labels, self.size, self.mean, self.std, self.train, self.seed, self.EI = list(files), list(labels), size, mean, std, train, seed, EI
        self.calls = 0

    def __len__(self):
        return len(self.files)

    def __getitem__(self, i):
        try:
            if self.train:
                self.calls += 1
                rng = np.random.default_rng([self.seed, int(i), self.calls])
                arr = letterbox(augment(load_pil(self.files[i]), rng), self.size, self.mean, self.std)
            else:
                with open(self.files[i], "rb") as f:
                    arr = self.EI.preprocess(f.read(), self.size, self.mean, self.std)[0]
            return torch.from_numpy(arr), float(self.labels[i]), i, 1
        except Exception:
            return torch.zeros(3, self.size, self.size), float(self.labels[i]), i, 0


class StepBatches:
    """`steps` batches; each has batch/2 Egyptian photos (museums count the same) and batch/2 others (groups count the same)."""
    def __init__(self, pos_units, neg_units, batch, steps, seed):
        self.pos_by = [np.flatnonzero(pos_units == u) for u in sorted(set(pos_units))]
        self.neg_by = [np.flatnonzero(neg_units == u) + len(pos_units) for u in sorted(set(neg_units))]
        self.batch, self.steps, self.seed = batch, steps, seed

    def __len__(self):
        return self.steps

    def __iter__(self):
        rng = np.random.default_rng(self.seed)
        h = self.batch // 2
        for _ in range(self.steps):
            pu = [self.pos_by[k] for k in rng.integers(0, len(self.pos_by), h)]
            nu = [self.neg_by[k] for k in rng.integers(0, len(self.neg_by), self.batch - h)]
            yield [int(rng.choice(g)) for g in pu] + [int(rng.choice(g)) for g in nu]


def image_features(model, x):
    out = model.get_image_features(pixel_values=x)
    if not torch.is_tensor(out):                                   # newer transformers may return an object (same handling as Embed-Images.py)
        out = out.image_embeds if getattr(out, "image_embeds", None) is not None else out.pooler_output
    return out


def z_logit(feat, T, pos, scale):
    """The description match, as a logit: log P(Egyptian descriptions) - log P(other descriptions), softmax over all 246."""
    s = scale * (torch.nn.functional.normalize(feat.float(), dim=-1) @ T.T)
    return torch.logsumexp(s[:, pos], 1) - torch.logsumexp(s[:, ~pos], 1)


def score_files(model, files, T, pos, scale, EI, device, mean, std, batch, workers, tag=""):
    ds = Photos(files, [0] * len(files), 224, mean, std, False, 0, EI)
    dl = DataLoader(ds, batch_size=batch, num_workers=workers, shuffle=False, pin_memory=(device == "cuda"))
    out = np.full(len(files), np.nan, np.float32)
    t0, done = time.time(), 0
    model.eval()
    for x, _, idx, okf in dl:
        with torch.no_grad():
            with torch.autocast(device_type="cuda", dtype=torch.float16, enabled=(device == "cuda")):
                feat = image_features(model, x.to(device))
            z = z_logit(feat, T, pos, scale).float().cpu().numpy()                  # the maths of the description match in full precision
        for j, i in enumerate(idx.tolist()):
            out[i] = z[j] if int(okf[j]) == 1 else np.nan
        done += len(idx)
        if tag and (done % (batch * 20) < batch or done == len(files)):
            print("    %s %d / %d  (%.0f photos/s)" % (tag, done, len(files), done / max(1e-6, time.time() - t0)), flush=True)
    return out


def main():
    ap = argparse.ArgumentParser(description="Fine-tune the last blocks of CLIP-L/14 for the Egyptian check; Louvre and all web photos are held out.")
    ap.add_argument("--egypt", default=r"D:\data\bronze\embeddings_zs_sample", help="folder with clip-l14_index.csv of the Egyptian photos (Met, Cleveland, Louvre)")
    ap.add_argument("--gate", default=r"D:\data\gate\embeddings", help="folder with clip-l14_index.csv of the non-Egyptian catalogue photos")
    ap.add_argument("--web", default=r"D:\data\gate\embeddings_web", help="folder with clip-l14_index.csv of the Commons web photos")
    ap.add_argument("--prompts", default=r"D:\data\gate\prompt_bank_l14.npz")
    ap.add_argument("--exclude-csv", default=r"D:\data\gate\web_exclude.csv", help="web photos that nearly duplicate a training photo: left out of the test")
    ap.add_argument("--out", default=r"D:\gold_app\finetune_out")
    ap.add_argument("--train-museums", nargs="*", default=["met", "cleveland"])
    ap.add_argument("--test-museums", nargs="*", default=["louvre"])
    ap.add_argument("--yes-prefix", default="web_egypt")
    ap.add_argument("--no-prefix", default="web_other")
    ap.add_argument("--min-group", type=int, default=20)
    ap.add_argument("--train-blocks", type=int, default=6, help="how many of the 24 image blocks (from the end) are trained")
    ap.add_argument("--steps", type=int, default=1500)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--lr", type=float, default=1e-5)
    ap.add_argument("--wd", type=float, default=0.05)
    ap.add_argument("--scale", type=float, default=50.0, help="CLIP logit scale of the description match (the check uses 50)")
    ap.add_argument("--alphas", type=float, nargs="*", default=[0.0, 0.5, 1.0])
    ap.add_argument("--val-frac", type=float, default=0.08)
    ap.add_argument("--val-every", type=int, default=250)
    ap.add_argument("--workers", type=int, default=0, help="0 = read photos in the main process (Windows: more workers can fail with a paging-file error)")
    ap.add_argument("--eval-batch", type=int, default=32)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--smoke", action="store_true", help="tiny run of everything, to test and to measure the speed")
    ap.add_argument("--limit", type=int, default=0, help="use only this many photos per training set (quick tests)")
    ap.add_argument("--check-data", action="store_true", help="only count the photos and check that the files exist")
    a = ap.parse_args()
    if a.smoke:
        a.steps, a.val_every, a.alphas = 12, 6, [0.0, 1.0]
    if not a.alphas or a.alphas[0] != 0.0:
        a.alphas = [0.0] + [x for x in a.alphas if x != 0.0]                    # alpha 0 (the original model) is always the first row
    os.makedirs(a.out, exist_ok=True)
    t0 = time.time()

    D = build_data(a)
    counts = {"train: Egyptian (%s)" % "+".join(a.train_museums): len(D["train_pos"]), "train: not Egyptian (catalogue groups)": len(D["train_neg"]),
              "watch the training: Egyptian / not Egyptian": "%d / %d" % (len(D["val_pos"]), len(D["val_neg"]))}
    for u, n in D["test"].groupby("unit").size().items():
        counts["TEST (never seen): %s" % u] = int(n)
    print("photos found:")
    for k, v in counts.items():
        print("  %-48s %s" % (k, v))
    for n in D["notes"]:
        print("  note:", n)
    if a.check_data:
        print("data check done (%.0f s)" % (time.time() - t0))
        return 0
    if torch is None:
        raise SystemExit("PyTorch is missing (it is what Embed-Images.py uses). Run the same python that ran Embed-Images.py.")
    if len(D["train_pos"]) < 8 or len(D["train_neg"]) < 8 or D["test"].empty:
        raise SystemExit("Too few photos found. Run with --check-data and look at the numbers above.")

    EI = load_embed_module()
    device = "cuda" if torch.cuda.is_available() else "cpu"
    if device == "cpu":
        print("WARNING: no GPU found by PyTorch: this will be far too slow. Stopping."); return 1
    print("device: GPU - %s" % torch.cuda.get_device_name(0), flush=True)
    torch.manual_seed(a.seed)
    pz = np.load(a.prompts, allow_pickle=False)
    T = torch.from_numpy(pz["text_emb"].astype(np.float32)).to(device)
    T = torch.nn.functional.normalize(T, dim=-1)
    pos = torch.from_numpy(pz["text_is_pos"].astype(bool)).to(device)
    family, model = EI.load_model(CLIP_NAME, device)
    mean, std = EI.MODELS[CLIP_NAME][2], EI.MODELS[CLIP_NAME][3]
    if T.shape[1] != model.config.projection_dim:
        raise SystemExit("The prompts have %d numbers per text, the model %d: the prompt bank must be made with clip-l14." % (T.shape[1], model.config.projection_dim))

    # ---- which tensors are trained
    n_layers = len(model.vision_model.encoder.layers)
    prefixes = ["vision_model.encoder.layers.%d." % i for i in range(n_layers - a.train_blocks, n_layers)] + ["vision_model.post_layernorm.", "visual_projection."]
    train_names = []
    for name, p in model.named_parameters():
        p.requires_grad = any(name.startswith(px) for px in prefixes)
        if p.requires_grad:
            train_names.append(name)
    params = [p for p in model.parameters() if p.requires_grad]
    n_tr = sum(p.numel() for p in params)
    if n_tr == 0:
        raise SystemExit("No tensor matched the names of the last image blocks (this version of transformers names them differently). First names: %s" % [n for n, _ in model.named_parameters()][:6])
    print("training the last %d of %d image blocks + final norm + projection: %.1f million numbers (everything else frozen)" % (a.train_blocks, n_layers, n_tr / 1e6), flush=True)
    theta0 = {n: p.detach().clone().cpu() for n, p in model.named_parameters() if p.requires_grad}

    # ---- data loaders
    tr_files = list(D["train_pos"]["file"]) + list(D["train_neg"]["file"])
    tr_labels = [1] * len(D["train_pos"]) + [0] * len(D["train_neg"])
    tr_units = np.array(list(D["train_pos"]["unit"]) + list(D["train_neg"]["unit"]))
    ds = Photos(tr_files, tr_labels, 224, mean, std, True, a.seed, EI)
    sampler = StepBatches(tr_units[:len(D["train_pos"])], tr_units[len(D["train_pos"]):], a.batch, a.steps, a.seed)
    dl = DataLoader(ds, batch_sampler=sampler, num_workers=a.workers, pin_memory=True)
    val_files = list(D["val_pos"]["file"]) + list(D["val_neg"]["file"])
    val_y = np.r_[np.ones(len(D["val_pos"])), np.zeros(len(D["val_neg"]))]

    use_bf16 = torch.cuda.is_bf16_supported()
    scaler = None
    if not use_bf16:
        try:
            scaler = torch.amp.GradScaler("cuda")
        except (AttributeError, TypeError):
            scaler = torch.cuda.amp.GradScaler()
    opt = torch.optim.AdamW(params, lr=a.lr, weight_decay=a.wd, betas=(0.9, 0.98))
    warm = max(1, int(0.05 * a.steps))
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min(1.0, (s + 1) / warm) * (0.1 + 0.9 * 0.5 * (1 + math.cos(math.pi * min(1.0, s / max(1, a.steps))))))

    def val_auroc():
        z = score_files(model, val_files, T, pos, a.scale, EI, device, mean, std, a.eval_batch, a.workers)
        ok = np.isfinite(z)
        return auroc(val_y[ok], z[ok])

    log_rows = []
    v0 = val_auroc()
    print("before training: validation AUROC %.3f" % v0, flush=True)
    log_rows.append(dict(step=0, loss=float("nan"), val_auroc=v0))
    model.eval()                                                     # CLIP has no dropout: eval() only keeps things fixed
    t1, seen, run_loss = time.time(), 0, []
    step = 0
    for x, y, idx, okf in dl:
        step += 1
        good = okf.bool().to(device)
        if int(good.sum()) < 2:                                     # (almost) the whole batch was unreadable
            continue
        x, y = x.to(device, non_blocking=True), y.float().to(device)
        with torch.autocast(device_type="cuda", dtype=(torch.bfloat16 if use_bf16 else torch.float16)):
            feat = image_features(model, x)
        z = z_logit(feat, T, pos, a.scale)
        loss = torch.nn.functional.binary_cross_entropy_with_logits(z[good], y[good])
        opt.zero_grad(set_to_none=True)
        if scaler is not None:
            scaler.scale(loss).backward(); scaler.unscale_(opt)
            torch.nn.utils.clip_grad_norm_(params, 1.0); scaler.step(opt); scaler.update()
        else:
            loss.backward(); torch.nn.utils.clip_grad_norm_(params, 1.0); opt.step()
        sched.step()
        run_loss.append(float(loss.item())); seen += len(idx)
        if step % 25 == 0 or step == a.steps:
            rate = seen / max(1e-6, time.time() - t1)
            print("  step %4d / %d   loss %.4f   %.1f photos/s   about %.0f min left   GPU memory %.1f GB" % (
                step, a.steps, np.mean(run_loss[-25:]), rate, (a.steps - step) * a.batch / max(rate, 1e-6) / 60, torch.cuda.max_memory_allocated() / 1e9), flush=True)
        if step % a.val_every == 0 or step == a.steps:
            v = val_auroc()
            log_rows.append(dict(step=step, loss=float(np.mean(run_loss[-a.val_every:])), val_auroc=v))
            print("  step %4d: validation AUROC %.3f (before training %.3f)" % (step, v, v0), flush=True)
    theta1 = {n: p.detach().clone().cpu() for n, p in model.named_parameters() if p.requires_grad}
    torch.save(theta1, os.path.join(a.out, "clip_l14_finetuned.pt"))
    pd.DataFrame(log_rows).to_csv(os.path.join(a.out, "finetune_train_log.csv"), index=False)
    print("trained in %.1f min; weights saved." % ((time.time() - t1) / 60), flush=True)

    # ---- the held-out test, for every alpha (mix of original and trained weights)
    named = dict(model.named_parameters())
    test_files = list(D["test"]["file"])
    scores = {}
    for al in a.alphas:
        with torch.no_grad():
            for n in train_names:
                named[n].copy_((theta0[n] + al * (theta1[n] - theta0[n])).to(device))
        print("testing alpha = %.2f on %d held-out photos ..." % (al, len(test_files)), flush=True)
        scores[al] = score_files(model, test_files, T, pos, a.scale, EI, device, mean, std, a.eval_batch, a.workers, tag="alpha %.2f" % al)
    M = {al: unit_metrics(scores[al], D["test"]["unit"].values, D["test"]["truth"].values) for al in a.alphas}
    out = D["test"].copy()
    for al in a.alphas:
        out["z_alpha_%.2f" % al] = scores[al]
    out.to_csv(os.path.join(a.out, "finetune_scores.csv"), index=False, encoding="utf-8-sig")
    cfg = dict(train_desc="Egyptian photos of %s and the %d catalogue photos of other things (%d steps of %d, last %d blocks, lr %g)" % (
        " + ".join(a.train_museums), len(D["train_neg"]), a.steps, a.batch, a.train_blocks, a.lr),
        test_desc="the %s photos (a museum it never saw) and the Commons web photos" % " + ".join(a.test_museums))
    txt = write_report(os.path.join(a.out, "finetune_report.md"), M, a.alphas, D["notes"], cfg, log_rows, counts)
    print("\n" + txt)
    print("\nDone in %.1f min. Report: %s" % ((time.time() - t0) / 60, os.path.join(a.out, "finetune_report.md")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
