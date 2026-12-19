# SPDX-License-Identifier: CeCILL-2.1 OR AGPL-3.0-or-later
"""Remote resolution: download, verify, and cache bundles by name.

The remote path is used only when a pipeline is not available locally (checkout) or in
the wheel-bundled catalogue. Downloads are HTTPS-only and verified against the
published SHA-256 *before* use; cached under ``<cache>/<id>/<recipe_sha256>/`` so a
changed recipe gets its own directory. GraphSpec cache paths also distinguish
descriptor revisions and declared requirements.
"""

from __future__ import annotations

import urllib.request
from pathlib import Path
from typing import Any

from .canonical import is_sha256, sha256_bytes
from .recipes import execution_requirements, load_recipe_file, load_recipe_text
from .schema import RecipeFormat, validate_execution_requirements, validate_index_contract
from .store import load_descriptor_bytes

_TIMEOUT = 30


class FetchError(Exception):
    """Raised on a download, scheme, or checksum failure."""


def _require_https(url: str) -> None:
    if not url.lower().startswith("https://"):
        raise FetchError(f"refusing non-HTTPS URL: {url!r}")


def http_get(url: str, *, timeout: int = _TIMEOUT) -> bytes:
    """GET *url* over HTTPS and return the raw bytes."""
    _require_https(url)
    request = urllib.request.Request(url, headers={"User-Agent": "nirs4all-repository"})
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - scheme checked above
        data: bytes = response.read()
    return data


def fetch_verified(url: str, expected_sha256: str | None, *, timeout: int = _TIMEOUT) -> bytes:
    """Download *url* and verify its SHA-256 against *expected_sha256* if provided."""
    data = http_get(url, timeout=timeout)
    if expected_sha256 is not None:
        actual = sha256_bytes(data)
        if actual != expected_sha256:
            raise FetchError(f"checksum mismatch for {url}: expected {expected_sha256}, got {actual}")
    return data


def fetch_index(base_url: str, *, timeout: int = _TIMEOUT) -> dict[str, Any]:
    """Fetch and parse ``{base_url}/data/index.json``."""
    import json

    data = http_get(f"{base_url.rstrip('/')}/data/index.json", timeout=timeout)
    parsed = json.loads(data)
    if not isinstance(parsed, dict):
        raise FetchError("remote index.json is not a JSON object")
    validate_index_contract(parsed)
    return parsed


def _write(dest: Path, data: bytes) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)


def materialize_remote(
    entry: dict[str, Any],
    cache_dir: Path,
    *,
    with_artifacts: bool = False,
    verify: bool = True,
    timeout: int = _TIMEOUT,
) -> Path:
    """Download an index *entry*'s bundle into the cache and return its directory.

    Always fetches the descriptor, recipe, and any non-artifact files; fetches artifact
    blobs only when *with_artifacts* is true.
    """
    pipeline_id = str(entry["id"])
    recipe = entry["recipe"]
    if "execution_requirements" in entry:
        validate_execution_requirements(entry["execution_requirements"], framework=entry.get("framework"), recipe_format=recipe.get("format"))
    recipe_sha = str(recipe.get("sha256", "nohash"))
    block = entry["descriptor"]
    raw = fetch_verified(block["url"], block.get("sha256") if verify else None, timeout=timeout)
    descriptor = load_descriptor_bytes(raw)
    target = cache_dir / pipeline_id / recipe_sha
    # Graphs can be identical across dependency revisions. Preserve previously
    # materialized bundles and never fill a missing declaration from the cache.
    requirements = descriptor.recipe.requirements_path
    if descriptor.recipe.format is RecipeFormat.dagml_graph_spec:
        if (entry["id"] != descriptor.id or entry["version"] != descriptor.version
                or recipe["relpath"] != descriptor.recipe.path or recipe.get("format") != descriptor.recipe.format.value):
            raise FetchError("GraphSpec index differs from descriptor")
        target = target / sha256_bytes(raw)
        blocks = [item for item in entry.get("files", []) if item["relpath"] == "requirements.json"]
        if len(blocks) != int(requirements is not None):
            raise FetchError("GraphSpec requirements differ from descriptor")
        if requirements:
            sidecar = blocks[0]
            digest = sidecar.get("sha256")
            if sidecar.get("backend") is not None or sidecar.get("storage") != "inline" or not isinstance(digest, str) or not is_sha256(digest):
                raise FetchError("GraphSpec requirements must be an inline file with a SHA-256 digest")
            target = target / digest
    target.mkdir(parents=True, exist_ok=True)

    def grab(block: dict[str, Any]) -> None:
        expected = block.get("sha256") if verify or block["relpath"] == requirements else None
        data = fetch_verified(block["url"], expected, timeout=timeout)
        if requirements and block["relpath"] == requirements:
            load_recipe_text(data.decode("utf-8"), filename=requirements)
        _write(target / block["relpath"], data)

    _write(target / block["relpath"], raw)
    grab(recipe)
    for block in entry.get("files", []):
        is_artifact = block.get("backend") is not None
        if is_artifact and not with_artifacts:
            continue
        grab(block)
    if "execution_requirements" in entry:
        actual = execution_requirements(load_recipe_file(target / descriptor.recipe.path), descriptor.framework, descriptor.recipe.format)
        if entry["execution_requirements"] != actual:
            raise FetchError("downloaded recipe/descriptor differs from index execution requirements")
    return target
