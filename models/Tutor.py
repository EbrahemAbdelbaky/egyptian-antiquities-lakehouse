#!/usr/bin/env python3
"""
Tutor.py
========
STEP 7 of the image model - the TUTOR.

The Tutor turns "the 5 most similar objects" into a short, readable explanation.
It is built from TEMPLATES, not from a language model: every sentence is filled from the Gold tables or from our own
measured accuracy, so nothing can be invented, and each sentence says how many of the 5 similar objects support it.

  Step 1 (once)   python Tutor.py --calibrate     measures how often "k of the 5 neighbours agree" was RIGHT
                                                    (objects acquired from 1927 on, searched against objects acquired before 1927 -
                                                    the same time-forward idea as the site model; saved in tutor_calibration.json)
  Step 2          python Tutor.py --demo          explains a few objects as if they were new photos (their own record is hidden)
                  python Tutor.py --key 12345     explains one object by its artifact_key

Inputs : gold_flat_artifact.csv (Gold), object_neighbors_top5.csv (Eval-Neighbors.py), for --calibrate also the embeddings
Outputs: tutor_calibration.json, tutor_examples.md  (in --out). It only READS the Gold files.
"""
import argparse
import json
import os
import re
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import numpy as np
import pandas as pd

FIELDS = [("era", "Period"), ("type", "Object"), ("medium", "Material"), ("site", "Findspot")]
FLAT_COLS = ["artifact_key", "source_key", "object_number", "museum_name", "title", "object_type", "medium", "era_name",
             "era_year_from", "era_year_to", "site_wikidata_label", "site_text", "accession_year",
             "latitude", "longitude", "source_url"]


# --------------------------------------------------------------------------- the Louvre writes its object types in French
HERE = os.path.dirname(os.path.abspath(__file__))
LOUVRE_EN = os.path.join(HERE, "viewer", "data", "louvre_title_en.csv")    # French -> English word list made for this project (not the museum's text)


def louvre_english(types, museums, csv_path=None):
    """Met and Cleveland write object types in English, the Louvre in French, so a Louvre 'amulette' could never agree with a Met 'Amulet'.
    The Louvre types are put into English with the viewer's word list (louvre_title_en.csv, split at ' ; ').
    Returns (english, french): `english` is the type to use (unchanged for other museums, or when a part is not in the list);
    `french` holds the museum's own words wherever a translation was made, otherwise ''."""
    import csv
    types = pd.Series(types).fillna("").astype(str)
    mus = pd.Series(museums).astype(str).str.lower().values
    fr = pd.Series("", index=types.index)
    is_l = mus == "louvre"
    path = csv_path or LOUVRE_EN
    if not is_l.any():
        return types, fr
    if not os.path.exists(path):
        print("Louvre types stay in French: %s not found" % path, flush=True)
        return types, fr
    csv.field_size_limit(10 ** 9)
    with open(path, encoding="utf-8-sig", newline="") as f:
        part = {r["title_part_fr"].strip(): r["title_part_en"].strip() for r in csv.DictReader(f)}
    cache = {}

    def tr(t):
        ps = [p.strip() for p in re.split(r"\s*;\s*", t) if p.strip()]
        out = [part.get(p) for p in ps]
        return None if (not ps or any(o is None for o in out)) else " ; ".join(out)
    en = types.copy()
    for i in np.where(is_l & (types.values != ""))[0]:
        t = types.iat[i]
        if t not in cache:
            e = tr(t)
            cache[t] = e if e and e.strip().lower() != t.strip().lower() else None
        if cache[t]:
            en.iat[i], fr.iat[i] = cache[t], t
    return en, fr


# --------------------------------------------------------------------------- Gold
def norm(s):
    return s.fillna("").astype(str).str.strip().str.lower()


