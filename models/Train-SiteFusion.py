#!/usr/bin/env python3
"""
Train-SiteFusion.py
===================
Excavation site from the PHOTO and the museum's RECORD together (Met + Cleveland + Louvre).

Why: the photo head (Train-ImageHead.py) finds the site of a new find lot about 47% of the time, the record alone (kind of object, period, material,
dynasty, name words) about as often.  They see different things, so together they should do better.  This script measures it, honestly:

    image only   the photo head (neural net + nearest-neighbour vote)
    record only  gradient-boosted trees on the record fields
    both         the trees get the record fields AND the photo head's answer

The photo head's answer that goes into 'both' is always made out-of-fold (the head that produced it never saw that object's lot), otherwise the trees
would learn to trust a head that has seen the answer.

Record fields used (the same safe set as Train-SiteModel.py): museum, kind of object (rules + the museum's own words), object name words, material words,
period words, era, years, dynasty numbers, ruler.  NOT used: the findspot fields themselves (site, region, locale, excavation, locus, latitude, longitude),
the accession year and the inventory number.

Test: 20% of the acquisition lots / inventory series held out (the 'grouped' test of Train-ImageHead.py), the same for the three rows above.

Run (PowerShell):
    py -3.14 D:\\gold_app\\Train-SiteFusion.py
    py -3.14 D:\\gold_app\\Train-SiteFusion.py --no-final        (only the test, no suggestions)
Needs: numpy, pandas, scikit-learn, joblib; Train-ImageHead.py in the same folder.  No GPU.
"""
import argparse
import importlib.util
import os
import re
import sys
import time
import warnings

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd
import joblib
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.feature_extraction.text import CountVectorizer
from sklearn.metrics import f1_score

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("imghead", os.path.join(HERE, "Train-ImageHead.py"))
IH = importlib.util.module_from_spec(spec)
spec.loader.exec_module(IH)
MUSEUMS = IH.MUSEUMS
WORD = r"[a-zA-Zàâçéèêëîïôûùüÿœ]{3,}"


# --------------------------------------------------------------------------- the record side
def record_table(gold_csv, titles_csv):
    g = pd.read_csv(gold_csv, encoding="utf-8-sig", dtype=str)
    g["museum"] = g["museum_name"].str.lower()
    tr = {}
    if titles_csv and os.path.exists(titles_csv):
        tr = pd.read_csv(titles_csv, encoding="utf-8-sig", dtype=str).drop_duplicates("title_fr").set_index("title_fr")["title_en"].to_dict()
    for c in ("object_name", "object_type", "medium", "period_text", "dynasty_text", "ruler_name"):
        g[c] = g[c].fillna("").replace({"Unknown": "", "(no ruler recorded)": ""})
    lou = g["museum"] == "louvre"
    for c in ("object_name", "object_type"):
        g.loc[lou, c] = g.loc[lou, c] + " " + g.loc[lou, c].map(lambda v: tr.get(v, ""))
    for c in ("begin_year", "end_year", "mid_year"):
        g[c] = pd.to_numeric(g[c], errors="coerce")
    nums = g["dynasty_text"].str.findall(r"\d+")
    g["dyn_min"] = nums.map(lambda l: float(l[0]) if len(l) else np.nan)
    g["dyn_max"] = nums.map(lambda l: float(l[-1]) if len(l) else np.nan)
    g["type_rule"] = [IH.coarse_type(m, (t + " " + n), c if isinstance(c, str) else "")
                      for m, t, n, c in zip(g["museum"], g["object_type"], g["object_name"], g["classification"].fillna(""))]
    keep = ["museum", "source_key", "object_name", "object_type", "medium", "period_text", "ruler_name", "era_name", "type_rule", "begin_year", "end_year", "mid_year", "dyn_min", "dyn_max"]
    return g[keep]


