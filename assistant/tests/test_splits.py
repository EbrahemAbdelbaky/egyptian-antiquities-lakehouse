"""Tests of the split by lot (Phase 1, step 1.8).

Run from the assistant folder:   py -3.14 -m pytest tests -q
Set ASSISTANT_CONFIG to use another config file (default: config.toml).
"""
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import splitlib as S  # noqa: E402
from cardlib import load_config  # noqa: E402

CONFIG = os.environ.get("ASSISTANT_CONFIG", str(ROOT / "config.toml"))
FR = {"train": 0.8, "validation": 0.1, "test": 0.1}


@pytest.mark.parametrize("museum,number,lot", [
    ("met", "26.7.1234", "met|26.7"),
    ("Met", "26.7.1234", "met|26.7"),
    ("met", "abc", "met|abc"),
    ("cleveland", "1914.594", "cle|1914"),
    ("louvre", "E 6679; MG 2504", "lou|E66"),
    ("louvre", "AF 13579; IM 3149", "lou|AF135"),
    ("louvre", "N 2290", "lou|N22"),
])
def test_lot_names_follow_the_old_definition(museum, number, lot):
    assert S.series_group(museum, number) == lot


def fake_flat(seed=0, n_lots=300):
    """Three museums, lots of very different sizes."""
    rng = np.random.RandomState(seed)
    rows = []
    for mu, name in [("Met", "met"), ("Cleveland", "cle"), ("Louvre", "lou")]:
        for i in range(n_lots):
            size = int(rng.pareto(1.2) * 3) + 1
            for j in range(size):
                if mu == "Met":
                    num = f"{i % 90:02d}.{i}.{j}"
                elif mu == "Cleveland":
                    num = f"{1900 + i}.{j}"
                else:
                    num = f"E {i * 100 + j}"
                rows.append((mu, f"{name}{i}_{j}", num))
    return pd.DataFrame(rows, columns=["museum_name", "source_key", "object_number"])


def test_balance_per_museum_even_with_uneven_lots():
    sp = S.assign_splits(fake_flat(), 1, FR)
    share = sp.groupby("museum")["split"].value_counts(normalize=True).unstack()
    for mu in share.index:
        assert abs(share.loc[mu, "train"] - 0.8) < 0.02 and abs(share.loc[mu, "test"] - 0.1) < 0.02, share


def test_a_lot_is_never_split_and_every_object_has_a_split():
    sp = S.assign_splits(fake_flat(), 1, FR)
    assert sp["split"].isin(S.SPLITS).all()
    assert (sp.groupby("lot")["split"].nunique() == 1).all()


def test_same_answer_every_time_and_the_seed_matters():
    f = fake_flat()
    a = S.assign_splits(f, 1, FR)
    assert (a["split"].values == S.assign_splits(f, 1, FR)["split"].values).all()
    assert (a["split"].values != S.assign_splits(f, 2, FR)["split"].values).any()


def test_lots_already_decided_never_move_when_objects_are_added():
    f = fake_flat()
    first = S.assign_splits(f, 1, FR)
    table = dict(zip(first["lot"], first["split"]))
    extra = pd.DataFrame({"museum_name": ["Met", "Met", "Louvre"], "source_key": ["n1", "n2", "n3"],
                          "object_number": ["26.7.9999", "99.99.1", "E 99999"]})   # one old lot, two new lots
    again = S.assign_splits(pd.concat([f, extra], ignore_index=True), 1, FR, existing=table)
    old = again.iloc[: len(first)]
    assert (old["split"].values == first["split"].values).all()
    assert again["split"].notna().all()


def test_lot_table_adds_up():
    sp = S.assign_splits(fake_flat(), 1, FR)
    t = S.lot_table(sp)
    assert t["n_objects"].sum() == len(sp) and t["lot"].is_unique


def test_freeze_refuses_a_changed_test_set(tmp_path):
    f = fake_flat()
    sp = S.assign_splits(f, 1, FR)
    ff = tmp_path / "freeze.json"
    assert "not frozen" in S.check_freeze(sp, ff, 1, FR, write=False)
    assert "frozen now" in S.check_freeze(sp, ff, 1, FR, write=True)
    assert "matches" in S.check_freeze(sp, ff, 1, FR, write=False)
    other = S.assign_splits(f, 2, FR)
    with pytest.raises(SystemExit):
        S.check_freeze(other, ff, 2, FR, write=False)
    assert json.loads(ff.read_text())["n_test"] == int((sp.split == "test").sum())


# ------------------------------------------------------------------ real data
@pytest.fixture(scope="module")
def real():
    if not Path(CONFIG).exists():
        pytest.skip("config file not found")
    cfg = load_config(CONFIG)
    if not Path(cfg["paths"]["gold_flat"]).exists() or "split" not in cfg:
        pytest.skip("source files not found on this machine")
    flat = pd.read_csv(cfg["paths"]["gold_flat"], low_memory=False, dtype={"source_key": str})
    fr = {k: float(cfg["split"][k]) for k in ("train", "validation", "test")}
    return flat, S.assign_splits(flat, int(cfg["split"]["seed"]), fr), fr


def test_every_object_has_one_split(real):
    flat, sp, _ = real
    assert len(sp) == len(flat) == 69250 and sp.card_id.is_unique and sp["split"].isin(S.SPLITS).all()


def test_no_lot_is_on_two_sides(real):
    _, sp, _ = real
    assert (sp.groupby("lot")["split"].nunique() == 1).all()


def test_every_museum_is_80_10_10(real):
    _, sp, fr = real
    share = sp.groupby("museum")["split"].value_counts(normalize=True).unstack()
    assert set(share.index) == {"met", "cleveland", "louvre"}
    for s in S.SPLITS:
        assert (abs(share[s] - fr[s]) < 0.005).all(), share


def test_the_test_set_is_many_lots_not_one(real):
    _, sp, _ = real
    t = sp[sp.split == "test"]
    assert t.lot.nunique() > 400
    assert t.groupby("museum").lot.apply(lambda s: s.value_counts(normalize=True).iloc[0]).max() < 0.3


def test_all_photos_of_an_object_follow_it(real):
    flat, sp, _ = real
    cfgd = load_config(CONFIG)
    mf = Path(cfgd["paths"]["out_dir"]) / "image_manifest.csv"
    if not mf.exists():
        pytest.skip("run build_image_manifest.py first")
    man = pd.read_csv(mf, usecols=["card_id"], encoding="utf-8-sig")
    assert set(man.card_id) <= set(sp.card_id)