def load_gold(path, louvre_csv=None):
    g = pd.read_csv(path, encoding="utf-8-sig", dtype=str, usecols=FLAT_COLS)
    site = np.where(g["site_wikidata_label"].fillna("") != "", g["site_wikidata_label"],
                    g["site_text"].fillna("").replace("(no site recorded)", ""))
    g["site"] = site
    g["era"], g["type"] = g["era_name"], g["object_type"]
    for c in ["medium", "type", "site", "title"]:                  # drop empty-bracket leftovers such as "terracotta; []"
        g[c] = g[c].fillna("").str.replace(r"\s*;?\s*\[\s*\]", "", regex=True).str.strip(" ;")
    g["museum"] = g["museum_name"].str.lower()
    g["type"], g["type_fr"] = louvre_english(g["type"], g["museum"], louvre_csv)    # Louvre types in English, so they can vote with Met and Cleveland (the French stays in type_fr)
    g["year"] = pd.to_numeric(g["accession_year"], errors="coerce")
    for c, _ in FIELDS:
        g[c + "_n"] = norm(g[c])                                   # normalised copy used for voting
    return g


def fmt_year(y):
    y = int(y)
    return "%d BCE" % -y if y < 0 else "%d CE" % y


def fmt_range(a, b):
    try:
        a, b = int(float(a)), int(float(b))
    except (TypeError, ValueError):
        return ""
    return "%d–%d BCE" % (-a, -b) if a < 0 and b < 0 else "%s–%s" % (fmt_year(a), fmt_year(b))


def level(acc):
    return "high" if acc >= 0.75 else "fair" if acc >= 0.5 else "low" if acc >= 0.25 else "very low"


def consensus(labels, sims):
    """labels = normalised values of the neighbours ('' = unknown). Returns (winner, k agreeing, n that have a value)."""
    score = {}
    for lab, w in zip(labels, sims):
        if lab:
            score[lab] = score.get(lab, 0.0) + float(w)
    if not score:
        return None, 0, 0
    win = max(score, key=score.get)
    return win, sum(1 for lab in labels if lab == win), sum(1 for lab in labels if lab)


# --------------------------------------------------------------------------- calibration (how often was "k of 5" right?)
def l2(a):
    a = a.astype(np.float32)
    return a / np.maximum(np.linalg.norm(a, axis=1, keepdims=True), 1e-12)


