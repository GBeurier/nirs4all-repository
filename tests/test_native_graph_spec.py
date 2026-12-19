# SPDX-License-Identifier: CeCILL-2.1 OR AGPL-3.0-or-later
"""Exact native GraphSpec preservation through Repository's production paths."""

from __future__ import annotations

import base64
import copy
import importlib
import json
import sys
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

if sys.platform == "win32":
    pytest.skip("Project materialization requires POSIX", allow_module_level=True)

import nirs4all_repository as repository
from nirs4all_repository.builder import build_catalog
from nirs4all_repository.native_graph import NativeGraphRefusal, validate_graph_spec
from nirs4all_repository.project_client import ProjectClient, ProjectClientError
from nirs4all_repository.project_protocol import SUBMISSION_SCHEMA, Refusal, content_identity, digest, parse_submission
from nirs4all_repository.project_store import ProjectStore
from nirs4all_repository.schema import EXECUTION_REQUIREMENTS_UNKNOWN, Recipe
from nirs4all_repository.store import load_index


def graph():
    return {"id": "synthetic:graph", "interface": {"inputs": [], "outputs": []}, "nodes": [
        {"id": "node:a", "kind": "transform", "operator": {"type": "sklearn.preprocessing.StandardScaler"},
         "params": {"with_mean": False, "preserved": [None, True, 2.5]},
         "ports": {"inputs": [], "outputs": []}, "metadata": {}, "seed_label": "a"}],
        "edges": [], "search_space_fingerprint": None,
        "metadata": {"target": {"names": ["protein"]}, "search": {"choices": [1, 2]}}}


def files_for(make_catalog, *, with_requirements=True, value=None):
    recipe = {"format": "dag-ml/graph-spec", "path": "pipeline.json", "schema_version": 1}
    if with_requirements:
        recipe["requirements_path"] = "requirements.json"
    root = make_catalog(framework="dag-ml", recipe=value or graph(), descriptor_overrides={"recipe": recipe})
    bundle = root / "pipelines/demo_pipe"
    if with_requirements:
        (bundle / "requirements.json").write_bytes(b'{ "owner": "dag-ml", "versions": [1, 2], "unknown": null }\n')
    return bundle, {path.name: path.read_bytes() for path in bundle.iterdir()}


def submission(files):
    return parse_submission(json.dumps({"schema": SUBMISSION_SCHEMA, "files": [
        {"relpath": name, "sha256": digest(raw), "content_base64": base64.b64encode(raw).decode("ascii")}
        for name, raw in files.items()]}).encode())


def principal():
    return SimpleNamespace(project_id="native", principal_id="synthetic-writer")


@pytest.mark.parametrize("version", [None, 2, True, "1"])
def test_native_graph_requires_exact_declared_contract_version(version):
    with pytest.raises(ValidationError):
        Recipe(format="dag-ml/graph-spec", path="pipeline.json", schema_version=version)


@pytest.mark.parametrize("with_requirements", [False, True])
def test_graph_and_declared_requirements_roundtrip_exactly(make_catalog, tmp_path, with_requirements):
    pytest.importorskip("dag_ml")
    _bundle, files = files_for(make_catalog, with_requirements=with_requirements)
    parsed = submission(files)
    store = ProjectStore(tmp_path / "private-store")
    status, result = store.add(principal(), parsed)
    assert status == 201 and result["record"]["recipe_format"] == "dag-ml/graph-spec"
    record = store.read("native", parsed.record_id, include_files=True)
    assert {item["relpath"]: base64.b64decode(item["content_base64"]) for item in record["files"]} == files
    assert record["execution_status"] == "not_executed"
    assert "execution_profiles" in record["execution_requirements"]["unknown"]
    assert store.add(principal(), parsed)[0] == 200
    # Owner bridge returns the complete GraphSpec tree and never compiles DSL.
    client = ProjectClient.__new__(ProjectClient)
    client.record = lambda rid: store.read("native", rid, include_files=True)
    pipeline = client.materialize(parsed.record_id, tmp_path / "copy")
    assert pipeline.execution_requirements()["python_module_roots"] == ["sklearn"]
    assert pipeline.to_dagml() == graph()
    pipeline.verify()


