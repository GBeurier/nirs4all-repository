# SPDX-License-Identifier: CeCILL-2.1 OR AGPL-3.0-or-later
"""Every class path of the stored recipes can be imported with nirs4all 1.11."""

from __future__ import annotations

import importlib
from importlib.metadata import PackageNotFoundError, version

import pytest

import nirs4all_repository as n4r
from nirs4all_repository.recipes import python_reference_root, recipe_class_refs

#: Left nirs4all 1.11 and is planned in n4m; the path changes when the class exists there.
PLANNED_IN_N4M = {"nirs4all.operators.models.sklearn.aom_pls_classifier.AOMPLSClassifier"}


def _release(package: str) -> tuple[int, ...]:
    try:
        return tuple(int(part) for part in version(package).split(".")[:2])
    except PackageNotFoundError:
        return (0,)


@pytest.mark.skipif(_release("nirs4all") < (1, 11), reason="needs nirs4all 1.11")
def test_every_recipe_class_can_be_imported(repo_root):
    pytest.importorskip("n4m")
    references = {ref for entry in n4r.get_pipeline_list(root=repo_root)
                  for pipe in [n4r.get_pipeline(entry["id"], root=repo_root)]
                  for ref in recipe_class_refs(pipe.recipe(), pipe.descriptor.recipe.format)}
    assert any(ref.startswith("n4m.") for ref in references)
    missing = []
    for reference in sorted(references - PLANNED_IN_N4M):
        # The other libraries are optional: a recipe with XGBoost or TabPFN needs their installation.
        if python_reference_root(reference) in {"nirs4all", "n4m", "sklearn"}:
            module, _, name = reference.rpartition(".")
            try:
                getattr(importlib.import_module(module), name)
            except (ImportError, AttributeError):
                missing.append(reference)
    assert missing == []
