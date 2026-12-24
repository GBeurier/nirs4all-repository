# SPDX-License-Identifier: CeCILL-2.1 OR AGPL-3.0-or-later
"""Owner gate for explicitly released experimental project recipes."""
from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

from .project_store import ProjectStore
from .schema import Trust
from .store import load_descriptor_bytes


def project_recipe_projection(root: Path, project_id: str, record_id: str) -> tuple[dict[str, Any], dict[str, bytes]]:
    """Read a verified project record and apply the experimental publication gate.

    Exact submitted bytes remain unchanged. This records no functional validation
    and does not grant official or community trust.
    """
    record = ProjectStore(root).read(project_id, record_id, include_files=True)
    files = {item["relpath"]: base64.b64decode(item["content_base64"], validate=True) for item in record["files"]}
    descriptor = load_descriptor_bytes(files["descriptor.yaml"])
    if descriptor.governance.trust is not Trust.experimental:
        raise ValueError("experimental_trust_required")
    if descriptor.publication_blockers():
        raise ValueError("publication_requirements_unsatisfied")
    return ({"schema": "repository.project-public-recipe/v1", "id": descriptor.id, "name": descriptor.name,
             "version": descriptor.version, "license": descriptor.license, "framework": descriptor.framework.value,
             "recipe_format": descriptor.recipe.format.value, "trust": "experimental",
             "static_validation": record["static_validation"], "functional_validation": "not_run"}, files)
