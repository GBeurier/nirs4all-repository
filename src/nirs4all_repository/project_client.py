# SPDX-License-Identifier: CeCILL-2.1 OR AGPL-3.0-or-later
"""Project-scoped client for loopback or verified HTTPS owner services."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import ssl
import stat
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .bridge import Pipeline
from .manifest import write_manifests
from .project_protocol import ALLOWED_FILES, HEX, SUBMISSION_SCHEMA, content_identity, digest, record_identity, record_metadata, strict_json, validate_recipe_sources
from .recipes import execution_requirements
from .store import load_descriptor_bytes


def directory(path: Path, *, create: bool = False) -> int:
    """Use the POSIX private-store directory policy for local files."""
    if os.name != "posix":
        raise ProjectClientError("local_files_require_posix")
    from .project_store import directory as open_directory

    return open_directory(path, create=create)


def read_file(fd: int, name: str) -> bytes:
    """Read a local file without following links."""
    from .project_store import read_file as read_local_file

    return read_local_file(fd, name)


class ProjectClientError(Exception):
    """A fixed client failure, with an optional structured HTTP refusal."""

    def __init__(self, code: str, *, status: int | None = None, response: dict | None = None):
        super().__init__(code)
        self.status, self.response = status, response


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> None:
        return None


def _token(token: str | None, token_file: str | Path | None) -> str:
    value = token
    if value is None and token_file is not None:
        if os.name != "posix":
            raise ProjectClientError("local_files_require_posix")
        try:
            fd = os.open(token_file, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except OSError:
            raise ProjectClientError("invalid_token_file") from None
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_size > 1024
                    or info.st_uid != os.getuid() or info.st_nlink != 1):
                raise ProjectClientError("invalid_token_file")
            with os.fdopen(fd, "rb", closefd=False) as stream:
                value = stream.read(1025).decode("ascii").strip()
        except (OSError, UnicodeError):
            raise ProjectClientError("invalid_token_file") from None
        finally:
            os.close(fd)
    if value is None:
        value = os.environ.get("NIRS4ALL_PROJECT_TOKEN")
    if not isinstance(value, str) or not value or len(value) > 1024 or any(c.isspace() or ord(c) < 33 or ord(c) > 126 for c in value):
        raise ProjectClientError("missing_or_invalid_token")
    return value


@dataclass(frozen=True)
class ProjectRecipe:
    """Verified owner bundle and its immutable project identity."""

    path: Path
    recipe_path: Path
    requirements_path: Path | None
    execution_requirements: dict
    project_id: str
    record_id: str
    content_sha256: str
    code: str
    version: str
    recipe_format: str
    framework: str


class ProjectClient:
    """Header-only bearer client with proxies and redirects disabled."""

    def __init__(self, base_url: str, *, token: str | None = None, token_file: str | Path | None = None,
                 ca_file: str | Path | None = None, timeout: float = 35):
        try:
            url = urllib.parse.urlsplit(base_url)
            loopback = url.scheme == "http" and url.hostname in {"127.0.0.1", "::1", "localhost"} and url.port is not None
            if (not url.hostname or not (url.scheme == "https" or loopback)
                    or url.username is not None or url.password is not None or "?" in base_url or "#" in base_url
                    or not re.fullmatch(r"(?:/[A-Za-z0-9._~-]+)*/?", url.path)
                    or any(part in {".", ".."} for part in url.path.split("/"))
                    or any(ord(c) < 33 or ord(c) > 126 for c in base_url)
                    or (url.port is not None and not 1 <= url.port <= 65535)):
                raise ValueError
        except ValueError:
            raise ProjectClientError("invalid_loopback_url") from None
        self._base = base_url.rstrip("/")
        self._credential = _token(token, token_file)
        self._timeout = timeout
        try:
            context = ssl.create_default_context(cafile=str(ca_file) if ca_file is not None else None)
        except (OSError, ValueError):
            raise ProjectClientError("invalid_ca_file") from None
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect(),
                                                  urllib.request.HTTPSHandler(context=context))

    def _request(self, method: str, path: str, body: dict | None = None) -> dict:
        try:
            request = urllib.request.Request(self._base + path, data=json.dumps(body).encode() if body is not None else None,
                                             headers={"Authorization": "Bearer " + self._credential, "Content-Type": "application/json"}, method=method)
            with self._opener.open(request, timeout=self._timeout) as response:
                data = strict_json(response.read())
        except urllib.error.HTTPError as exc:
            try:
                refusal = strict_json(exc.read())
                if not isinstance(refusal, dict):
                    refusal = None
            except Exception:
                refusal = None
            raise ProjectClientError("request_refused", status=exc.code, response=refusal) from None
        except Exception:
            raise ProjectClientError("request_failed") from None
        if not isinstance(data, dict):
            raise ProjectClientError("invalid_response")
        return data

    def add(self, bundle_dir: str | Path) -> dict:
        """Send the descriptor, recipe, declared requirements and optional card exactly."""
        root = Path(bundle_dir).absolute()
        fd = directory(root)
        try:
            raw = read_file(fd, "descriptor.yaml")
            descriptor = load_descriptor_bytes(raw)
            recipe_path = Path(descriptor.recipe.path)
            if recipe_path.is_absolute() or ".." in recipe_path.parts or "\\" in descriptor.recipe.path:
                raise ProjectClientError("invalid_bundle_path")
            # Traverse directories without following symlinks, including refused
            # YAML names: the server must decide the recipe-format refusal.
            recipe_parent = directory(root / recipe_path.parent)
            try:
                recipe = read_file(recipe_parent, recipe_path.name)
            finally:
                os.close(recipe_parent)
            files = {"descriptor.yaml": raw, descriptor.recipe.path: recipe}
            if descriptor.recipe.requirements_path is not None:
                files["requirements.json"] = read_file(fd, "requirements.json")
            if "card.md" in os.listdir(fd):
                files["card.md"] = read_file(fd, "card.md")
            # Name unsupported entries for an explicit refusal without opening or
            # expanding their payloads. Generated owner manifests are excluded.
            for name in os.listdir(fd):
                if name not in {*files, "manifest.json", "ro-crate-metadata.json"}:
                    files[name] = b""
        finally:
            os.close(fd)
        entries = [{"relpath": n, "sha256": digest(b), "content_base64": base64.b64encode(b).decode("ascii")} for n, b in files.items()]
        return self._request("POST", "/v1/records", {"schema": SUBMISSION_SCHEMA, "files": entries})

    def list(self) -> list[dict]:
        records = self._request("GET", "/v1/records").get("records")
        if not isinstance(records, list) or any(not isinstance(r, dict) for r in records):
            raise ProjectClientError("invalid_response")
        return records

    def record(self, record_id: str) -> dict:
        if not HEX.fullmatch(record_id):
            raise ProjectClientError("invalid_record_id")
        return self._request("GET", "/v1/records/" + record_id)

    def principal(self) -> str:
        """Return the project authenticated by the owner service."""
        project = self._request("GET", "/v1/principal").get("project_id")
        if not isinstance(project, str) or not re.fullmatch(r"[a-z0-9_-]{1,63}", project):
            raise ProjectClientError("invalid_response")
        return project

    def resolve(self, code: str, *, version: str | None = None) -> dict:
        """Resolve a code and optional exact descriptor version at the owner."""
        if not isinstance(code, str) or not re.fullmatch(r"[a-z0-9_]{1,128}", code):
            raise ProjectClientError("invalid_code")
        if version is not None and (not isinstance(version, str) or not re.fullmatch(r"[0-9A-Za-z][0-9A-Za-z.+_-]{0,63}", version)):
            raise ProjectClientError("invalid_version")
        return self._request("GET", "/v1/resolve/" + code + ("/" + version if version is not None else ""))

    def get(self, code: str, *, version: str | None = None, record_id: str | None = None,
            content_sha256: str | None = None, cache_dir: str | Path) -> ProjectRecipe:
        """Fetch an immutable bundle into a private, service/project-scoped cache."""
        project = self.principal()
        selected = self.record(record_id) if record_id is not None else self.resolve(code, version=version)
        try:
            rid = selected["record_id"]
            content = selected["content_sha256"]
            if (not HEX.fullmatch(rid) or not HEX.fullmatch(content) or selected["project_id"] != project
                    or selected["pipeline_id"] != code or (version is not None and selected["pipeline_version"] != version)
                    or (record_id is not None and rid != record_id)
                    or (content_sha256 is not None and content != content_sha256)):
                raise ValueError
        except (KeyError, TypeError, ValueError):
            raise ProjectClientError("identity_mismatch") from None
        root = Path(cache_dir).absolute()
        fd = directory(root, create=True)
        try:
            if os.fstat(fd).st_mode & 0o077:
                raise ProjectClientError("cache_not_private")
        finally:
            os.close(fd)
        namespace = hashlib.sha256((self._base + "\0" + project).encode()).hexdigest()
        parent = root / namespace
        fd = directory(parent, create=True)
        try:
            if os.fstat(fd).st_mode & 0o077:
                raise ProjectClientError("cache_not_private")
        finally:
            os.close(fd)
        stage = Path(tempfile.mkdtemp(prefix=".stage-", dir=parent))
        target = parent / rid
        try:
            pipeline = self.materialize(rid, stage / "bundle", expected_project=project, expected_content=content,
                                        expected_record=selected)
            try:
                os.rename(pipeline.path, target)
            except OSError:
                # Never trust a pre-existing cache entry: verify exact bytes against
                # the newly verified transfer before reusing it.
                existing = directory(target)
                try:
                    if os.fstat(existing).st_mode & 0o077:
                        raise ProjectClientError("cache_not_private")
                    for item in selected["files"]:
                        raw = read_file(existing, item["relpath"])
                        if len(raw) != item["size_bytes"] or digest(raw) != item["sha256"]:
                            raise ProjectClientError("cache_corrupt")
                finally:
                    os.close(existing)
            descriptor = pipeline.descriptor
            return ProjectRecipe(target, target / descriptor.recipe.path,
                                 target / descriptor.recipe.requirements_path if descriptor.recipe.requirements_path else None,
                                 selected["execution_requirements"], project, rid, content, code,
                                 selected["pipeline_version"], selected["recipe_format"], selected["framework"])
        finally:
            shutil.rmtree(stage, ignore_errors=True)

    def materialize(self, record_id: str, dest: str | Path, *, expected_project: str | None = None,
                    expected_content: str | None = None, expected_record: dict | None = None) -> Pipeline:
        """Verify source digests and construct a Pipeline directly, with no fallback."""
        record = self.record(record_id)
        try:
            entries = record["files"]
            names = [f["relpath"] for f in entries]
            if len(names) != len(set(names)) or set(names) - ALLOWED_FILES or not {"descriptor.yaml", "pipeline.json"} <= set(names):
                raise ValueError
            files = {}
            for entry in entries:
                raw = base64.b64decode(entry["content_base64"], validate=True)
                if digest(raw) != entry["sha256"] or len(raw) != entry["size_bytes"]:
                    raise ValueError
                files[entry["relpath"]] = raw
            descriptor = load_descriptor_bytes(files["descriptor.yaml"])
            validate_recipe_sources(descriptor, files)
            if (record["record_id"] != record_id or record_identity(descriptor.id, descriptor.version) != record_id
                    or content_identity(entries) != record["content_sha256"]
                    or any(record[key] != value for key, value in record_metadata(descriptor).items())):
                raise ValueError
            observations = execution_requirements(strict_json(files["pipeline.json"]), descriptor.framework, descriptor.recipe.format)
            if observations != record["execution_requirements"]:
                raise ValueError
            if ((expected_project is not None and record["project_id"] != expected_project)
                    or (expected_content is not None and record["content_sha256"] != expected_content)
                    or (expected_record is not None and any(record[key] != expected_record[key] for key in
                        ("project_id", "pipeline_id", "pipeline_version", "execution_requirements")))):
                raise ValueError
            if expected_record is not None:
                def metadata(items: list[dict]) -> list[dict]:
                    return [{k: entry[k] for k in ("relpath", "sha256", "size_bytes")} for entry in items]

                if metadata(entries) != metadata(expected_record["files"]):
                    raise ValueError
        except Exception:
            raise ProjectClientError("invalid_response") from None
        dest = Path(dest)
        dest.mkdir(mode=0o700, parents=False, exist_ok=False)
        for name, raw in files.items():
            (dest / name).write_bytes(raw)
        write_manifests(dest, descriptor)
        pipeline = Pipeline(descriptor, dest)
        pipeline.verify()
        return pipeline
