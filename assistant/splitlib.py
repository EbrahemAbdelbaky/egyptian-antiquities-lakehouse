"""splitlib.py - splits the objects into train / validation / test BY LOT (Phase 1, step 1.8).

Why by lot: objects from one find or one acquisition are twins (same shape, same material, same words).
If one twin is in training and the other in the test, the model can remember instead of understand, and
the result looks better than it is. The project already measured this (random split = optimistic,
"new lots" = the number to quote), so the lot definition below is the SAME as `series_group` in
D:\\gold_app\\Train-ImageHead.py.

How the split is decided: lots are very uneven (the biggest Met lot has 2,390 objects, the median lot has 4),
so a coin-flip per lot would give a test set of anything from 2% to 18%. Instead, inside each museum, lots are
taken from the biggest to the smallest (ties broken by a fixed hash of the lot name and the seed) and each lot
goes to the split that is furthest below its target. That gives 80 / 10 / 10 for every museum, and the same
answer on every run and every machine. The result is written to lot_splits.csv; from then on that file is the
truth: a lot that is already in it never moves, a new lot is placed by the same rule. All photos and all
questions of an object stay on the object's side (they follow the object).
Nothing here looks at photos, labels or answers.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pandas as pd

SPLITS = ("train", "validation", "test")


def series_group(museum: str, number) -> str:
    """The acquisition lot / inventory series of an object.
    Met '26.7.1234' -> 'met|26.7' (year.lot);  Cleveland '1914.594' -> 'cle|1914';
    Louvre 'E 6679; MG 2504' -> 'lou|E66' (inventory number // 100).  Same rule as Train-ImageHead.py."""
    n = str(number)
    museum = museum.lower()
    if museum == "met":
        p = n.split(".")
        return "met|" + (".".join(p[:2]) if len(p) >= 2 else n)
    if museum == "cleveland":
        return "cle|" + n.split(".")[0]
    m = re.match(r"^\s*([A-Za-z]+)\s*(\d+)", n)
    if m:
        return "lou|%s%d" % (m.group(1).upper(), int(m.group(2)) // 100)
    return "lou|" + re.sub(r"\d", "", n)[:6]


def tie_break(lot: str, seed: int) -> int:
    """A fixed number that depends only on the lot name and the seed (breaks ties between equal-size lots)."""
    return int(hashlib.sha256(f"{seed}|{lot}".encode("utf-8")).hexdigest()[:12], 16)


def assign_splits(flat: pd.DataFrame, seed: int, fractions: dict, existing: dict | None = None) -> pd.DataFrame:
    """One row per object: card_id, museum, object_number, lot, split.
    `existing` = {lot: split} already decided (from lot_splits.csv); those lots never move."""
    museum = flat["museum_name"].str.lower()
    out = pd.DataFrame({
        "card_id": museum + ":" + flat["source_key"].astype(str),
        "museum": museum,
        "object_number": flat["object_number"].astype(str),
    })
    out["lot"] = [series_group(m, n) for m, n in zip(out["museum"], out["object_number"])]
    table = dict(existing or {})
    for mu, g in out.groupby("museum"):
        sizes = g.groupby("lot").size()
        target = {s: fractions[s] * len(g) for s in SPLITS}
        have = {s: 0 for s in SPLITS}
        for lot, n in sizes.items():
            if lot in table:
                have[table[lot]] += n
        new = sorted((lot for lot in sizes.index if lot not in table), key=lambda l: (-sizes[l], tie_break(l, seed)))
        for lot in new:
            pick = max(SPLITS, key=lambda s: (target[s] - have[s], -SPLITS.index(s)))   # furthest below its target
            table[lot] = pick
            have[pick] += sizes[lot]
    out["split"] = out["lot"].map(table)
    return out


def lot_table(splits: pd.DataFrame) -> pd.DataFrame:
    g = splits.groupby(["lot", "museum", "split"]).size().rename("n_objects").reset_index()
    return g.sort_values("lot").reset_index(drop=True)


def test_fingerprint(splits: pd.DataFrame) -> str:
    ids = "\n".join(sorted(splits.loc[splits["split"] == "test", "card_id"]))
    return hashlib.sha256(ids.encode("utf-8")).hexdigest()


def check_freeze(splits: pd.DataFrame, freeze_file: Path, seed: int, fractions: dict, write: bool) -> str:
    """The test set is frozen once. After that, any run that would change it is refused."""
    now = {"seed": seed, "fractions": fractions, "n_test": int((splits.split == "test").sum()),
           "test_sha256": test_fingerprint(splits)}
    if freeze_file.exists():
        old = json.loads(freeze_file.read_text(encoding="utf-8"))
        if old["test_sha256"] != now["test_sha256"]:
            raise SystemExit(
                f"REFUSED: the test set is frozen ({freeze_file.name}) and this run would change it "
                f"(frozen {old['n_test']:,} objects, now {now['n_test']:,}). "
                "Do not change seed or fractions after freezing.")
        return "test set matches the frozen copy"
    if write:
        freeze_file.write_text(json.dumps(now, indent=2), encoding="utf-8")
        return "test set frozen now"
    return "test set not frozen yet (run with --freeze when you are happy with the split)"


def report(splits: pd.DataFrame, manifest: pd.DataFrame | None) -> str:
    n = len(splits)
    lines = [f"objects: {n:,}   lots: {splits.lot.nunique():,}", ""]
    t = splits.groupby(["museum", "split"]).size().unstack(fill_value=0).reindex(columns=list(SPLITS), fill_value=0)
    lines.append("objects per museum and split:")
    for mu, row in t.iterrows():
        tot = row.sum()
        lines.append(f"  {mu:<10}" + "  ".join(f"{s} {row[s]:>6,} ({row[s] / tot:5.1%})" for s in SPLITS))
    tot = t.sum()
    lines.append(f"  {'all':<10}" + "  ".join(f"{s} {tot[s]:>6,} ({tot[s] / n:5.1%})" for s in SPLITS))
    sizes = splits.groupby("lot").size()
    lines += ["", f"lot size: median {int(sizes.median())}, 95th percentile {int(sizes.quantile(.95))}, largest {int(sizes.max())}"
              f" ({sizes.idxmax()})"]
    if manifest is not None:
        sh = manifest[manifest["show"]].merge(splits[["card_id", "split"]], on="card_id")
        ph = sh.groupby("split").size().reindex(list(SPLITS), fill_value=0)
        ob = sh.groupby("split")["card_id"].nunique().reindex(list(SPLITS), fill_value=0)
        lines += ["", "shown photos / objects with a shown photo per split:"]
        lines += [f"  {s:<11}{ph[s]:>7,} / {ob[s]:>6,}" for s in SPLITS]
    return "\n".join(lines)
