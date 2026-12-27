#!/usr/bin/env python3
"""Validate the Recipes V1 surface and read every recipe with the Core of the installed nirs4all."""

from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import sys
import tomllib
from pathlib import Path
from typing import Any

from packaging.requirements import Requirement

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "contracts" / "public-v1-surface.n4a.json"
SCHEMA_VERSION = "n4a.recipes-public-v1-surface/v1"


class SurfaceContractError(RuntimeError):
    """Raised when the declared Recipes surface does not match the code."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise SurfaceContractError(message)


def _load_contract() -> dict[str, Any]:
    data = json.loads(CONTRACT.read_text(encoding="utf-8"))
    _require(data.get("schema_version") == SCHEMA_VERSION, f"unsupported contract schema, expected {SCHEMA_VERSION}")
    _require(data.get("surface_id") == "nirs4all.recipes.catalog", "unexpected surface id")
    return data


def _load_recipes_package() -> Any:
    source = str(ROOT / "src")
    if source not in sys.path:
        sys.path.insert(0, source)
    import nirs4all_recipes

    return nirs4all_recipes


def validate_recipes_surface(contract: dict[str, Any]) -> dict[str, Any]:
    """Validate the declared package API, dependency window, and recipe set."""
    package = _load_recipes_package()
    distribution = contract["distribution"]
    _require(package.__version__ == distribution["version"], "package version differs from contract")
    _require(package.__all__ == contract["public_exports"], "public exports differ from contract")

    actual_signatures = {name: str(inspect.signature(getattr(package, name))) for name in contract["callable_signatures"]}
    _require(actual_signatures == contract["callable_signatures"], "callable signatures differ from contract")
    for name in contract["provider_entry_points"]:
        _require(name in package.__all__ and callable(getattr(package, name)), f"missing provider entry point: {name}")

    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    requirement = project["optional-dependencies"]["nirs4all"]
    _require(requirement == [contract["nirs4all_integration"]["extra_requirement"]], "nirs4all extra differs from contract")

    recipe_ids = [entry["id"] for entry in package.list(root=ROOT, framework="nirs4all")]
    # These recipes must stay in the catalogue; new entries are additive.
    baseline_ids = contract["nirs4all_integration"]["recipe_ids"]
    _require(set(baseline_ids).issubset(recipe_ids), "nirs4all recipe set is missing contract recipes")
    for pipeline_id in recipe_ids:
        pipeline = package.get_pipeline(pipeline_id, root=ROOT)
        _require(package.get_bundle(pipeline_id, root=ROOT) == pipeline.path, f"bundle mismatch: {pipeline_id}")
        _require(isinstance(pipeline.to_nirs4all(), (dict, list)), f"recipe is not a mapping or list: {pipeline_id}")

    return {
        "distribution": distribution,
        "public_exports": contract["public_exports"],
        "provider_entry_points": contract["provider_entry_points"],
        "recipe_ids": baseline_ids,
        "additional_recipe_ids": [pid for pid in recipe_ids if pid not in baseline_ids],
    }


def load_recipes(contract: dict[str, Any]) -> dict[str, Any]:
    """Read every nirs4all recipe with the Core of the installed nirs4all."""
    import nirs4all

    requirement = Requirement(contract["nirs4all_integration"]["extra_requirement"])
    _require(requirement.specifier.contains(nirs4all.__version__), f"nirs4all {nirs4all.__version__} is outside {requirement.specifier}")

    package = _load_recipes_package()
    from nirs4all_recipes.validate import read_with_core

    loaded: list[str] = []
    for entry in package.list(root=ROOT, framework="nirs4all"):
        read = read_with_core(package.get_bundle(entry["id"], root=ROOT) / "pipeline.json")
        refused = [text for text in read["warnings"] if text.startswith("DAG-ML does not read")]
        _require(not refused, f"{entry['id']}: {refused}")
        loaded.append(entry["id"])
    return {"version": nirs4all.__version__, "recipes_loaded": loaded}


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--surface-only",
        action="store_true",
        help="Validate the Recipes package surface without nirs4all.",
    )
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    try:
        contract = _load_contract()
        report = {
            "schema_version": SCHEMA_VERSION,
            "surface_id": contract["surface_id"],
            "contract_sha256": hashlib.sha256(CONTRACT.read_bytes()).hexdigest(),
            "surface": validate_recipes_surface(contract),
            "nirs4all": None if args.surface_only else load_recipes(contract),
            "status": "passed",
        }
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0
    except (ImportError, OSError, KeyError, TypeError, ValueError, SurfaceContractError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
