#!/usr/bin/env python3
"""
Train-SiteModel.py
==================
Egyptian Antiquities Provenance Lakehouse - "site discovery" model.

Question the model answers:
    Given what the museum records about an object (type, material, era, dynasty,
    name words, ...), which excavation site did it most likely come from?

Input  : the Gold table  ml_dataset.csv   (one row per object)
Output : a folder with the models, the metrics, the region view, the confidence table and the predictions (see STEP 7)

How to run (Windows PowerShell):
    pip install pandas scikit-learn joblib
    python Train-SiteModel.py                                  (it looks for ml_dataset*.csv by itself)
    python Train-SiteModel.py --data D:\\path\\ml_dataset.csv     (or give the path)
    python Train-SiteModel.py --seeds 5                        (also repeat with 5 seeds -> mean +- std)

The script only READS the dataset and only WRITES into the output folder.

To use a saved model later (e.g. from the image viewer): load it with joblib, rebuild the feature builder with
FeatureBuilder.from_state(model["builder_state"]) (import FeatureBuilder and clean from THIS file), then
    X, _, _ = fb.transform(clean(table));  p = (model["rf"].predict_proba(X) + model["hgb"].predict_proba(X)) / 2
"""
import argparse
import os
import platform
import sys
import time
import warnings

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
warnings.filterwarnings("ignore")

try:
    import numpy as np
    import pandas as pd
    import joblib
    import sklearn
    from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
    from sklearn.feature_extraction.text import CountVectorizer
    from sklearn.metrics import accuracy_score, f1_score, precision_recall_fscore_support
except ImportError as e:
    print("A package is missing: %s\nRun:  pip install pandas scikit-learn joblib" % (e.name or e))
    sys.exit(1)

TEXT_COLS = ["era_name", "object_name", "object_type", "medium", "dynasty_text", "period_text", "ruler_name"]
MAIN_SEED = 42
SKIP_DIRS = {"images", "images_extra", "louvre_parts", "$RECYCLE.BIN", "System Volume Information", ".git", "node_modules"}

# Geographic grouping used ONLY for the extra "region view" (the main model still predicts the exact site).
# It is OUR assumption from general knowledge of Egyptian geography - verify it before quoting it as a fact.
REGION = {"Deir el-Bahri": "Thebes (west bank)", "Asasif": "Thebes (west bank)", "Southern Asasif": "Thebes (west bank)",
          "Sheikh Abd el-Qurna": "Thebes (west bank)", "Valley of the Kings": "Thebes (west bank)", "Malqata": "Thebes (west bank)",
          "Lisht North": "Lisht", "Lisht South": "Lisht"}


# --------------------------------------------------------------------------- data
def find_data():
    here = os.path.dirname(os.path.abspath(__file__))
    for root in [os.getcwd(), here, r"D:\gold_app", r"D:\data", r"D:\develop"]:
        if not os.path.isdir(root):
            continue
        for dp, dn, fn in os.walk(root):
            dn[:] = [d for d in dn if d not in SKIP_DIRS]
            for f in sorted(fn):
                low = f.lower()
                if low.startswith("ml_dataset") and low.endswith(".csv"):
                    return os.path.join(dp, f)
    return None


def clean(df):
    """Strip stray whitespace/newlines (the 'medium' column had trailing \\r\\n) and turn placeholders into missing."""
    d = df.copy()
    for c in TEXT_COLS:
        d[c] = d[c].astype("object").map(lambda v: v.strip() if isinstance(v, str) else v)
        d.loc[d[c].isin(["", "Unknown"]), c] = np.nan
    return d


def dyn_features(s):
    """'Dynasty 12-13' -> min 12, max 13.  'Dynasty 26 or later' -> 26, 26 + flag.  Missing stays missing."""
    s = s.fillna("")
    nums = s.str.findall(r"\d+")
    mn = nums.map(lambda l: float(l[0]) if len(l) else np.nan)
    mx = nums.map(lambda l: float(l[-1]) if len(l) else np.nan)
    return pd.DataFrame({
        "dyn_min": mn, "dyn_max": mx, "dyn_span": mx - mn,
        "dyn_early": s.str.contains(r"\bearly\b", case=False).astype(float),
        "dyn_late": s.str.contains(r"\blate\b", case=False).astype(float),
        "dyn_or_later": s.str.contains("or later", case=False).astype(float),
    })