class RecordFeatures:
    """record fields -> numbers (categories as integer codes, words as 0/1 columns)"""
    CAT = ["museum", "type_rule", "era_name", "ruler_name"]
    TXT = {"object_name": 120, "object_type": 100, "medium": 100, "period_text": 60}
    NUM = ["begin_year", "end_year", "mid_year", "dyn_min", "dyn_max"]

    def fit(self, d):
        self.codes = {c: {v: i for i, v in enumerate(d[c].fillna("").value_counts().index[:120])} for c in self.CAT}
        self.cv = {c: CountVectorizer(lowercase=True, token_pattern=WORD, binary=True, min_df=25, max_features=mf).fit(d[c].fillna("")) for c, mf in self.TXT.items()}
        return self

    def transform(self, d):
        cols, names = [], []
        for c in self.CAT:
            cols.append(d[c].fillna("").map(lambda v: self.codes[c].get(v, len(self.codes[c]))).values.astype(np.float32))
            names.append(c)
        for c in self.NUM:
            cols.append(d[c].values.astype(np.float32))
            names.append(c)
        cols.append((d["end_year"] - d["begin_year"]).values.astype(np.float32))
        names.append("span")
        parts = [np.column_stack(cols)]
        for c, cv in self.cv.items():
            parts.append(cv.transform(d[c].fillna("")).toarray().astype(np.float32))
            names += ["%s:%s" % (c, w) for w in cv.get_feature_names_out()]
        X = np.hstack(parts)
        cat_mask = np.array([i < len(self.CAT) for i in range(X.shape[1])])
        return X, cat_mask, names


def make_trees(seed, cat_mask):
    return HistGradientBoostingClassifier(max_iter=200, learning_rate=0.06, max_leaf_nodes=15, min_samples_leaf=40, l2_regularization=1.0,
                                          early_stopping=True, validation_fraction=0.1, n_iter_no_change=12, categorical_features=cat_mask, random_state=seed)


# --------------------------------------------------------------------------- the photo side, out-of-fold
def object_probs(head, d, Xd):
    """the head's answer per OBJECT (mean over the photos), as a frame indexed by object"""
    P, _, _ = head.predict_proba(Xd)
    Po, first = IH.to_objects(P, d)
    return pd.DataFrame(Po, index=first.index)


def group_folds(d, k, rng):
    groups = d["grp"].unique()
    rng.shuffle(groups)
    per = d.drop_duplicates("obj").groupby("grp").size()
    load, fold_of = np.zeros(k), {}
    for g_ in sorted(groups, key=lambda x: -per[x]):                           # biggest lots first, always into the emptiest fold
        f = int(load.argmin())
        fold_of[g_] = f
        load[f] += per[g_]
    return d["grp"].map(fold_of).values


def oof_image_probs(d, Xd, classes, k, seed):
    """every object gets the answer of a head that was trained WITHOUT its lot"""
    rng = np.random.RandomState(seed)
    fold = group_folds(d, k, rng)
    parts = []
    for f in range(k):
        te = fold == f
        head = IH.Head(seed).fit(Xd[~te], d["site"].values[~te], classes)
        parts.append(object_probs(head, d[te], Xd[te]))
        print("    out-of-fold head %d/%d done" % (f + 1, k), flush=True)
    return pd.concat(parts)


def proba_full(model, X, n_class):
    P = np.zeros((len(X), n_class), np.float32)
    P[:, model.classes_] = model.predict_proba(X)
    return P


def metrics(P, y_idx, classes, museum, tag, base):
    pred = P.argmax(1)
    top3 = np.mean([y in np.argsort(-p)[:3] for y, p in zip(y_idx, P)])
    r = dict(model=tag, n_objects=len(y_idx), accuracy=np.mean(pred == y_idx), top3=top3, macro_f1=f1_score(y_idx, pred, average="macro"), majority_baseline=np.mean(y_idx == base))
    for m in MUSEUMS:
        s = museum == m
        r["acc_" + m] = np.mean(pred[s] == y_idx[s]) if s.sum() >= 20 else np.nan
    return r


