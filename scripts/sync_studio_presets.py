#!/usr/bin/env python3
"""Import Studio's authored presets, written with the n4m classes that nirs4all 1.11 runs."""

from __future__ import annotations

import argparse
import hashlib
import subprocess
from pathlib import Path

import yaml

from nirs4all_recipes.builder import build_catalog
from nirs4all_recipes.canonical import validate_json_value, write_ordered_json
from nirs4all_recipes.recipes import RecipeError, normalize_nirs4all_steps, validate_recipe_structure
from nirs4all_recipes.schema import RecipeFormat
from nirs4all_recipes.security import scan_config


class _UniqueKeyLoader(yaml.SafeLoader):
    """Refuse duplicate source keys before YAML can silently overwrite values."""


def _unique_mapping(loader: _UniqueKeyLoader, node: yaml.MappingNode, deep: bool = False) -> dict:
    loader.flatten_mapping(node)
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in result:
            raise RecipeError(f"duplicate YAML object key: {key!r}")
        result[key] = loader.construct_object(value_node, deep=deep)
    return result


_UniqueKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _unique_mapping)


#: Series of nirs4all that runs the written recipes: its nodes are the classes of n4m.
NIRS4ALL_SERIES = ">=1.11,<1.12"

_OLD = "nirs4all.operators."
#: Classes that left nirs4all, as Studio still writes them: the n4m class of the same
#: computation, and the old default values where those of n4m differ.
N4M_CLASSES: dict[str, tuple[str, dict]] = {
    f"{_OLD}transforms.scalers.StandardNormalVariate": ("n4m.roles.SNV", {}),
    f"{_OLD}transforms.nirs.MultiplicativeScatterCorrection": ("n4m.roles.MSC", {}),
    f"{_OLD}transforms.nirs.ExtendedMultiplicativeScatterCorrection": ("n4m.roles.EMSC", {}),
    f"{_OLD}transforms.nirs.SavitzkyGolay": ("n4m.roles.SavitzkyGolay", {"window_length": 11, "polyorder": 3, "mode": "interp"}),
    f"{_OLD}transforms.nirs.ASLSBaseline": ("n4m.roles.AsLS", {}),
    f"{_OLD}transforms.signal.Detrend": ("n4m.roles.Detrend", {}),
    f"{_OLD}transforms.signal.Gaussian": ("n4m.roles.Gaussian", {"order": 2}),
    f"{_OLD}transforms.wavelet_denoise.WaveletDenoise": ("n4m.roles.WaveletDenoise", {"level": 5}),
    f"{_OLD}transforms.orthogonalization.OSC": ("n4m.roles.OSC", {}),
    f"{_OLD}transforms.feature_selection.FlexiblePCA": ("n4m.roles.FlexiblePCA", {"n_components": 0.95}),
    f"{_OLD}splitters.splitters.SPXYFold": ("n4m.roles.SPXYFold", {}),
    f"{_OLD}models.sklearn.plsda.PLSDA": ("n4m.roles.PLSDA", {"n_components": 5}),
    f"{_OLD}models.sklearn.ikpls.IKPLS": ("n4m.roles.PLSRegression", {"n_components": 10}),
    f"{_OLD}models.sklearn.aom_pls.AOMPLSRegressor": ("n4m.roles.AOMPLS", {}),
}
#: Old parameters without a counterpart: they chose a backend, or the class never used them.
_DROPPED = {
    f"{_OLD}splitters.splitters.SPXYFold": {"random_state"},
    f"{_OLD}models.sklearn.ikpls.IKPLS": {"backend"},
    f"{_OLD}models.sklearn.aom_pls.AOMPLSRegressor": {"scale_x"},
}
#: The old O-PLS was an orthogonal filter, then a PLS that scales the filtered spectra again.
#: ``n4m.roles.OPLS`` does not scale again, so the recipe writes the two steps.
_FILTERED_PLS = {f"{_OLD}models.sklearn.opls.OPLS": "n4m.roles.PLSRegression"}
#: The old class filtered with the class numbers 0, 1, 2 as if they were a quantity: the recipe takes the
#: classifier of n4m, which has one column for each class.
_OPLSDA = f"{_OLD}models.sklearn.oplsda.OPLSDA"


def _with_n4m_classes(node: object) -> object:
    if isinstance(node, list):
        return [_with_n4m_classes(item) for item in node]
    if isinstance(node, str) and node in N4M_CLASSES:
        name, defaults = N4M_CLASSES[node]
        return {"class": name, "params": dict(defaults)} if defaults else name
    if not isinstance(node, dict):
        return node
    if node.get("framework") == "pytorch" and "function" in node:  # nirs4all 1.11 names a network as a class.
        return {"class": node["function"]}
    old = node.get("class")
    if old not in N4M_CLASSES:
        return {key: _with_n4m_classes(value) for key, value in node.items()}
    name, defaults = N4M_CLASSES[old]
    given = {key: value for key, value in node.get("params", {}).items() if key not in _DROPPED.get(old, ())}
    params = {**defaults, **given}
    return {"class": name, **({"params": params} if params else {})}


def without_osc(node: object) -> object:
    """Leave OSC out of a classification recipe: it reads the class numbers 0, 1, 2 as a quantity.

    The scores then depend on the names of the classes. A choice that only offered OSC goes too.
    """
    if isinstance(node, list):
        kept = [without_osc(item) for item in node
                if (item.get("class") if isinstance(item, dict) else item) != "n4m.roles.OSC"]
        return [item for item in kept if item != {"_or_": [None]}]
    return {key: without_osc(value) for key, value in node.items()} if isinstance(node, dict) else node


