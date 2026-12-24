# SPDX-License-Identifier: CeCILL-2.1 OR AGPL-3.0-or-later
"""Executable contract of the public Recipes surface."""

from __future__ import annotations

import importlib.util
import sys
from functools import wraps
from pathlib import Path
from types import ModuleType

import pytest
from packaging.requirements import Requirement

ROOT = Path(__file__).resolve().parents[1]


def _load_checker() -> ModuleType:
    path = ROOT / "scripts" / "check_public_v1_surface.py"
    spec = importlib.util.spec_from_file_location("check_public_v1_surface", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_public_v1_surface_contract_matches_recipes() -> None:
    checker = _load_checker()
    contract = checker._load_contract()

    report = checker.validate_recipes_surface(contract)

    assert report["distribution"] == {
        "name": "nirs4all-recipes",
        "version": "0.3.0",
        "namespace": "nirs4all_recipes",
    }
    assert report["provider_entry_points"] == [
        "get_pipeline_list",
        "get_pipeline",
        "get_bundle",
    ]
    assert len(report["recipe_ids"]) == 5
    assert len(report["additional_recipe_ids"]) == 20


def test_contract_recipes_remain_required(monkeypatch) -> None:
    checker = _load_checker()
    package = checker._load_recipes_package()
    original_list = package.list

    @wraps(original_list)
    def without_required_recipe(**kwargs):
        return [entry for entry in original_list(**kwargs) if entry["id"] != "msc_pls"]

    monkeypatch.setattr(package, "list", without_required_recipe)
    with pytest.raises(checker.SurfaceContractError, match="missing contract recipes"):
        checker.validate_recipes_surface(checker._load_contract())


def test_every_recipe_loads_with_the_public_nirs4all() -> None:
    nirs4all = pytest.importorskip("nirs4all")
    checker = _load_checker()
    contract = checker._load_contract()
    if not Requirement(contract["nirs4all_integration"]["extra_requirement"]).specifier.contains(nirs4all.__version__):
        pytest.skip("needs the nirs4all series of the extra")

    assert len(checker.load_recipes(contract)["recipes_loaded"]) == 25


def test_recipes_refuse_a_nirs4all_outside_the_extra(monkeypatch) -> None:
    old = ModuleType("nirs4all")
    old.__version__ = "1.10.0"  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "nirs4all", old)
    checker = _load_checker()
    with pytest.raises(checker.SurfaceContractError, match="1.10.0 is outside"):
        checker.load_recipes(checker._load_contract())