# --------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description="Site from the photo and the record together; honest test + suggestions for objects without a site.")
    ap.add_argument("--emb", default=r"D:\data\bronze\embeddings_all")
    ap.add_argument("--gold", default=r"C:\Users\ebrahem\OneDrive\Desktop\egyptain lakehouse\2_Flattened_Gold_Layer_Dataset\gold_flat_artifact.csv")
    ap.add_argument("--titles", default=r"D:\gold_app\viewer\data\louvre_title_full_en.csv")
    ap.add_argument("--out", default=r"D:\gold_app\site_fusion_output")
    ap.add_argument("--min-site", type=int, default=40)
    ap.add_argument("--folds", type=int, default=5, help="folds of the out-of-fold photo answers (default 5)")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--no-final", action="store_true", help="only the test: no final model, no suggestions")
    a = ap.parse_args()
    t0 = time.time()
    os.makedirs(a.out, exist_ok=True)

    j, X = IH.load_photos(a.emb, a.gold, a.titles, a.min_site)
    rec = record_table(a.gold, a.titles)
    j = j.merge(rec, on=["museum", "source_key"], how="left").reset_index(drop=True)
    lab = j["site"].notna().values
    d, Xd = j[lab].reset_index(drop=True), X[lab]
    classes = sorted(d["site"].unique())
    cidx = {c: i for i, c in enumerate(classes)}
    print("site: %d classes, %d labelled objects with photos" % (len(classes), d["obj"].nunique()), flush=True)

    # ---- the test: lots held out
    rng = np.random.RandomState(a.seed)
    tr, te = IH.split_grouped(d, rng)
    dtr, dte, Xtr, Xte = d[tr].reset_index(drop=True), d[te].reset_index(drop=True), Xd[tr], Xd[te]
    otr, ote = dtr.drop_duplicates("obj").set_index("obj"), dte.drop_duplicates("obj").set_index("obj")
    ytr, yte = otr["site"].map(cidx).values, ote["site"].map(cidx).values
    base = int(pd.Series(ytr).value_counts().index[0])
    print("train %d objects, test %d objects (whole lots)" % (len(otr), len(ote)), flush=True)

    print("  photo answers for the training objects (out-of-fold) ...", flush=True)
    ts = time.time()
    Itr = oof_image_probs(dtr, Xtr, classes, a.folds, a.seed).loc[otr.index].values
    print("  photo head on all training lots, answers for the test lots ...", flush=True)
    head = IH.Head(a.seed).fit(Xtr, dtr["site"].values, classes)
    Ite = object_probs(head, dte, Xte).loc[ote.index].values
    print("  photo side done (%.0fs)" % (time.time() - ts), flush=True)

    fb = RecordFeatures().fit(otr.reset_index())
    Rtr, cat_r, names_r = fb.transform(otr.reset_index())
    Rte, _, _ = fb.transform(ote.reset_index())
    rows = []
    rows.append(metrics(Ite, yte, classes, ote["museum"].values, "image only (photo head)", base))
    ts = time.time()
    m_rec = make_trees(a.seed, cat_r).fit(Rtr, ytr)
    Pr = proba_full(m_rec, Rte, len(classes))
    rows.append(metrics(Pr, yte, classes, ote["museum"].values, "record only (trees)", base))
    print("  record only: %.1f%%  (%.0fs)" % (100 * rows[-1]["accuracy"], time.time() - ts), flush=True)
    cat_b = np.concatenate([cat_r, np.zeros(len(classes), bool)])
    ts = time.time()
    m_both = make_trees(a.seed, cat_b).fit(np.hstack([Rtr, Itr]), ytr)
    Pb = proba_full(m_both, np.hstack([Rte, Ite]), len(classes))
    rows.append(metrics(Pb, yte, classes, ote["museum"].values, "photo + record (trees)", base))
    print("  photo + record: %.1f%%  (%.0fs)" % (100 * rows[-1]["accuracy"], time.time() - ts), flush=True)
    # a plain average of the two answers, as a check that the trees add something over simple averaging
    Pa = np.exp((np.log(Ite + 1e-6) + np.log(Pr + 1e-6)) / 2)
    Pa /= Pa.sum(1, keepdims=True)
    rows.append(metrics(Pa, yte, classes, ote["museum"].values, "photo x record (simple geometric mean)", base))
    res = pd.DataFrame(rows)
    res.round(4).to_csv(os.path.join(a.out, "results.csv"), index=False)
    for _, r in res.iterrows():
        print("  %-40s right %.1f%%  first-3 %.1f%%  macro-F1 %.1f%%" % (r["model"], 100 * r["accuracy"], 100 * r["top3"], 100 * r["macro_f1"]))

    cl = np.array(classes)
    out = pd.DataFrame(dict(obj=ote.index, museum=ote["museum"].values, object_number=ote["object_number"].values, truth=cl[yte],
                            photo_only=cl[Ite.argmax(1)], record_only=cl[Pr.argmax(1)], photo_and_record=cl[Pb.argmax(1)], confidence=Pb.max(1).round(4)))
    out.to_csv(os.path.join(a.out, "test_predictions_grouped.csv"), index=False)
    ok = (out["truth"] == out["photo_and_record"])
    cb = pd.DataFrame(dict(bin=pd.cut(out["confidence"], [0, .3, .4, .5, .6, .7, .8, .9, 1.0001]), ok=ok)).groupby("bin", observed=True).agg(objects=("ok", "size"), accuracy=("ok", "mean")).reset_index()
    cb.round(4).to_csv(os.path.join(a.out, "confidence_table.csv"), index=False)
    per_site = out.assign(ok_img=out["truth"] == out["photo_only"], ok_rec=out["truth"] == out["record_only"], ok_both=ok).groupby("truth").agg(
        objects=("ok_both", "size"), photo_only=("ok_img", "mean"), record_only=("ok_rec", "mean"), photo_and_record=("ok_both", "mean")).reset_index()
    per_site = per_site[per_site["objects"] >= 20].sort_values("objects", ascending=False)
    per_site.round(3).to_csv(os.path.join(a.out, "per_site.csv"), index=False)

    # ---- the final model + suggestions for objects that have photos but no site
    sug_n, skipped = 0, 0
    if not a.no_final:
        print("\nfinal model on all labelled objects ...", flush=True)
        ts = time.time()
        oall = d.drop_duplicates("obj").set_index("obj")
        yall = oall["site"].map(cidx).values
        Iall = oof_image_probs(d, Xd, classes, a.folds, a.seed).loc[oall.index].values
        fb2 = RecordFeatures().fit(oall.reset_index())
        Rall, cat_r2, _ = fb2.transform(oall.reset_index())
        m_fin = make_trees(a.seed, np.concatenate([cat_r2, np.zeros(len(classes), bool)])).fit(np.hstack([Rall, Iall]), yall)
        head_f = IH.Head(a.seed).fit(Xd, d["site"].values, classes)
        elig = set(oall["museum"].value_counts()[lambda v: v >= 100].index)           # a museum with (almost) no labelled site is not suggested for: the model has never seen how its records look
        todo = (~lab) & j["museum"].isin(elig).values
        skipped = int(j[(~lab) & ~j["museum"].isin(elig).values]["obj"].nunique())
        unl = j[todo].reset_index(drop=True)
        if len(unl):
            Iu = object_probs(head_f, unl, X[todo]).loc[unl["obj"].unique()]
            ou = unl.drop_duplicates("obj").set_index("obj").loc[Iu.index]
            Ru, _, _ = fb2.transform(ou.reset_index())
            Pu = proba_full(m_fin, np.hstack([Ru, Iu.values]), len(classes))
            top = np.argsort(-Pu, axis=1)[:, :3]
            sug = pd.DataFrame(dict(museum=ou["museum"].values, object_key=ou["object_key"].values, object_number=ou["object_number"].values,
                                    site_1=cl[top[:, 0]], prob_1=Pu[np.arange(len(Pu)), top[:, 0]].round(3), site_2=cl[top[:, 1]], prob_2=Pu[np.arange(len(Pu)), top[:, 1]].round(3),
                                    site_3=cl[top[:, 2]], prob_3=Pu[np.arange(len(Pu)), top[:, 2]].round(3)))
            sug.to_csv(os.path.join(a.out, "site_suggestions_for_objects_without_site.csv"), index=False, encoding="utf-8-sig")
            sug_n = len(sug)
        joblib.dump(dict(version=1, built=time.strftime("%Y-%m-%d %H:%M"), classes=classes, trees=m_fin, record_features=fb2,
                         image_head=dict(pca=head_f.pca, sd=head_f.sd, mlp=head_f.mlp, train_rows=d["row"].values, train_labels=head_f.ytr)),
                    os.path.join(a.out, "site_fusion_final.joblib"), compress=3)
        print("  final model done (%.0fs), %d suggestions (%d objects of museums without labelled sites skipped)" % (time.time() - ts, sug_n, skipped), flush=True)

    write_report(a, res, cb, per_site, len(otr), len(ote), sug_n, skipped, time.time() - t0)
    print("\nDone in %.0f s.  Report: %s" % (time.time() - t0, os.path.join(a.out, "site_fusion_report.md")))
    return 0