class FeatureBuilder:
    """Turns the table into numbers the trees can use.
       - categorical columns -> integer codes (200 most frequent values kept, others = 'rare', missing stays NaN)
       - years -> numbers; dynasty text -> numbers (min / max / span / early / late / 'or later')
       - words of object_name, object_type, medium, period_text -> 0/1 columns
       accession_year is NOT used: it would not exist for a newly found object, and it lets a model cheat."""

    CAT = ["era_name", "object_type", "medium", "dynasty_text", "period_text", "ruler_name"]
    NUM = ["begin_year", "end_year", "mid_year"]
    TOK = {"object_name": (300, 25), "object_type": (120, 25), "medium": (150, 25), "period_text": (60, 25)}  # (max words, min docs)

    def __init__(self, topk=200):
        self.topk = topk

    def state(self):
        """Plain data (dicts + sklearn vectorizers) so a saved model can be loaded without this class being pickled."""
        return dict(topk=self.topk, map=self.map, cv=self.cv)

    @classmethod
    def from_state(cls, s):
        fb = cls(s["topk"])
        fb.map, fb.cv = s["map"], s["cv"]
        return fb

    def fit(self, d):
        self.map = {c: {v: i for i, v in enumerate(d[c].value_counts().index[: self.topk])} for c in self.CAT}
        self.cv = {c: CountVectorizer(lowercase=True, token_pattern=r"[a-z]{3,}", binary=True, min_df=mdf, max_features=mf).fit(d[c].fillna(""))
                   for c, (mf, mdf) in self.TOK.items()}
        return self

    def transform(self, d):
        cols, names = [], []
        for c in self.CAT:
            cols.append(d[c].map(lambda v: np.nan if pd.isna(v) else self.map[c].get(v, self.topk)).astype(float).values)
            names.append(c)
        for c in self.NUM:
            cols.append(d[c].values.astype(float))
            names.append(c)
        cols.append((d.end_year - d.begin_year).values.astype(float))
        names.append("duration")
        df = dyn_features(d.dynasty_text)
        for c in df.columns:
            cols.append(df[c].values)
            names.append(c)
        cols.append(d.ruler_name.isna().astype(float).values)
        names.append("ruler_missing_flag")
        parts = [np.column_stack(cols)]
        for c, cv in self.cv.items():
            parts.append(cv.transform(d[c].fillna("")).toarray().astype(np.float32))
            names += ["%s:%s" % (c, w) for w in cv.get_feature_names_out()]
        X = np.hstack(parts)
        cat_mask = np.array([i < len(self.CAT) for i in range(X.shape[1])])
        return X, cat_mask, names


# --------------------------------------------------------------------------- metrics
def top3(y, proba, classes):
    return float(np.mean([yi in classes[np.argsort(-p)[:3]] for yi, p in zip(y, proba)]))


def metrics(y, proba, classes, seen):
    pred = classes[proba.argmax(1)]
    return dict(acc=accuracy_score(y, pred),
                macro_f1_all=f1_score(y, pred, average="macro"),
                macro_f1_seen=f1_score(y, pred, labels=seen, average="macro"),
                top3=top3(y, proba, classes))


def make_models(cat_mask, seed, jobs):
    rf = RandomForestClassifier(n_estimators=300, min_samples_leaf=4, max_features=0.2,
                                class_weight="balanced_subsample", n_jobs=jobs, random_state=seed)
    hgb = HistGradientBoostingClassifier(max_iter=200, early_stopping=True, n_iter_no_change=12, validation_fraction=0.1,
                                         learning_rate=0.05, max_leaf_nodes=31, min_samples_leaf=60, l2_regularization=1.0,
                                         class_weight="balanced", categorical_features=cat_mask, random_state=seed)
    return rf, hgb


def top3_table(P, classes, ids, extra):
    o = np.argsort(-P, axis=1)[:, :3]
    t = pd.DataFrame(extra)
    t.insert(0, "artifact_key", ids)
    for k in range(3):
        t["site_%d" % (k + 1)] = classes[o[:, k]]
        t["prob_%d" % (k + 1)] = np.round(P[np.arange(len(P)), o[:, k]], 3)
    return t


