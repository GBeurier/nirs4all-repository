# SPDX-License-Identifier: CeCILL-2.1 OR AGPL-3.0-or-later
"""Hosted public acquisition uses real owner parsing and exact source bytes.

Transport doubles isolate the Recipes boundary; real HTTP/host acceptance is
covered by the Server integration batch, not claimed by these unit tests.
"""
from __future__ import annotations

import builtins
import copy
import hashlib
import json
import os
import stat
import sys
from pathlib import Path
from types import ModuleType

import pytest
import yaml

import nirs4all_recipes as n4r
from nirs4all_recipes.bridge import Pipeline
from nirs4all_recipes.public_client import PublicPreset, PublicPresetError, fetch_public, get_public
from nirs4all_recipes.store import load_descriptor_bytes

PUBLICATION_ID = "a" * 32
SERVER_URL = "https://example.invalid"
requires_posix_cache = pytest.mark.skipif(os.name != "posix", reason="Hosted cache requires POSIX private files")


@pytest.fixture
def public_bundle(make_catalog):
    recipe = {
        "name": "Preserve all recipe content",
        "pipeline": [
            {"branch": {"raw": [{"class": "sklearn.preprocessing.StandardScaler", "params": {"with_mean": False}}],
                        "other": [{"class": "sklearn.preprocessing.MinMaxScaler"}]}},
            {"model": {"class": "sklearn.cross_decomposition.PLSRegression", "params": {"n_components": 2}}},
        ],
        "search": {"strategy": "grid", "parameters": {"model.n_components": [1, 2, 3]}},
        "targets": {"names": ["protein", "moisture"], "weights": [1.0, 0.5]},
    }
    root = make_catalog(recipe=recipe, descriptor_overrides={
        "governance": {"status": "draft", "visibility": "public", "trust": "experimental"},
        "provenance": {"generated_by": "synthetic-public-client-test", "notes": "Asserted provenance retained."},
    })
    bundle = root / "pipelines/demo_pipe"
    # Deliberately retain noncanonical whitespace and CRLF; materialization must
    # never reserialize the descriptor, recipe or card.
    (bundle / "pipeline.json").write_bytes((json.dumps(recipe, indent=3) + "\r\n").encode())
    files = {name: (bundle / name).read_bytes() for name in ("descriptor.yaml", "pipeline.json", "card.md")}
    return files


def public_detail(files, *, publication_id=PUBLICATION_ID):
    descriptor = load_descriptor_bytes(files["descriptor.yaml"])
    return {
        "publication_id": publication_id, "destination": "recipes",
        "projection": {
            "schema": "recipes.project-public-recipe/v1", "id": descriptor.id,
            "name": descriptor.name, "version": descriptor.version, "license": descriptor.license,
            "framework": descriptor.framework.value, "recipe_format": descriptor.recipe.format.value,
            "trust": "experimental", "static_validation": "passed_at_ingest", "functional_validation": "not_run",
        },
        "files": [{"name": name, "sha256": hashlib.sha256(raw).hexdigest(), "size_bytes": len(raw)}
                  for name, raw in files.items()],
    }


@pytest.fixture
def hosted(monkeypatch, public_bundle):
    class TransportError(Exception):
        def __init__(self, *, status=None):
            self.status = status
            super().__init__("synthetic_transport_failure")

    class Client:
        files = public_bundle
        detail = public_detail(public_bundle)
        detail_calls = 0
        downloads = []
        arguments = []
        active = True
        fail_after_download = False

        def __init__(self, base_url, *, timeout=60.0, ca_bundle=None):
            self.arguments.append((base_url, timeout, ca_bundle))

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def get_publication(self, publication_id):
            type(self).detail_calls += 1
            assert publication_id == PUBLICATION_ID
            if not self.active:
                raise TransportError(status=404)
            return copy.deepcopy(self.detail)

        def download_file(self, publication_id, name, destination):
            assert publication_id == PUBLICATION_ID
            self.downloads.append(name)
            fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as stream:
                stream.write(self.files[name])
            if self.fail_after_download:
                type(self).active = False

    package = ModuleType("nirs4all_server")
    package.__path__ = []
    module = ModuleType("nirs4all_server.public_client")
    module.PublicClient = Client
    module.PublicClientError = TransportError
    monkeypatch.setitem(sys.modules, "nirs4all_server", package)
    monkeypatch.setitem(sys.modules, "nirs4all_server.public_client", module)
    return Client