def rewrite_for_n4m(recipe: dict) -> dict:
    """Write a Studio recipe with the n4m classes that nirs4all 1.11 runs."""
    root = "pipeline" if "pipeline" in recipe else "steps"
    steps, filtered = [], []
    for step in recipe[root]:
        model = step.get("model") if isinstance(step, dict) else None
        if isinstance(model, dict) and model.get("class") in _FILTERED_PLS:
            params = model["params"]
            # The filter acts on the steps that follow it, so this model comes last.
            filtered += [{"class": "n4m.roles.OSC", "params": {"n_components": params["n_components"]}},
                         {**step, "model": {"class": _FILTERED_PLS[model["class"]], "params": {"n_components": params["pls_components"]}}}]
        elif isinstance(model, dict) and model.get("class") == _OPLSDA:
            # n4m counts all components: those of the orthogonal filter, then those of the PLS.
            kept = model["params"]["pls_components"]
            steps.append({**step, "model": {"class": "n4m.roles.OPLSDA", "params": {"n_components": model["params"]["n_components"] + kept, "pls_components": kept}}})
        else:
            steps.append(_with_n4m_classes(step))
    return {**recipe, root: steps + filtered}


def sync(studio: Path, root: Path) -> None:
    """Write a provenance snapshot and one repository bundle per task variant."""
    presets = []
    source_files = {}
    sources = []
    for source in sorted((studio / "api" / "presets").glob("*.yaml")):
        data = yaml.load(source.read_text(encoding="utf-8"), Loader=_UniqueKeyLoader)
        # YAML is source transport only. Refuse values JSON would coerce, and check
        # every variant before writing any bundle or changing the snapshot.
        validate_json_value(data)
        data["variants"] = {task: rewrite_for_n4m(variant) for task, variant in data["variants"].items()}
        if "classification" in data["variants"]:
            data["variants"]["classification"] = without_osc(data["variants"]["classification"])
        for variant in data["variants"].values():
            recipe = {key: value for key, value in variant.items() if key != "format"}
            validate_recipe_structure(recipe, RecipeFormat.nirs4all_pipeline_config)
            scan_config(recipe, RecipeFormat.nirs4all_pipeline_config).raise_for_findings()
        sources.append((source, data))
    if not sources:
        raise ValueError(f"No Studio presets found in {studio}")
    commit = subprocess.check_output(["git", "-C", str(studio), "rev-parse", "HEAD"], text=True).strip()
    for source, data in sources:
        source_files[source.name] = hashlib.sha256(source.read_bytes()).hexdigest()
        default = data["default_variant"]
        default_recipe = {key: value for key, value in data["variants"][default].items() if key != "format"}
        data.update(available_variants=list(data["variants"]), steps_count=len(normalize_nirs4all_steps(default_recipe)))
        data["catalog_variants"] = {}
        for task, variant in data["variants"].items():
            pid = f"studio_{data['id']}_{task}"
            data["catalog_variants"][task] = pid
            target = root / "pipelines" / pid
            target.mkdir(parents=True, exist_ok=True)
            recipe = {key: value for key, value in variant.items() if key != "format"}
            write_ordered_json(target / "pipeline.json", recipe)
            descriptor = {
                "schema_version": 1, "id": pid,
                "name": f"{data['name']} ({task.title()})", "summary": data["description"],
                "framework": "nirs4all", "kind": "recipe", "task": task,
                "tags": ["studio_preset", data["id"], task], "version": "1.1.0",
                "license": "CeCILL-2.1 OR AGPL-3.0-or-later", "created_at": "2026-10-30", "updated_at": "2026-12-24",
                "authors": [{"name": "Gregory Beurier", "affiliation": "CIRAD"}],
                "recipe": {"format": "nirs4all/pipeline-config", "path": "pipeline.json"},
                "provenance": {"generated_by": "nirs4all-studio preset import", "source": f"nirs4all-studio/api/presets/{source.name}", "notes": f"Written with the classes of n4m for nirs4all {NIRS4ALL_SERIES}"},
                "governance": {"status": "draft", "visibility": "public", "trust": "community"},
            }
            (target / "descriptor.yaml").write_text(yaml.safe_dump(descriptor, sort_keys=False, allow_unicode=True), encoding="utf-8", newline="\n")
            (target / "card.md").write_text(
                f"# {data['name']}\n\n{data['description']}\n\n"
                f"Imported from the Studio **{task}** preset and written with the classes of `n4m`, for nirs4all `{NIRS4ALL_SERIES}`. "
                f"Complexity: {data['complexity']}/10.\n\n"
                "This recipe has not been evaluated by the repository.\n", encoding="utf-8", newline="\n",
            )
        presets.append(data)
    snapshot = {
        "source": "nirs4all-studio/api/presets",
        "commit": commit,
        "files_sha256": source_files,
        "presets": sorted(presets, key=lambda preset: preset["complexity"]),
    }
    write_ordered_json(root / "catalog" / "studio-presets.json", snapshot)
    build_catalog(root)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--studio", type=Path, required=True)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    sync(args.studio.resolve(), args.root.resolve())
