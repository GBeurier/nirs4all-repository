# SPDX-License-Identifier: CeCILL-2.1 OR AGPL-3.0-or-later
"""The experimental publication gate retains exactly admitted recipe bytes."""
from __future__ import annotations

import base64
import hashlib
import json
import sys
from types import SimpleNamespace

import pytest

if sys.platform == "win32":
    pytest.skip("The project service requires POSIX", allow_module_level=True)

from nirs4all_recipes.project_protocol import SUBMISSION_SCHEMA, parse_submission
from nirs4all_recipes.project_public import project_recipe_projection
from nirs4all_recipes.project_store import ProjectStore


def test_experimental_project_snapshot_uses_owner_gate_and_exact_files(tmp_path, make_catalog):
    root = make_catalog(descriptor_overrides={"governance": {"status": "draft", "visibility": "public", "trust": "experimental"}})
    bundle = root / "pipelines" / "demo_pipe"
    files = {name: (bundle / name).read_bytes() for name in ("descriptor.yaml", "pipeline.json", "card.md")}
    entries = [{"relpath": name, "sha256": hashlib.sha256(data).hexdigest(),
                "content_base64": base64.b64encode(data).decode()} for name, data in files.items()]
    submission = parse_submission(json.dumps({"schema": SUBMISSION_SCHEMA, "files": entries}).encode())
    owner = SimpleNamespace(project_id="alpha", principal_id="author")
    store = ProjectStore(tmp_path / "project-store")
    store.add(owner, submission)
    metadata, selected = project_recipe_projection(store.root, owner.project_id, submission.record_id)
    assert selected == files
    assert metadata["trust"] == "experimental"
    assert metadata["functional_validation"] == "not_run"
    assert "project_id" not in metadata and "principal_id" not in metadata
    with pytest.raises(Exception):
        project_recipe_projection(store.root, "another-project", submission.record_id)