@pytest.mark.skipif(os.name == "posix", reason="Non-POSIX cache refusal")
@pytest.mark.parametrize("acquire", [n4r.get_public, n4r.fetch_public])
def test_non_posix_cache_refuses_before_download(hosted, tmp_path, acquire):
    with pytest.raises(PublicPresetError, match="^local_files_require_posix$"):
        acquire(PUBLICATION_ID, server_url=SERVER_URL, cache_dir=tmp_path)
    assert hosted.detail_calls == 1
    assert not hosted.downloads
    assert not (tmp_path / "hosted-public").exists()


@requires_posix_cache
def test_exact_public_files_and_owner_load_keep_full_recipe(hosted, public_bundle, tmp_path):
    original = copy.deepcopy(hosted.detail)
    preset = get_public(PUBLICATION_ID, server_url=SERVER_URL, cache_dir=tmp_path,
                        timeout=12.0, ca_bundle=Path("/synthetic/ca.pem"))
    assert isinstance(preset, PublicPreset)
    assert preset.publication_id == PUBLICATION_ID
    assert preset.record == original == hosted.detail
    assert hosted.arguments == [(SERVER_URL, 12.0, Path("/synthetic/ca.pem"))]
    assert not hasattr(preset, "project_id") and not hasattr(preset, "record_id")
    assert {name: (preset.directory / name).read_bytes() for name in public_bundle} == public_bundle
    assert {path.name for path in preset.directory.iterdir()} == {*public_bundle, "manifest.json", "ro-crate-metadata.json"}
    assert "hosted-public" in preset.directory.parts
    assert stat.S_IMODE(preset.directory.stat().st_mode) == 0o700
    assert all(stat.S_IMODE(path.stat().st_mode) == 0o600 for path in preset.directory.iterdir())
    pipeline = preset.load()
    assert isinstance(pipeline, Pipeline)
    expected = json.loads(public_bundle["pipeline.json"])
    actual = pipeline.recipe()
    assert actual == expected
    assert list(actual) == list(expected)
    assert list(actual["pipeline"][0]["branch"]) == ["raw", "other"]
    assert pipeline.descriptor.provenance.notes == "Asserted provenance retained."
    assert pipeline.descriptor.governance.trust.value == "experimental"
    assert preset.record["projection"]["functional_validation"] == "not_run"
    # The established bridge explicitly refuses root fields that it cannot retain.
    with pytest.raises(Exception, match="root fields would be lost"):
        pipeline.to_nirs4all()


@requires_posix_cache
def test_current_detail_is_read_before_reusing_exact_cache(hosted, tmp_path):
    first = get_public(PUBLICATION_ID, server_url=SERVER_URL, cache_dir=tmp_path)
    downloads = list(hosted.downloads)
    calls = hosted.detail_calls
    second = fetch_public(PUBLICATION_ID, server_url=SERVER_URL, cache_dir=tmp_path)
    assert second.directory == first.directory
    assert second.record == first.record
    assert hosted.detail_calls == calls + 1
    assert hosted.downloads == downloads


@requires_posix_cache
def test_withdrawal_refuses_despite_cached_bytes(hosted, tmp_path):
    preset = get_public(PUBLICATION_ID, server_url=SERVER_URL, cache_dir=tmp_path)
    hosted.active = False
    with pytest.raises(PublicPresetError, match="public_request_failed") as caught:
        get_public(PUBLICATION_ID, server_url=SERVER_URL, cache_dir=tmp_path)
    assert caught.value.status == 404
    assert preset.directory.is_dir()


@requires_posix_cache
def test_withdrawal_during_transfer_does_not_publish_cache(hosted, tmp_path):
    hosted.fail_after_download = True
    with pytest.raises(PublicPresetError, match="public_request_failed"):
        get_public(PUBLICATION_ID, server_url=SERVER_URL, cache_dir=tmp_path)
    assert not list(tmp_path.glob("hosted-public/*/" + PUBLICATION_ID))
    assert not list(tmp_path.glob("hosted-public/*/.stage-*"))


