# SPDX-License-Identifier: CeCILL-2.1 OR AGPL-3.0-or-later
"""The evaluation compares each partition with its own recorded score."""

from __future__ import annotations

import sys
from types import ModuleType, SimpleNamespace

import pytest

import nirs4all_recipes as n4r
from nirs4all_recipes import evaluate


@pytest.mark.parametrize(("test_score", "status"), [(0.15, "validated"), (0.12, "validated"), (0.5, "failed")])
def test_each_partition_has_its_own_score(repo_root, monkeypatch, test_score, status):
    package = ModuleType("nirs4all")
    package.run = lambda recipe, data: SimpleNamespace(best={"scores": {"val": {"rmse": 0.1}, "test": {"rmse": test_score}}})
    monkeypatch.setitem(sys.modules, "nirs4all", package)
    monkeypatch.setattr(evaluate, "_load_reference_dataset", lambda pipeline: None)
    outcome = evaluate.evaluate_pipeline(n4r.get("snv_savgol_pls", root=repo_root))
    assert outcome.computed == {"val_rmse": 0.1, "test_rmse": test_score}
    assert outcome.status.value == status


def test_a_partition_without_a_score_is_refused():
    with pytest.raises(evaluate.EvaluationError, match="no r2 on the partition 'val'"):
        evaluate._metric_value(SimpleNamespace(best={"scores": {"test": {"r2": 0.9}}}), "r2", "val")