@pytest.mark.parametrize("declared", [True, False])
def test_undeclared_or_missing_requirements_refuse_before_staging(make_catalog, declared):
    _bundle, files = files_for(make_catalog, with_requirements=declared)
    if declared:
        files.pop("requirements.json")
    else:
        files["requirements.json"] = b"{}"
    with pytest.raises(Refusal) as caught:
        submission(files)
    assert caught.value.body["error"] == "recipe_requirements_selection_mismatch"


def test_missing_owner_validator_has_explicit_refusal_and_cleans_staging(make_catalog, tmp_path, monkeypatch):
    from nirs4all_repository import native_graph

    def absent(name):
        raise ImportError("synthetic unavailable owner")

    monkeypatch.setattr(native_graph.importlib, "import_module", absent)
    _bundle, files = files_for(make_catalog)
    store = ProjectStore(tmp_path / "private-store")
    with pytest.raises(Refusal) as caught:
        store.add(principal(), submission(files))
    assert caught.value.body["error"] == "dagml_graph_validator_unavailable"
    assert store.list("native") == []
    assert list((tmp_path / "private-store/projects/native/staging").iterdir()) == []


def test_invalid_graph_is_refused_by_dag_owner(make_catalog, tmp_path):
    pytest.importorskip("dag_ml")
    invalid = copy.deepcopy(graph())
    invalid["nodes"][0]["id"] = ""
    bundle, files = files_for(make_catalog, value=invalid)
    with pytest.raises(Refusal) as caught:
        ProjectStore(tmp_path / "private-store").add(principal(), submission(files))
    assert caught.value.body["error"] == "dagml_graph_invalid"
    with pytest.raises(NativeGraphRefusal, match="dagml_graph_invalid"):
        build_catalog(bundle.parents[1])
    assert not (bundle / "manifest.json").exists()


def test_security_failure_precedes_owner_import(make_catalog, tmp_path, monkeypatch):
    from nirs4all_repository import native_graph

    def forbidden(name):
        pytest.fail("security-refused recipes must not import the owner")

    monkeypatch.setattr(native_graph.importlib, "import_module", forbidden)
    dangerous = copy.deepcopy(graph())
    dangerous["nodes"][0]["operator"] = {"type": "os.system"}
    _bundle, files = files_for(make_catalog, value=dangerous)
    with pytest.raises(Refusal) as caught:
        ProjectStore(tmp_path / "private-store").add(principal(), submission(files))
    assert caught.value.body["error"] == "security_refused"


def test_dedicated_client_sends_requirement_source_bytes(make_catalog, monkeypatch):
    bundle, files = files_for(make_catalog)
    client = ProjectClient.__new__(ProjectClient)
    captured = []

    def capture(method, path, body):
        captured.append(body)
        return {"status": "synthetic capture"}

    monkeypatch.setattr(client, "_request", capture)
    client.add(bundle)
    assert len(captured) == 1
    assert {item["relpath"]: base64.b64decode(item["content_base64"])
            for item in captured[0]["files"]} == files