@pytest.mark.parametrize("name", ["pipeline.json", "descriptor.yaml", "card.md", "manifest.json"])
@requires_posix_cache
def test_corrupt_cache_refuses_without_redownload_or_fallback(hosted, tmp_path, name):
    preset = get_public(PUBLICATION_ID, server_url=SERVER_URL, cache_dir=tmp_path)
    (preset.directory / name).write_bytes(b"tampered")
    downloads = list(hosted.downloads)
    with pytest.raises(PublicPresetError):
        get_public(PUBLICATION_ID, server_url=SERVER_URL, cache_dir=tmp_path)
    assert hosted.downloads == downloads
    with pytest.raises(PublicPresetError):
        preset.load()


@requires_posix_cache
def test_cache_is_scoped_by_service_and_publication(hosted, tmp_path):
    first = get_public(PUBLICATION_ID, server_url=SERVER_URL, cache_dir=tmp_path)
    second = get_public(PUBLICATION_ID, server_url="https://other.invalid", cache_dir=tmp_path)
    assert first.directory != second.directory
    assert first.directory.name == second.directory.name == PUBLICATION_ID
    assert "private-projects" not in first.directory.parts


@pytest.mark.parametrize("field,value", [
    ("schema", "recipes.project-public-recipe/v2"), ("trust", "official"),
    ("trust", "community"), ("static_validation", "unknown"),
    ("functional_validation", "passed"), pytest.param("id", "another_recipe", marks=requires_posix_cache),
])
def test_projection_claims_and_descriptor_must_match(hosted, tmp_path, field, value):
    hosted.detail["projection"][field] = value
    expected = "public_recipe_refused" if field == "id" else "invalid_public_preset"
    with pytest.raises(PublicPresetError, match=expected):
        get_public(PUBLICATION_ID, server_url=SERVER_URL, cache_dir=tmp_path)


@pytest.mark.parametrize("mutation", ["destination", "identity", "extra", "duplicate", "missing", "unknown",
                                      pytest.param("digest", marks=requires_posix_cache),
                                      pytest.param("size", marks=requires_posix_cache)])
def test_invalid_public_detail_or_source_integrity_refuses(hosted, tmp_path, mutation):
    if mutation == "destination":
        hosted.detail["destination"] = "arena"
    elif mutation == "identity":
        hosted.detail["publication_id"] = "b" * 32
    elif mutation == "extra":
        hosted.detail["project_id"] = "must-not-be-public"
    elif mutation == "duplicate":
        hosted.detail["files"].append(copy.deepcopy(hosted.detail["files"][0]))
    elif mutation == "missing":
        hosted.detail["files"] = [item for item in hosted.detail["files"] if item["name"] != "pipeline.json"]
    elif mutation == "unknown":
        hosted.detail["files"][0]["name"] = "payload.n4a"
    elif mutation == "digest":
        hosted.detail["files"][0]["sha256"] = "0" * 64
    elif mutation == "size":
        hosted.detail["files"][0]["size_bytes"] += 1
    expected = "cache_corrupt" if mutation in {"digest", "size"} else "invalid_public_preset"
    with pytest.raises(PublicPresetError, match=expected):
        get_public(PUBLICATION_ID, server_url=SERVER_URL, cache_dir=tmp_path)
    assert not list(tmp_path.glob("hosted-public/*/" + PUBLICATION_ID))


@requires_posix_cache
def test_curated_security_scan_cannot_be_widened_by_environment(hosted, monkeypatch, tmp_path):
    hosted.files["pipeline.json"] = b'{"pipeline":[{"class":"os.system","params":{"command":"synthetic"}}]}'
    hosted.detail = public_detail(hosted.files)
    monkeypatch.setenv("NIRS4ALL_RECIPES_ALLOWLIST", "os")
    with pytest.raises(PublicPresetError, match="public_recipe_refused"):
        get_public(PUBLICATION_ID, server_url=SERVER_URL, cache_dir=tmp_path)