def pct(v):
    return "" if v is None or v != v else "%.1f%%" % (100 * v)


def write_report(a, res, cb, per_site, ntr, nte, sug_n, skipped, secs):
    L = ["# Excavation site from the photo and the record together", "",
         "Built %s in %.0f minutes. Test: whole acquisition lots / inventory series held out (%d training objects, %d test objects), the same split for every row." % (
             time.strftime("%Y-%m-%d %H:%M"), secs / 60, ntr, nte), "",
         "| model | right answer | right answer is in the first 3 | macro-F1 | always answering the most common site | Met | Louvre |", "|---|---|---|---|---|---|---|"]
    for _, r in res.iterrows():
        L.append("| %s | **%s** | %s | %s | %s | %s | %s |" % (r["model"], pct(r["accuracy"]), pct(r["top3"]), pct(r["macro_f1"]), pct(r["majority_baseline"]), pct(r["acc_met"]), pct(r["acc_louvre"])))
    L += ["", "How sure is it? (photo + record, test lots)", "", "| confidence | objects | right |", "|---|---|---|"]
    for _, r in cb.iterrows():
        L.append("| %s | %d | %s |" % (r["bin"], r["objects"], pct(r["accuracy"])))
    L += ["", "Per site (at least 20 test objects): per_site.csv", "",
          "## How to read this", "",
          "* Everything is measured on lots the models never saw. The photo answer that goes into the trees is made out-of-fold.",
          "* Record fields used: museum, kind of object, name / material / period words, era, years, dynasty numbers, ruler. NOT used: site, region, locale, excavation, locus, coordinates, accession year, inventory number.",
          "* This measures sites INSIDE the three collections. A museum that is not in the training data was NOT tested here; the photo-only test on a whole new museum (Train-ImageHead.py) was close to chance for the site.",
          "* The Louvre has no material or dynasty columns, so the record side is weaker there.",
          "* Suggestions for objects without a site (%d objects): site_suggestions_for_objects_without_site.csv. The objects whose site is missing are not a random part of the collection (a missing site usually means a missing excavation record), "
          "so the accuracy above is a guide, not a promise for them. Show them as 'closest to ...', never as a finding. "
          "Objects of a museum with almost no labelled site (Cleveland: %d objects) are skipped: the model has never seen how those records relate to a site, and it answered them with high, unearned confidence." % (sug_n, skipped), ""]
    with open(os.path.join(a.out, "site_fusion_report.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L))


if __name__ == "__main__":
    sys.exit(main())
