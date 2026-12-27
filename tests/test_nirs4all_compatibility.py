# SPDX-License-Identifier: CeCILL-2.1 OR AGPL-3.0-or-later
"""Compatibility gates of the optional nirs4all integration."""

from __future__ import annotations

import sys
import tomllib
from pathlib import Path

import pytest
from packaging.requirements import Requirement

from nirs4all_recipes.validate import validate_pipeline


def _nirs4all_requirement() -> Requirement:
    pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
    project = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]
    requirements = project["optional-dependencies"]["nirs4all"]
    assert len(requirements) == 1
    return Requirement(requirements[0])


def test_nirs4all_extra_accepts_the_series_1_11() -> None:
    requirement = _nirs4all_requirement()

    assert requirement.specifier.contains("1.11.0")
    for version in ("1.10.0", "1.12.0"):
        assert not requirement.specifier.contains(version), version


def _strict_warnings(make_catalog, recipe) -> list[str]:
    root = make_catalog(recipe=recipe)
    report = validate_pipeline(root, "demo_pipe", strict=True)
    assert report.errors == [] and report.security_findings == []
    return report.warnings


def test_strict_validation_reads_the_recipe_with_the_keywords_of_dag_ml(make_catalog) -> None:
    pytest.importorskip("nirs4all_core", reason="needs Core")
    good = {"split": "kfold", "params": {"n_splits": 3}}
    model = {"model": {"class": "sklearn.linear_model.Ridge"}}
    assert _strict_warnings(make_catalog, [good, model]) == []


def test_strict_validation_names_an_unknown_keyword(make_catalog) -> None:
    pytest.importorskip("nirs4all_core", reason="needs Core")
    (warning,) = _strict_warnings(make_catalog, [{"modl": {"class": "sklearn.linear_model.Ridge"}}])
    assert "unknown step keyword `modl`" in warning


def test_strict_validation_says_when_core_is_absent(make_catalog, monkeypatch) -> None:
    monkeypatch.setitem(sys.modules, "nirs4all_core", None)
    (warning,) = _strict_warnings(make_catalog, [{"model": {"class": "sklearn.linear_model.Ridge"}}])
    assert warning.startswith("strict nirs4all check skipped:")