def test_remote_requirements_follow_their_own_digest(make_catalog, tmp_path, monkeypatch):
    """Same graph, new environment lock. Old clients must retain their pinned bytes."""
    pytest.importorskip("dag_ml")
    transport = importlib.import_module("nirs4all_repository.fetch")
    bundle, files = files_for(make_catalog)
    root = bundle.parents[1]
    build_catalog(root)
    entry = load_index(root)["pipelines"]["demo_pipe"]
    monkeypatch.setattr(transport, "http_get", lambda url, **kwargs: files[url.rsplit("/", 1)[-1]])
    cache = tmp_path / "cache"
    first = transport.materialize_remote(entry, cache)
    prior = files["requirements.json"]
    assert (first / "requirements.json").read_bytes() == prior
    assert (first / "pipeline.json").read_bytes() == files["pipeline.json"]
    files["requirements.json"] = b'{"version":"2.0.0"}'
    with pytest.raises(transport.FetchError, match="checksum mismatch"):
        transport.materialize_remote(entry, cache)
    (bundle / "requirements.json").write_bytes(files["requirements.json"])
    build_catalog(root)
    updated = load_index(root)["pipelines"]["demo_pipe"]
    second = transport.materialize_remote(updated, cache)
    assert (second / "requirements.json").read_bytes() == files["requirements.json"]
    assert (first / "requirements.json").read_bytes() == prior
    # Updating only the descriptor version must also leave the previous copy intact.
    old = files["descriptor.yaml"]
    files["descriptor.yaml"] = old.replace(b"version: 1.0.0", b"version: 1.0.1")
    (bundle / "descriptor.yaml").write_bytes(files["descriptor.yaml"])
    build_catalog(root)
    third = transport.materialize_remote(load_index(root)["pipelines"]["demo_pipe"], cache)
    assert (third / "descriptor.yaml").read_bytes() == files["descriptor.yaml"] != old
    assert (second / "descriptor.yaml").read_bytes() == old


@pytest.mark.parametrize("damage", ["missing", "duplicate", "no_digest", "artifact"])
def test_remote_graph_refuses_incomplete_index_even_with_warm_cache(make_catalog, tmp_path, monkeypatch, damage):
    pytest.importorskip("dag_ml")
    transport = importlib.import_module("nirs4all_repository.fetch")
    bundle, files = files_for(make_catalog)
    build_catalog(bundle.parents[1])
    entry = load_index(bundle.parents[1])["pipelines"]["demo_pipe"]
    monkeypatch.setattr(transport, "http_get", lambda url, **kwargs: files[url.rsplit("/", 1)[-1]])
    cache = tmp_path / "cache"
    transport.materialize_remote(entry, cache)
    block, = [f for f in entry["files"] if f["relpath"] == "requirements.json"]
    if damage == "missing":
        entry["files"].remove(block)
    elif damage == "duplicate":
        entry["files"].append(block.copy())
    elif damage == "no_digest":
        del block["sha256"]
    else:
        block["backend"] = "joblib"
    with pytest.raises(transport.FetchError, match="requirements"):
        transport.materialize_remote(entry, cache)


def packaged():
    """A packaged SDK controller is identified by its graph node, without an import."""
    value = graph()
    value["nodes"][0].update(id="model:packaged", kind="model", operator={"type": "example:sgd.one_pass"},
                             params={}, metadata={"controller_id": "controller:example.python.sgd"})
    return value


def test_packaged_graph_survives_both_transports(make_catalog, tmp_path, monkeypatch):
    pytest.importorskip("dag_ml")
    bundle, files = files_for(make_catalog, value=packaged())
    root = bundle.parents[1]
    requirements = b'{ "distribution": "n4a-example-sgd", "version": "1.0.0", "codec": "example.sgd.predict.json.v1" }\n'
    (bundle / "requirements.json").write_bytes(requirements)
    build_catalog(root)
    transport = importlib.import_module("nirs4all_repository.fetch")

    def get_bytes(url, **kwargs):
        return ((root / "catalog" if url.endswith("/index.json") else bundle) / url.rsplit("/", 1)[-1]).read_bytes()

    monkeypatch.setattr(transport, "http_get", get_bytes)
    remote = repository.get("demo_pipe", cache_dir=tmp_path / "cache")
    store = ProjectStore(tmp_path / "store")
    client = ProjectClient.__new__(ProjectClient)

    def transfer(method, path, body=None):
        if method == "POST":
            return store.add(principal(), parse_submission(json.dumps(body).encode()))[1]
        return store.read("native", path.rsplit("/", 1)[-1], include_files=True)

    monkeypatch.setattr(client, "_request", transfer)
    record = client.add(remote.path)["record"]
    copy = client.materialize(record["record_id"], tmp_path / "copy")
    for pipe in (remote, copy):
        assert pipe.to_dagml() == packaged()
        assert (pipe.path / "pipeline.json").read_bytes() == files["pipeline.json"]
        assert (pipe.path / pipe.descriptor.recipe.requirements_path).read_bytes() == requirements
        assert pipe.execution_requirements() == record["execution_requirements"]
    assert record["execution_requirements"]["unknown"] == list(EXECUTION_REQUIREMENTS_UNKNOWN)
    assert record["execution_requirements"]["python_module_roots"] == []
    assert record["execution_status"] == "not_executed"
    assert "n4a_example_sgd" not in sys.modules


