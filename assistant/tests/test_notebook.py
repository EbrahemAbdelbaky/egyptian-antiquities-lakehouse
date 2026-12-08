"""The Colab notebook is generated code: every code cell must at least be valid Python, and the settings must be where we say."""
import ast
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import make_notebook as MN  # noqa: E402


def code_cells():
    nb = MN.build()
    return [("".join(c["source"])) for c in nb["cells"] if c["cell_type"] == "code"]


def test_every_code_cell_is_valid_python():
    for i, src in enumerate(code_cells()):
        clean = "\n".join(l for l in src.split("\n") if not l.lstrip().startswith(("!", "%")))
        ast.parse(clean, filename=f"cell{i}")


def test_notebook_is_valid_json_and_has_the_settings_cell():
    nb = MN.build()
    s = json.loads(json.dumps(nb))
    assert s["nbformat"] == 4
    settings = [c for c in code_cells() if "SETTINGS" in c][0]
    for name in ["PACK_ZIP", "OUT_DIR", "MODEL", "TRAIN_N", "GRAD_ACC", "LR", "MAX_LEN", "TIME_BUDGET_MIN", "EVAL_N_TEST"]:
        assert name in settings


def test_data_helpers_used_by_the_notebook_exist():
    import colab_data as CD
    src = "\n".join(code_cells())
    for fn in ["load_jsonl", "build_messages", "training_item", "generation_item"]:
        assert f"CD.{fn}" in src and hasattr(CD, fn)


def test_kaggle_variant_is_valid_python_and_has_no_colab_or_drive_parts():
    nb = MN.build("kaggle")
    srcs = ["".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code"]
    for i, src in enumerate(srcs):
        clean = "\n".join(l for l in src.split("\n") if not l.lstrip().startswith(("!", "%")))
        ast.parse(clean, filename=f"kaggle-cell{i}")
    joined = "\n".join(srcs)
    assert "google.colab" not in joined and "/content/" not in joined and "drive.mount" not in joined
    assert "/kaggle/working/run1" in joined and "/kaggle/input" in joined and 'CUDA_VISIBLE_DEVICES' in joined
    assert nb["metadata"]["kaggle"]["isInternetEnabled"] is True
    assert "PACK_ZIP" not in joined, "the Kaggle cells must not refer to the Drive zip path"


def test_both_variants_have_the_same_cells_after_the_platform_parts():
    a = [c for c in MN.build("colab")["cells"] if c["cell_type"] == "code"]
    b = [c for c in MN.build("kaggle")["cells"] if c["cell_type"] == "code"]
    assert len(a) == len(b)
    same = sum(1 for x, y in zip(a, b) if x["source"] == y["source"])
    assert same >= len(a) - 4, "only cells 1-4 (install, settings, data location, smoke-test folder) may differ between the two platforms"
