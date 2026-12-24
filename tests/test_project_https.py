# SPDX-License-Identifier: CeCILL-2.1 OR AGPL-3.0-or-later
"""Project owner HTTPS transport and immutable selection qualification."""
from __future__ import annotations

import asyncio
import json
import ssl
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import yaml

access = pytest.importorskip("nirs4all_access")
from test_project_service import call, principal  # noqa: E402

from nirs4all_repository.project_client import ProjectClient, ProjectClientError  # noqa: E402
from nirs4all_repository.project_service import ProjectService  # noqa: E402
from nirs4all_repository.project_store import ProjectStore  # noqa: E402


@pytest.fixture
def https_owner(tmp_path, monkeypatch):
    cert, key = tmp_path / "cert.pem", tmp_path / "key.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                    "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost",
                    "-keyout", str(key), "-out", str(cert)], check=True, capture_output=True)
    monkeypatch.setenv("SSL_CERT_FILE", str(cert))
    readwrite, a = access.issue_credential(principal())
    readonly, b = access.issue_credential(principal(who="reader", rights=("repository.read",)))
    foreign, c = access.issue_credential(principal(project="b"))
    denied, d = access.issue_credential(principal(who="denied", rights=("datasets.read",)))
    app = ProjectService(ProjectStore(tmp_path / "store"), access.ProjectTokenVerifier([a, b, c, d]))
    observed = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def serve(self):
            observed.append((self.path, self.headers.get("Authorization")))
            if self.path == "/api/repository/v1/principal" and self.headers.get("X-Redirect"):
                self.send_response(302)
                self.send_header("Location", "/sink")
                self.end_headers()
                return
            body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            path = self.path.removeprefix("/api/repository")
            bearer = self.headers.get("Authorization", "").removeprefix("Bearer ")
            status, result, _, _ = asyncio.run(call(app, self.command, path, token=bearer, raw=body))
            raw = json.dumps(result).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        do_GET = serve
        do_POST = serve

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"https://localhost:{server.server_port}/api/repository", (readwrite, readonly, foreign, denied), observed
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


def test_https_upload_and_exact_verified_recipe(https_owner, make_catalog, tmp_path):
    base, (writer, reader, foreign, denied), _ = https_owner
    bundle = make_catalog() / "pipelines" / "demo_pipe"
    recipe = (bundle / "pipeline.json").read_bytes()
    record = ProjectClient(base, token=writer).add(bundle)["record"]
    client = ProjectClient(base, token=reader)
    result = client.get("demo_pipe", version=record["pipeline_version"], record_id=record["record_id"],
                        content_sha256=record["content_sha256"], cache_dir=tmp_path / "cache")
    assert result.project_id == "a" and result.record_id == record["record_id"]
    assert result.recipe_path.read_bytes() == recipe
    assert result.requirements_path is None
    assert result.execution_requirements == record["execution_requirements"]
    assert client.get("demo_pipe", cache_dir=tmp_path / "cache").content_sha256 == record["content_sha256"]
    for credential in (foreign, denied):
        with pytest.raises(ProjectClientError):
            ProjectClient(base, token=credential).get("demo_pipe", cache_dir=tmp_path / "cache")
    for kwargs in ({"version": "wrong"}, {"content_sha256": "0" * 64}, {"record_id": "0" * 64}):
        with pytest.raises(ProjectClientError):
            client.get("demo_pipe", cache_dir=tmp_path / "cache", **kwargs)
    with pytest.raises(ProjectClientError):
        client.add(bundle)


def test_native_graph_and_requirements_remain_exact(https_owner, make_catalog, tmp_path):
    pytest.importorskip("dag_ml")
    from test_native_graph_spec import files_for

    base, (writer, _, _, _), _ = https_owner
    bundle, files = files_for(make_catalog)
    client = ProjectClient(base, token=writer)
    record = client.add(bundle)["record"]
    recipe = client.get("demo_pipe", record_id=record["record_id"], content_sha256=record["content_sha256"],
                        cache_dir=tmp_path / "cache")
    assert recipe.recipe_format == "dag-ml/graph-spec"
    assert recipe.recipe_path.read_bytes() == files["pipeline.json"]
    assert recipe.requirements_path.read_bytes() == files["requirements.json"]


def test_credential_precedence_and_bad_url(https_owner, tmp_path, monkeypatch):
    base, (writer, reader, _, _), _ = https_owner
    token_file = tmp_path / "token"
    token_file.write_text(reader)
    token_file.chmod(0o600)
    monkeypatch.setenv("NIRS4ALL_PROJECT_TOKEN", "wrong")
    assert ProjectClient(base, token=writer, token_file=token_file).principal() == "a"
    assert ProjectClient(base, token_file=token_file).principal() == "a"
    with pytest.raises(ProjectClientError):
        ProjectClient(base, token="", token_file=token_file)
    for bad in ("http://example.org/api/repository", "http://localhost/api/repository",
                base + "?x=1", base + "#x", "https://u:p@example.org"):
        with pytest.raises(ProjectClientError):
            ProjectClient(bad, token=writer)


def test_token_file_hardlink_refuses_before_network(tmp_path):
    token_file = tmp_path / "token"
    token_file.write_text("synthetic-test-credential")
    token_file.chmod(0o600)
    (tmp_path / "alias").hardlink_to(token_file)
    with pytest.raises(ProjectClientError, match="invalid_token_file"):
        ProjectClient("https://example.invalid/api/repository", token_file=token_file)


def test_https_rejects_untrusted_certificate(https_owner, monkeypatch, tmp_path):
    base, (writer, _, _, _), _ = https_owner
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    monkeypatch.delenv("SSL_CERT_DIR", raising=False)
    with pytest.raises(ProjectClientError, match="request_failed"):
        ProjectClient(base, token=writer).principal()
    assert ProjectClient(base, token=writer, ca_file=tmp_path / "cert.pem").principal() == "a"


def test_redirect_does_not_forward_bearer(https_owner):
    base, (writer, _, _, _), observed = https_owner
    client = ProjectClient(base, token=writer)
    client._opener.addheaders.append(("X-Redirect", "1"))
    with pytest.raises(ProjectClientError) as exc:
        client.principal()
    assert exc.value.status == 302
    assert not any(path == "/sink" for path, _ in observed)
    assert writer not in str(exc.value)


def test_ambiguous_version_and_corrupt_transfer(https_owner, make_catalog, tmp_path, monkeypatch):
    base, (writer, _, _, _), _ = https_owner
    bundle = make_catalog() / "pipelines" / "demo_pipe"
    client = ProjectClient(base, token=writer)
    first = client.add(bundle)["record"]
    descriptor = yaml.safe_load((bundle / "descriptor.yaml").read_bytes())
    descriptor["version"] = "2.0.0"
    (bundle / "descriptor.yaml").write_text(yaml.safe_dump(descriptor, sort_keys=False))
    client.add(bundle)
    with pytest.raises(ProjectClientError) as exc:
        client.get("demo_pipe", cache_dir=tmp_path / "cache")
    assert exc.value.status == 409
    original = client.record

    def corrupted(record_id):
        record = original(record_id)
        record["files"][0]["content_base64"] = "eA=="
        return record

    monkeypatch.setattr(client, "record", corrupted)
    with pytest.raises(ProjectClientError):
        client.get("demo_pipe", version=first["pipeline_version"], cache_dir=tmp_path / "cache")
    assert not list((tmp_path / "cache").rglob(first["record_id"]))