@pytest.mark.parametrize("damage", ["missing", "extra", "schema", "record_id", "recipe_format", "task", "execution_status", "observations"])
def test_client_refuses_inconsistent_record_before_writing(make_catalog, tmp_path, monkeypatch, damage):
    pytest.importorskip("dag_ml")
    _, files = files_for(make_catalog, with_requirements=damage != "extra")
    store = ProjectStore(tmp_path / "store")
    parsed = submission(files)
    store.add(principal(), parsed)
    response = store.read("native", parsed.record_id, include_files=True)
    if damage == "missing":
        response["files"] = [f for f in response["files"] if f["relpath"] != "requirements.json"]
    elif damage == "extra":
        response["files"].append({"relpath": "requirements.json", "content_base64": "e30=", "size_bytes": 2, "sha256": digest(b"{}")})
    elif damage == "observations":
        response["execution_requirements"]["unknown"] = []
    else:
        response[damage] = "wrong"
    response["content_sha256"] = content_identity(response["files"])
    client = ProjectClient.__new__(ProjectClient)
    monkeypatch.setattr(client, "record", lambda _: response)
    dest = tmp_path / "copy"
    with pytest.raises(ProjectClientError, match="invalid_response"):
        client.materialize(parsed.record_id, dest)
    assert not dest.exists()


def test_invalid_requirements_refused_without_owner_import(make_catalog, monkeypatch):
    bundle, files = files_for(make_catalog)
    files["requirements.json"] = b'{"a":1,"a":2}'
    (bundle / "requirements.json").write_bytes(files["requirements.json"])
    monkeypatch.setattr(importlib, "import_module", lambda name: pytest.fail("unexpected import"))
    with pytest.raises(Refusal, match="requirements_not_strict_json"):
        submission(files)
    with pytest.raises(ValueError, match="duplicate JSON"):
        build_catalog(bundle.parents[1])


def test_graph_unicode_escapes_have_a_stable_owner_refusal():
    pytest.importorskip("dag_ml")
    value = graph()
    value["nodes"][0]["id"] = "\ud800"
    with pytest.raises(NativeGraphRefusal, match="dagml_graph_invalid"):
        validate_graph_spec(value)


def test_published_graph_preserves_nested_recipe_and_requirements(make_catalog, tmp_path, monkeypatch):
    pytest.importorskip("dag_ml")
    from nirs4all_repository.site.build import build_site

    transport = importlib.import_module("nirs4all_repository.fetch")
    bundle, files = files_for(make_catalog)
    (bundle / "graphs").mkdir()
    (bundle / "graphs/notes.txt").write_text("local notes", encoding="utf-8")
    (bundle / "pipeline.json").rename(bundle / "graphs/workflow.json")
    (bundle / "descriptor.yaml").write_bytes(files["descriptor.yaml"].replace(b"pipeline.json", b"graphs/workflow.json"))
    root = bundle.parents[1]
    build_catalog(root, base_url="https://example.invalid")
    output = build_site(root, tmp_path / "site")
    assert not (output / "data/pipelines/demo_pipe/graphs/notes.txt").exists()
    monkeypatch.setattr(transport, "http_get", lambda url, **kwargs: (output / url.removeprefix("https://example.invalid/")).read_bytes())
    entry = load_index(root)["pipelines"]["demo_pipe"]
    downloaded = transport.materialize_remote(entry, tmp_path / "cache")
    assert (downloaded / "graphs/workflow.json").read_bytes() == files["pipeline.json"]
    assert (downloaded / "requirements.json").read_bytes() == files["requirements.json"]