@requires_posix_cache
def test_requirements_preserve_exact_native_sidecar_without_framework_execution(hosted, tmp_path):
    descriptor = yaml.safe_load(hosted.files["descriptor.yaml"])
    descriptor["framework"] = "dag-ml"
    descriptor["recipe"] = {"format": "dag-ml/graph-spec", "path": "pipeline.json", "schema_version": 1,
                            "requirements_path": "requirements.json"}
    hosted.files["descriptor.yaml"] = yaml.safe_dump(descriptor, sort_keys=False).encode()
    graph = {"id": "synthetic:public", "interface": {"inputs": [], "outputs": []},
             "nodes": [], "edges": [], "search_space_fingerprint": None,
             "metadata": {"targets": ["protein"], "search": {"choices": [1, 2]}}}
    hosted.files["pipeline.json"] = (json.dumps(graph, indent=3) + "\n").encode()
    requirements = b'{ "owner":"dag-ml", "versions":[1], "unknown":null }\r\n'
    hosted.files["requirements.json"] = requirements
    hosted.detail = public_detail(hosted.files)
    preset = get_public(PUBLICATION_ID, server_url=SERVER_URL, cache_dir=tmp_path)
    assert (preset.directory / "requirements.json").read_bytes() == requirements
    pipeline = preset.load()
    assert pipeline.descriptor.recipe.requirements_path == "requirements.json"
    assert pipeline.to_dagml() == graph
    assert pipeline.execution_requirements()["unknown"]


@requires_posix_cache
def test_undeclared_requirement_attachment_refuses(hosted, tmp_path):
    hosted.files["requirements.json"] = b"{}"
    hosted.detail = public_detail(hosted.files)
    with pytest.raises(PublicPresetError, match="public_recipe_refused"):
        get_public(PUBLICATION_ID, server_url=SERVER_URL, cache_dir=tmp_path)


@requires_posix_cache
def test_acquisition_and_load_do_not_import_recipe_components(hosted, monkeypatch, tmp_path):
    original_import = builtins.__import__

    def without_frameworks(name, *args, **kwargs):
        if name.split(".")[0] in {"nirs4all", "dag_ml", "sklearn", "numpy"}:
            pytest.fail("public recipe acquisition must not import recipe components")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", without_frameworks)
    preset = get_public(PUBLICATION_ID, server_url=SERVER_URL, cache_dir=tmp_path)
    assert preset.load().recipe()["targets"]["names"] == ["protein", "moisture"]


def test_missing_optional_server_support_explicitly_refuses(monkeypatch, tmp_path):
    original_import = builtins.__import__

    def without_server(name, *args, **kwargs):
        if name == "nirs4all_server.public_client":
            raise ImportError("synthetic unavailable optional dependency")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", without_server)
    with pytest.raises(PublicPresetError, match="hosted_public_support_unavailable"):
        get_public(PUBLICATION_ID, server_url=SERVER_URL, cache_dir=tmp_path)


@pytest.mark.parametrize("value", ["demo_pipe", "a" * 64, "A" * 32, "../" + PUBLICATION_ID, None])
def test_only_explicit_publication_ids_are_accepted(value, tmp_path):
    with pytest.raises(PublicPresetError, match="invalid_publication_id"):
        get_public(value, server_url=SERVER_URL, cache_dir=tmp_path)


@requires_posix_cache
def test_public_facades_return_the_public_handle(hosted, tmp_path):
    first = n4r.get_public(PUBLICATION_ID, server_url=SERVER_URL, cache_dir=tmp_path)
    second = n4r.fetch_public(PUBLICATION_ID, server_url=SERVER_URL, cache_dir=tmp_path)
    assert isinstance(first, PublicPreset) and isinstance(second, PublicPreset)
    assert first.directory == second.directory


@requires_posix_cache
def test_symlink_or_nonprivate_cache_file_refuses(hosted, tmp_path):
    preset = get_public(PUBLICATION_ID, server_url=SERVER_URL, cache_dir=tmp_path)
    card = preset.directory / "card.md"
    card.chmod(0o644)
    with pytest.raises(PublicPresetError, match="cache_not_private"):
        get_public(PUBLICATION_ID, server_url=SERVER_URL, cache_dir=tmp_path)
    card.unlink()
    card.symlink_to(tmp_path / "outside")
    with pytest.raises(PublicPresetError):
        get_public(PUBLICATION_ID, server_url=SERVER_URL, cache_dir=tmp_path)
