# SPDX-License-Identifier: CeCILL-2.1 OR AGPL-3.0-or-later
"""Every nirs4all recipe is read by Core and runs with nirs4all 1.11 on a small dataset."""

from __future__ import annotations

import importlib.util
import json
import warnings
from pathlib import Path

import pytest

from nirs4all_recipes.recipes import is_n4m_method, normalize_nirs4all_steps, python_reference_root, recipe_class_refs
from nirs4all_recipes.schema import RecipeFormat
from nirs4all_recipes.store import list_pipeline_ids
from nirs4all_recipes.validate import read_with_core

nirs4all = pytest.importorskip("nirs4all")

ROOT = Path(__file__).resolve().parents[1]
IDS = list_pipeline_ids(ROOT)
FEW = {"count": 2, "n_trials": 2, "epochs": 1, "patience": 1, "n_splits": 2}
# A choice can ask for more than 40 rows allow, such as 30 components after a PCA that keeps one.
TOO_SMALL = ("components", "spectral features")


def _steps(pipeline_id):
    recipe = json.loads((ROOT / "pipelines" / pipeline_id / "pipeline.json").read_text(encoding="utf-8"))
    return normalize_nirs4all_steps(recipe)


def _installed(step):
    """TabPFN downloads its weights at the first fit, so its steps are left out too."""
    references = recipe_class_refs([step], RecipeFormat.nirs4all_pipeline_config)
    roots = {python_reference_root(name) for name in references} - {None}
    if any(name.startswith("nirs4all.operators.models.pytorch.") for name in references):
        roots.add("torch")
    return "tabpfn" not in roots and all(importlib.util.find_spec(root) for root in roots)


def _short(node):
    """The same steps with few variants, few trials and small models."""
    if isinstance(node, list):
        return [_short(item) for item in node]
    if not isinstance(node, dict):
        return node
    short = {key: min(value, FEW[key]) if key in FEW and isinstance(value, int) else _short(value) for key, value in node.items()}
    if "n_estimators" in short:
        given = short["n_estimators"]
        short["n_estimators"] = 5 if isinstance(given, int) else ["int", 4, 6] if given[0] == "int" else [4, 5]
    return short


def _dataset(classes):
    import numpy as np

    draw = np.random.default_rng(3)
    axis, amount, kind = np.linspace(1100, 2300, 200), draw.uniform(8, 16, 80), draw.permutation(80) % 3

    def band(place):
        return np.exp(-(((axis - place) / 60) ** 2))

    # The band at 2100 is the same in every sample: SNV needs one to keep the amount of the first.
    spectra = 0.3 + 0.04 * amount[:, None] * band(1500) + 0.1 * kind[:, None] * band(1900) + band(2100)
    spectra = spectra * draw.uniform(0.9, 1.1, (80, 1)) + draw.normal(0, 0.002, (80, 200))
    return spectra, np.array(["a", "b", "c"])[kind] if classes else amount, {"train": 60, "test": slice(60, 80)}


def _run(steps, classes=False):
    import numpy as np

    with warnings.catch_warnings(record=True) as said:
        warnings.simplefilter("always")
        result = nirs4all.run(steps, _dataset(classes), save_artifacts=False, verbose=0, random_state=1)
    failed = [str(one.message) for one in said if "failed and" in str(one.message)]
    assert [text for text in failed if not any(limit in text for limit in TOO_SMALL)] == []
    assert np.isfinite(result.best_score)
    return result


@pytest.mark.parametrize("pipeline_id", IDS)
def test_core_reads_every_recipe(pipeline_id):
    read = read_with_core(ROOT / "pipelines" / pipeline_id / "pipeline.json")
    assert read["steps"] == len(_steps(pipeline_id))
    assert read["variants"] >= 1
    assert [text for text in read["warnings"] if "no seed" not in text] == []


@pytest.mark.parametrize("pipeline_id", IDS)
def test_every_recipe_runs(pipeline_id, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    steps = [_short(step) for step in _steps(pipeline_id) if _installed(step)]
    if not any("model" in step for step in steps if isinstance(step, dict)):
        pytest.skip("no library of its models is installed")
    _run(steps, classes=pipeline_id.endswith("_classification"))


def test_every_choice_of_a_sweep_runs(tmp_path, monkeypatch):
    """The short sweeps draw a few of the choices, so each distinct one runs here before one PLS."""
    monkeypatch.chdir(tmp_path)
    choices = {}

    def collect(node):
        if isinstance(node, dict):
            for item in node.get("_or_", []) if "param" not in node else []:
                if item is not None:
                    choices[json.dumps(item)] = item
            node = list(node.values())
        for item in node if isinstance(node, list) else []:
            collect(item)

    for pipeline_id in IDS:
        collect(_steps(pipeline_id))
    assert len(choices) > 20
    result = _run([{"_or_": list(choices.values())}, {"split": "kfold", "params": {"n_splits": 2}}, {"model": {"class": "n4m:models.pls.pls_regression", "params": {"n_components": 1}}}])
    assert len(result.top(100)) == len(choices)


@pytest.mark.parametrize("pipeline_id", IDS)
def test_a_recipe_of_native_methods_runs_without_python(pipeline_id):
    """Core alone runs it, as in the other languages, and gives the scores of nirs4all."""
    recipe = json.loads((ROOT / "pipelines" / pipeline_id / "pipeline.json").read_text(encoding="utf-8"))
    names = recipe_class_refs(recipe, RecipeFormat.nirs4all_pipeline_config)
    if not all(is_n4m_method(name) for name in names):
        assert pipeline_id != "core_portable_snv_savgol_pls"
        pytest.skip("it names classes of Python")
    import n4m

    x, y, parts = _dataset(classes=False)
    rows = {"targets": [y.tolist()], "partitions": ["train"] * parts["train"] + ["test"] * len(y[parts["test"]])}
    data = nirs4all.command("dataset", record={"matrices": [x.tolist()], "rows": rows})
    request = {"dataset": data["dataset"], "pipeline": {"schema": "dag-ml.pipeline-dsl.v1", "dsl": recipe}}
    alone = nirs4all.command("run", {"run_id": "run:recipe", "methods_library": n4m.library_path()}, request)
    best = nirs4all.command("results", record={"model": alone, "request": {"name": "best"}})["rows"]["final"]
    assert best["test_score"] == pytest.approx(_run(recipe).best_score, rel=1e-12)


@pytest.mark.parametrize("page", ["README.md", "docs/index.md"])
def test_the_first_example_of_a_page_runs(page, tmp_path, monkeypatch, capsys):
    import numpy as np

    example = (ROOT / page).read_text(encoding="utf-8").split("```python\n")[1].split("```")[0]
    spectra, values, parts = _dataset(classes=False)
    (tmp_path / "my_dataset").mkdir()
    for name, rows in (("cal", slice(parts["train"])), ("val", parts["test"])):
        np.savetxt(tmp_path / f"my_dataset/X{name}.csv", spectra[rows], delimiter=";", header=";".join(map(str, range(1100, 2300, 6))), comments="")
        np.savetxt(tmp_path / f"my_dataset/Y{name}.csv", values[rows], header="protein", comments="")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("NIRS4ALL_RECIPES_ROOT", str(ROOT))
    exec(compile(example, page, "exec"), {})
    rmse, r2 = map(float, capsys.readouterr().out.split()[-2:])
    assert rmse < 1 and r2 > 0.8