def calibrate(a, gold):
    base = os.path.splitext(a.emb)[0]
    meta = pd.read_csv(a.index or base + "_index.csv", encoding="utf-8-sig", dtype={"object_key": str, "md5": str})
    z = np.load(a.emb)
    E = l2(np.hstack([l2(z["cls"]), l2(z["mean"])]))
    obj = (meta["museum"].astype(str) + "|" + meta["object_key"].astype(str)).values
    md5 = meta["md5"].fillna("").astype(str).values
    ok = (meta["ok"].astype(int).values == 1) & (md5 != "")
    shared = pd.Series(md5).map(pd.Series(obj).groupby(md5).nunique()).values > 1
    idx = np.where(ok & ~shared)[0]                               # usable photos (same rule as Eval-Retrieval)
    codes, names = pd.factorize(pd.Series(obj[idx]))
    O = np.zeros((len(names), E.shape[1]), np.float32)
    np.add.at(O, codes, E[idx])
    O = l2(O)                                                     # one fingerprint per object
    t = pd.DataFrame({"obj": np.asarray(names, dtype=object)})
    t[["museum", "object_key"]] = t["obj"].str.split("|", n=1, expand=True)
    t = t.merge(gold, left_on=["museum", "object_key"], right_on=["museum", "source_key"], how="left")
    gal, qry = np.where(t["year"] < 1927)[0], np.where(t["year"] >= 1927)[0]
    S = O[qry] @ O[gal].T
    top = np.argsort(-S, axis=1)[:, :5]
    sims = np.take_along_axis(S, top, 1)
    out = {"protocol": "queries = %d objects acquired from 1927 on; gallery = %d objects acquired before 1927; 5 nearest "
                       "objects vote (weighted by similarity)" % (len(qry), len(gal)), "fields": {}}
    for f, _ in FIELDS:
        v = t[f + "_n"].values
        rows = []
        for qi in np.where(v[qry] != "")[0]:
            win, k, nk = consensus(list(v[gal[top[qi]]]), sims[qi])
            rows.append((k, win is not None and win == v[qry[qi]]))
        r = pd.DataFrame(rows, columns=["k", "hit"])
        out["fields"][f] = {"queries": int(len(r)), "overall": round(float(r["hit"].mean()), 3),
                            "by_k": {str(k): {"n": int(len(s)), "accuracy": round(float(s["hit"].mean()), 3)}
                                     for k, s in r.groupby("k")}}
    era, s1 = t["era_n"].values, sims[:, 0]
    hit = era[gal[top[:, 0]]] == era[qry]
    known = era[qry] != ""
    out["closest_similarity"] = []
    for lo, hi, lab in [(0.0, 0.85, "loose"), (0.85, 9.0, "close")]:
        m = known & (s1 >= lo) & (s1 < hi)
        out["closest_similarity"].append({"label": lab, "from": lo, "to": hi, "n": int(m.sum()),
                                          "period_agrees": round(float(hit[m].mean()), 3)})
    path = os.path.join(a.out, "tutor_calibration.json")
    json.dump(out, open(path, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    print(out["protocol"])
    for f, lab in FIELDS:
        d = out["fields"][f]
        print("%-9s overall right %.3f | " % (lab, d["overall"]) + "  ".join("%s of 5: %.2f (n=%d)" % (k, x["accuracy"], x["n"]) for k, x in d["by_k"].items()))
    print("closest-object similarity -> period agrees:", [(c["label"], c["period_agrees"], c["n"]) for c in out["closest_similarity"]])
    print("saved:", path)


# --------------------------------------------------------------------------- the Tutor itself
def period_facts(gold, era):
    """Plain counts from Gold about the suggested period: how many objects, common findspots and object types."""
    d = gold[(gold["era"] == era) & gold["museum"].isin(["met", "cleveland"])]
    sites = d.loc[d["site_n"] != "", "site"].value_counts()
    types = d.loc[d["type_n"] != "", "type_n"].value_counts()
    yrs = d[["era_year_from", "era_year_to"]].dropna().head(1).values
    return dict(n=len(d), years=fmt_range(*yrs[0]) if len(yrs) else "", n_sites=int(sites.sum()),
                sites=[(s, int(c)) for s, c in sites.head(3).items()], types=[(s, int(c)) for s, c in types.head(3).items()])


def eras_table(gold):
    """The periods of the Gold layer, oldest first: name, years, number of Met+Cleveland objects."""
    d = gold[gold["museum"].isin(["met", "cleveland"]) & (gold["era"] != "")].copy()
    d["a"] = pd.to_numeric(d["era_year_from"], errors="coerce")
    d["b"] = pd.to_numeric(d["era_year_to"], errors="coerce")
    t = d.groupby("era").agg(n=("era", "size"), a=("a", "min"), b=("b", "max")).dropna().reset_index()
    t = t.sort_values(["a", "b"]).reset_index(drop=True)
    return [dict(name=r.era, start=int(r.a), end=int(r.b), n=int(r.n)) for r in t.itertuples()]


def explain(gold, nn_rows, calib, truth=None, n_collection=0):
    """nn_rows: 5 neighbour rows (artifact_key, similarity), best first. Returns (dict, text)."""
    g = gold.set_index("artifact_key")
    nb = g.loc[[r for r in nn_rows["neighbor_artifact_key"]]]
    sims = nn_rows["similarity"].astype(float).values
    res = {"closest_similarity": float(sims[0]), "guesses": {}, "neighbours": []}
    cal = calib.get("fields", {}) if calib else {}
    lines, why, hints = [], [], []
    for f, lab in FIELDS:
        win, k, nk = consensus(list(nb[f + "_n"].values), sims)
        if win is None:
            res["guesses"][f] = None
            lines.append("  %-9s no recorded value among the 5 closest objects" % lab)
            continue
        shown = nb.loc[nb[f + "_n"] == win, f].value_counts().index[0]
        acc = cal.get(f, {}).get("by_k", {}).get(str(k), {}).get("accuracy")
        n_cal = cal.get(f, {}).get("by_k", {}).get(str(k), {}).get("n", 0)
        res["guesses"][f] = {"value": shown, "agree": k, "of": 5, "with_value": nk, "measured_accuracy": acc,
                             "confidence": level(acc) if acc is not None else "not calibrated"}
        if f == "era":
            yrs = fmt_range(nb.loc[nb["era_n"] == win, "era_year_from"].iloc[0], nb.loc[nb["era_n"] == win, "era_year_to"].iloc[0])
            shown_txt = "%s (%s)" % (shown, yrs) if yrs else shown
        else:
            shown_txt = shown
        conf = ("%s (right about %d%% of the time in our tests)" % (level(acc), round(100 * acc))) if acc is not None else "not calibrated"
        lines.append("  %-9s %s" % (lab, shown_txt))
        lines.append("  %-9s %d of 5 similar objects agree | confidence: %s" % ("", k, conf))
        if k < 3:
            hints.append(lab.lower())
        else:
            sentence = "%d of the 5 closest objects %s %s." % (k, {"era": "are dated to the", "type": "are classified as", "medium": "are made of", "site": "were found at"}[f], shown_txt)
            if acc is not None:
                sentence += " In our tests, when %d of 5 agreed on the %s, the guess was right %d%% of the time (%s objects checked)." % (k, lab.lower(), round(100 * acc), format(n_cal, ","))
            why.append(sentence)
        if f == "site" and nk < 5 and k >= 3:
            why.append("Only %d of the 5 closest objects have a recorded findspot, so the findspot guess rests on fewer objects." % nk)
    cs = "close" if sims[0] >= 0.85 else "loose"
    cs_acc = next((c["period_agrees"] for c in (calib or {}).get("closest_similarity", []) if c["label"] == cs), None)
    out = ["PHOTO ANALYSIS - from visual similarity to %s documented objects" % format(n_collection, ","),
           "Closest object: %s match (similarity %.2f)%s" % (cs, sims[0], (" - for matches like this, its period was the same in %d%% of our tests" % round(100 * cs_acc)) if cs_acc else ""),
           "", "BEST GUESS"] + lines + ["", "THE 5 CLOSEST OBJECTS"]
    for i, (key, row) in enumerate(nb.iterrows(), 1):
        where = ", ".join(x for x in [row["era"], row["site"]] if x)
        title = (row["title"] or "")[:70]
        out.append("  %d. %s %s - %s  [%s]  similarity %.2f" % (i, row["museum_name"], row["object_number"], title, where, sims[i - 1]))
        res["neighbours"].append({"artifact_key": key, "museum": row["museum_name"], "object_number": row["object_number"],
                                  "title": row["title"], "period": row["era"], "findspot": row["site"], "type": row["type"],
                                  "medium": row["medium"], "latitude": row["latitude"], "longitude": row["longitude"],
                                  "source_url": row["source_url"], "similarity": round(float(sims[i - 1]), 3)})
    if hints:
        why.append("For the %s the 5 closest objects mostly disagree, so treat %s as a hint only." % (" and ".join(hints), "it" if len(hints) == 1 else "those guesses"))
    era = res["guesses"].get("era")
    out += ["", "WHY"] + ["  - " + w for w in why]
    if era:
        pf = period_facts(gold, era["value"])
        res["about_period"] = pf
        out.append("  - About the %s: our Gold layer holds %s Met and Cleveland objects from this period%s. Most common findspots: %s. Most common object types: %s."
                   % (era["value"], format(pf["n"], ","), " (%s)" % pf["years"] if pf["years"] else "",
                      ", ".join("%s (%d)" % s for s in pf["sites"]) or "not recorded",
                      ", ".join("%s (%d)" % s for s in pf["types"]) or "not recorded"))
    limits = ["This is a suggestion from visual similarity. It is not an identification and not an authentication.",
              "The confidence figures come from objects acquired from 1927 on, searched against objects acquired before; "
              "the findspot is the weakest guess."]
    res["why"], res["limits"] = list(why), limits
    if era:
        res["why"][-1:] = []                                      # the 'About the period' line is kept separately
        res["why"] = [w for w in why if not w.startswith("About the ")]
    out += ["", "LIMITS"] + ["  - " + l for l in limits]
    if truth is not None:
        t = [("Period", truth["era"]), ("Object", truth["type"]), ("Material", truth["medium"]), ("Findspot", truth["site"])]
        marks = []
        for (lab, val), (f, _) in zip(t, FIELDS):
            gsx = res["guesses"].get(f)
            ok = gsx is not None and str(val).strip().lower() == str(gsx["value"]).strip().lower() if val else None
            marks.append("%s: %s %s" % (lab, val or "not recorded", "" if ok is None else "(guess was right)" if ok else "(guess was wrong)"))
        out += ["", "DEMO CHECK - what Gold records for this object (hidden from the guess): " + " | ".join(marks)]
        res["truth"] = {f: truth[f] for f, _ in FIELDS}
    return res, "\n".join(out)


def pick_demo(gold, nn, calib):
    """A fixed, mixed set: strong agreement, mixed agreement, weak similarity, Cleveland, no findspot recorded."""
    first = nn[nn["rank"] == 1].set_index("artifact_key")["similarity"]
    g = gold.set_index("artifact_key").loc[first.index]
    rng = np.random.default_rng(7)
    picks = []

    def take(mask, label):
        c = g.index[mask]
        if len(c):
            picks.append((label, c[rng.integers(len(c))]))
    sims = first.values
    met, cle = (g["museum"] == "met").values, (g["museum"] == "cleveland").values
    nosite = (g["site_n"] == "").values
    take((sims >= 0.9) & met & ~nosite, "a close match with a recorded findspot")
    take((sims >= 0.85) & cle, "an object from the Cleveland museum")
    take((sims < 0.72) & met, "a low-similarity match")
    take((sims >= 0.85) & met & nosite, "an object with no recorded findspot")
    take((sims >= 0.8) & (sims < 0.85) & met, "a medium-similarity match")
    return picks


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--flat", required=True, help="gold_flat_artifact.csv")
    ap.add_argument("--out", default=r"D:\gold_app\image_model_output_v3")
    ap.add_argument("--neighbors", default="", help="default: <out>\\object_neighbors_top5.csv")
    ap.add_argument("--emb", default=r"D:\data\bronze\embeddings_all\dinov2-base.npz", help="only for --calibrate")
    ap.add_argument("--index", default="")
    ap.add_argument("--calibrate", action="store_true")
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--key", nargs="*", default=[], help="artifact_key(s) to explain")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    gold = load_gold(a.flat)
    if a.calibrate:
        calibrate(a, gold)
    if a.demo or a.key:
        cpath = os.path.join(a.out, "tutor_calibration.json")
        calib = json.load(open(cpath, encoding="utf-8")) if os.path.exists(cpath) else None
        if calib is None:
            print("STOP: tutor_calibration.json not found in %s.\nRun the same command with --calibrate first (or add --calibrate to this one): "
                  "without it the Tutor would have no measured accuracy to quote." % a.out)
            return 1
        nn = pd.read_csv(a.neighbors or os.path.join(a.out, "object_neighbors_top5.csv"), encoding="utf-8-sig",
                         dtype={"artifact_key": str, "neighbor_artifact_key": str})
        n_collection = nn["artifact_key"].nunique()
        todo = [("object %s" % k, k) for k in a.key] if a.key else pick_demo(gold, nn, calib)
        g = gold.set_index("artifact_key")
        md = ["# Tutor - example explanations\n",
              "Each object below is treated as if it were a NEW photo: its own record is hidden from the guess and shown only in the last line.\n"]
        for label, key in todo:
            rows = nn[nn["artifact_key"] == key].sort_values("rank")
            if len(rows) < 5:
                print("artifact_key %s has no neighbours in the file" % key)
                continue
            res, text = explain(gold, rows, calib, truth=g.loc[key], n_collection=n_collection)
            print("=" * 100 + "\nEXAMPLE: %s (artifact_key %s)\n" % (label, key) + text + "\n")
            md += ["## Example: %s (artifact_key %s)\n" % (label, key), "```", text, "```\n"]
        open(os.path.join(a.out, "tutor_examples.md"), "w", encoding="utf-8").write("\n".join(md))
        print("saved: tutor_examples.md in", a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