# --------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="", help="path of ml_dataset.csv (default: search for it)")
    ap.add_argument("--out", default="site_model_output", help="output folder (default: ./site_model_output)")
    ap.add_argument("--seeds", type=int, default=1, help="repeat the final setup with N seeds -> mean +- std (default 1 = skip)")
    ap.add_argument("--jobs", type=int, default=4, help="CPU threads for the random forest")
    a = ap.parse_args()
    t0 = time.time()

    path = a.data or find_data()
    if not path or not os.path.isfile(path):
        print("Could not find ml_dataset.csv. Run again with:  --data <full path of ml_dataset.csv>")
        return 1
    os.makedirs(a.out, exist_ok=True)

    print("STEP 1/7  Load the Gold table\n          file: %s" % path)
    ml = pd.read_csv(path, encoding="utf-8-sig", low_memory=False)
    labeled = ml[(ml.row_role == "labeled") & ml.split_by_acquisition.notna()]
    unknown = ml[ml.row_role == "to_predict"]
    print("          %d objects in total | %d have a known site | %d of them have a train/test split (used) | %d have no known site (to_predict)"
          % (len(ml), (ml.row_role == "labeled").sum(), len(labeled), len(unknown)))

    print("STEP 2/7  Split by acquisition year  (train = acquired before 1927, test = acquired from 1927: the 'future')")
    lab = clean(labeled)
    tr = lab[lab.split_by_acquisition == "train"].reset_index(drop=True)
    te = lab[lab.split_by_acquisition == "test"].reset_index(drop=True)
    ytr, yte = tr.target_site.values, te.target_site.values
    seen = sorted(set(ytr))
    unseen = sorted(set(yte) - set(seen))
    print("          train: %d objects | test: %d objects (never shown to the model while training)" % (len(tr), len(te)))
    print("          sites in train: %d | sites that appear ONLY in test (model cannot learn them): %s" % (len(seen), ", ".join(unseen) or "none"))

    print("STEP 3/7  Baseline = always answer 'Other' (what you get with zero learning)")
    freq = pd.Series(ytr).value_counts()
    base_pred = np.full(len(yte), "Other")
    base = dict(model="Baseline: always 'Other'", acc=accuracy_score(yte, base_pred),
                macro_f1_all=f1_score(yte, base_pred, average="macro"),
                macro_f1_seen=f1_score(yte, base_pred, labels=seen, average="macro"),
                top3=float(np.mean(np.isin(yte, freq.index[:3]))))
    print("          accuracy %.3f | macro-F1 %.3f | top-3 (3 most frequent sites) %.3f" % (base["acc"], base["macro_f1_all"], base["top3"]))

    print("STEP 4/7  Build the features (numbers the model can read)")
    fb = FeatureBuilder().fit(tr)
    Xtr, mask, names = fb.transform(tr)
    Xte, _, _ = fb.transform(te)
    print("          %d columns per object (6 coded categories, years, dynasty numbers, word flags)" % Xtr.shape[1])

    print("STEP 5/7  Train  (this is the learning part; about a few minutes)")
    rf, hgb = make_models(mask, MAIN_SEED, a.jobs)
    print("          Random Forest ...", flush=True)
    rf.fit(Xtr, ytr)
    print("          HistGradientBoosting ...", flush=True)
    hgb.fit(Xtr, ytr)
    assert list(rf.classes_) == list(hgb.classes_)
    cls = rf.classes_

    print("STEP 6/7  Evaluate on the test objects")
    P = {"Random Forest": rf.predict_proba(Xte), "HistGradientBoosting": hgb.predict_proba(Xte)}
    P["Ensemble (RF + HGB average)"] = (P["Random Forest"] + P["HistGradientBoosting"]) / 2
    rows = [base] + [dict(model=k, **metrics(yte, p, cls, seen)) for k, p in P.items()]
    res = pd.DataFrame(rows).round(3)
    res.to_csv(os.path.join(a.out, "results.csv"), index=False, encoding="utf-8-sig")
    print(res.to_string(index=False))

    if a.seeds > 1:
        print("          repeating with %d seeds to measure the noise ..." % a.seeds, flush=True)
        acc = {"Random Forest": [], "HistGradientBoosting": [], "Ensemble (RF + HGB average)": []}
        for s in range(a.seeds):
            r_, h_ = make_models(mask, s, a.jobs)
            r_.fit(Xtr, ytr)
            h_.fit(Xtr, ytr)
            pr, ph = r_.predict_proba(Xte), h_.predict_proba(Xte)
            for k, p in zip(acc, [pr, ph, (pr + ph) / 2]):
                acc[k].append(metrics(yte, p, r_.classes_, seen))
            print("          seed %d done" % s, flush=True)
        srows = [dict(model=k, **{m: "%.3f +- %.3f" % (np.mean([x[m] for x in v]), np.std([x[m] for x in v])) for m in v[0]}) for k, v in acc.items()]
        sres = pd.DataFrame(srows)
        sres.to_csv(os.path.join(a.out, "results_seeds.csv"), index=False, encoding="utf-8-sig")
        print(sres.to_string(index=False))

    pe = cls[P["Ensemble (RF + HGB average)"].argmax(1)]
    labels = sorted(set(ytr) | set(yte) | set(cls))
    pre, rec, f1, sup = precision_recall_fscore_support(yte, pe, labels=labels, zero_division=0)
    pc = pd.DataFrame(dict(site=labels, n_train=[int((ytr == c).sum()) for c in labels], n_test=sup,
                           precision=pre.round(2), recall=rec.round(2), f1=f1.round(2))).sort_values("n_test", ascending=False)
    pc.to_csv(os.path.join(a.out, "per_class.csv"), index=False, encoding="utf-8-sig")
    ct = pd.crosstab(pd.Series(yte, name="true site"), pd.Series(pe, name="predicted site"))
    ct.to_csv(os.path.join(a.out, "confusion_matrix.csv"), encoding="utf-8-sig")
    imp = pd.Series(rf.feature_importances_, index=names).sort_values(ascending=False).head(30)
    imp.rename("importance").round(4).to_csv(os.path.join(a.out, "feature_importance_top30.csv"), encoding="utf-8-sig")
    print("\n          per site (ensemble):")
    print(pc.to_string(index=False))

    # ---- per-period view: the same predictions, accuracy inside each of the 13 periods (era_name)
    Pe_ = P["Ensemble (RF + HGB average)"]
    era_rows = []
    for era in sorted(set(tr.era_name.dropna()) | set(te.era_name.dropna()), key=lambda e: -int((te.era_name == e).sum())):
        mt = (te.era_name == era).values
        row = dict(era=era, n_train=int((tr.era_name == era).sum()), n_test=int(mt.sum()))
        if mt.sum():
            row.update(accuracy=float(np.mean(pe[mt] == yte[mt])), top3_accuracy=top3(yte[mt], Pe_[mt], cls),
                       baseline_always_other=float(np.mean(yte[mt] == "Other")))
        era_rows.append(row)
    era_df = pd.DataFrame(era_rows).round(3)
    era_df.to_csv(os.path.join(a.out, "per_era.csv"), index=False, encoding="utf-8-sig")
    print("\n          per period (the 13 periods, era_name): accuracy inside each period (a small n_test = a noisy number)")
    print(era_df.to_string(index=False))

    # ---- region view: the same predictions, sites grouped by area (an EASIER question than the exact site)
    to_reg = lambda arr: np.array([REGION.get(x, x) for x in arr])
    reg_true, reg_pred = to_reg(yte), to_reg(pe)
    reg_base = pd.Series(to_reg(ytr)).value_counts().index[0]
    reg_df = pd.DataFrame([
        dict(view="exact site (%d classes)" % len(set(yte)), accuracy=accuracy_score(yte, pe), macro_f1=f1_score(yte, pe, average="macro"),
             baseline_accuracy=base["acc"]),
        dict(view="region (%d areas)" % len(set(reg_true)), accuracy=accuracy_score(reg_true, reg_pred), macro_f1=f1_score(reg_true, reg_pred, average="macro"),
             baseline_accuracy=float(np.mean(reg_true == reg_base)))]).round(3)
    reg_df.to_csv(os.path.join(a.out, "region_view.csv"), index=False, encoding="utf-8-sig")
    print("\n          region view (baseline for regions = always '%s'):" % reg_base)
    print(reg_df.to_string(index=False))

    # ---- confidence table: when the model is more sure, how often is it right?
    Pe = P["Ensemble (RF + HGB average)"]
    conf, hit = Pe.max(1), (pe == yte)
    hit3 = np.array([yi in cls[np.argsort(-p)[:3]] for yi, p in zip(yte, Pe)])
    crow = []
    for th in [0.0, 0.5, 0.6, 0.7, 0.8, 0.9]:
        m = conf >= th
        crow.append(dict(min_confidence=th, objects=int(m.sum()), share_of_test=m.mean(), accuracy=hit[m].mean(), top3_accuracy=hit3[m].mean()))
    cdf = pd.DataFrame(crow).round(3)
    cdf.to_csv(os.path.join(a.out, "confidence_table.csv"), index=False, encoding="utf-8-sig")
    print("\n          when the model is more sure, how often is it right? (min_confidence 0.0 = all objects)")
    print(cdf.to_string(index=False))

    print("\nSTEP 7/7  Final model + save everything into: %s" % os.path.abspath(a.out))
    test_out = top3_table(Pe, cls, te.artifact_key.values, dict(object_name=te.object_name.values, true_site=yte))
    test_out["correct_top1"] = test_out.site_1 == test_out.true_site
    test_out.to_csv(os.path.join(a.out, "test_predictions.csv"), index=False, encoding="utf-8-sig")
    joblib.dump(dict(builder_state=fb.state(), rf=rf, hgb=hgb, classes=list(cls), seen=seen), os.path.join(a.out, "site_model_eval.joblib"))

    # The model above is trained on the PAST only, to measure honestly. For real use we train a FINAL model on ALL
    # known objects (train + test + the few without a split): it has seen more excavation seasons and also knows Qantir.
    all_lab = clean(ml[ml.row_role == "labeled"]).reset_index(drop=True)
    print("          training the FINAL model on all %d known objects ..." % len(all_lab), flush=True)
    fbF = FeatureBuilder().fit(all_lab)
    XF, maskF, _ = fbF.transform(all_lab)
    yF = all_lab.target_site.values
    rfF, hgbF = make_models(maskF, MAIN_SEED, a.jobs)
    rfF.fit(XF, yF)
    hgbF.fit(XF, yF)
    clsF = rfF.classes_
    joblib.dump(dict(builder_state=fbF.state(), rf=rfF, hgb=hgbF, classes=list(clsF)), os.path.join(a.out, "site_model_final.joblib"))
    if len(unknown):
        un = clean(unknown)
        Xu, _, _ = fbF.transform(un)
        Pu = (rfF.predict_proba(Xu) + hgbF.predict_proba(Xu)) / 2
        top3_table(Pu, clsF, un.artifact_key.values, dict(object_name=un.object_name.values)) \
            .to_csv(os.path.join(a.out, "to_predict_suggestions.csv"), index=False, encoding="utf-8-sig")
    with open(os.path.join(a.out, "run_info.txt"), "w", encoding="utf-8") as f:
        f.write("data: %s\nrows: %d | labeled: %d | train: %d | test: %d | final model trained on: %d | to_predict: %d\nseed: %d\n"
                "python %s | scikit-learn %s | numpy %s | pandas %s\nfinished in %.0f s\n"
                % (path, len(ml), len(labeled), len(tr), len(te), len(all_lab), len(unknown), MAIN_SEED,
                   platform.python_version(), sklearn.__version__, np.__version__, pd.__version__, time.time() - t0))
    print("          results.csv, per_class.csv, per_era.csv, confusion_matrix.csv, region_view.csv, confidence_table.csv,")
    print("          feature_importance_top30.csv, test_predictions.csv, to_predict_suggestions.csv,")
    print("          site_model_eval.joblib (trained on the past, for measuring), site_model_final.joblib (all data, for use), run_info.txt")
    print("Done in %.0f s" % (time.time() - t0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
