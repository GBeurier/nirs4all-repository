# SPDX-License-Identifier: CeCILL-2.1 OR AGPL-3.0-or-later
"""Explicit anonymous acquisition of hosted experimental Repository recipes.

The optional Server client owns HTTP. Repository validates its own descriptors,
recipes and security policy without executing or qualifying the recipe.
"""
from __future__ import annotations

import errno
import hashlib
import os
import re
import shutil
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .bridge import Pipeline
from .manifest import write_manifests
from .project_protocol import ALLOWED_FILES, HEX, VERSION, digest, strict_json
from .recipes import validate_recipe_structure
from .schema import PipelineDescriptor
from .security import scan_pipeline_bundle
from .settings import get_settings
from .store import GENERATED_FILES, load_descriptor_bytes

_PUBLICATION_ID = re.compile(r"[0-9a-f]{32}")
_SCHEMA = "repository.project-public-recipe/v1"
_PROJECTION_KEYS = {
    "schema", "id", "name", "version", "license", "framework", "recipe_format",
    "trust", "static_validation", "functional_validation",
}


class PublicPresetError(Exception):
    """A fixed public acquisition refusal, optionally carrying an HTTP status."""

    def __init__(self, code: str, *, status: int | None = None):
        super().__init__(code)
        self.status = status


def _detail(record: Any, publication_id: str) -> dict[str, Any]:
    """Validate the public owner envelope without inventing private identity."""
    try:
        if (not isinstance(record, dict) or set(record) != {"publication_id", "destination", "projection", "files"}
                or record["publication_id"] != publication_id or record["destination"] != "repository"):
            raise ValueError
        projection = record["projection"]
        if (not isinstance(projection, dict) or set(projection) != _PROJECTION_KEYS
                or any(not isinstance(value, str) or not value for value in projection.values())
                or projection["schema"] != _SCHEMA or projection["trust"] != "experimental"
                or projection["static_validation"] != "passed_at_ingest"
                or projection["functional_validation"] != "not_run"):
            raise ValueError
        files = record["files"]
        if not isinstance(files, list) or not 2 <= len(files) <= 4:
            raise ValueError
        names = []
        for item in files:
            if (not isinstance(item, dict) or set(item) != {"name", "sha256", "size_bytes"}
                    or not isinstance(item["name"], str) or item["name"] not in ALLOWED_FILES
                    or not isinstance(item["sha256"], str) or not HEX.fullmatch(item["sha256"])
                    or type(item["size_bytes"]) is not int or item["size_bytes"] < 0):
                raise ValueError
            names.append(item["name"])
        if len(names) != len(set(names)) or not {"descriptor.yaml", "pipeline.json"} <= set(names):
            raise ValueError
    except (KeyError, TypeError, ValueError):
        raise PublicPresetError("invalid_public_preset") from None
    return record


def _directory(path: Path, *, create: bool = False) -> int:
    # Reuse the owner's no-follow POSIX materialization boundary, never a private
    # ProjectClient or a fabricated principal/token.
    if os.name != "posix":
        raise PublicPresetError("local_files_require_posix")
    from .project_store import directory

    fd = directory(path, create=create)
    info = os.fstat(fd)
    if info.st_mode & 0o077 or info.st_uid != os.getuid():
        os.close(fd)
        raise PublicPresetError("cache_not_private")
    return fd


def _sources(directory: Path, record: dict[str, Any], *, generated: bool) -> dict[str, bytes]:
    fd = _directory(directory)
    try:
        expected = {item["name"] for item in record["files"]}
        if set(os.listdir(fd)) != expected | (set(GENERATED_FILES) if generated else set()):
            raise PublicPresetError("cache_corrupt")
        files = {}
        for name in expected | (set(GENERATED_FILES) if generated else set()):
            handle = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
            try:
                info = os.fstat(handle)
                if (not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077
                        or info.st_uid != os.getuid() or info.st_nlink != 1):
                    raise PublicPresetError("cache_not_private")
                with os.fdopen(handle, "rb", closefd=False) as stream:
                    files[name] = stream.read()
            finally:
                os.close(handle)
        for item in record["files"]:
            name = item["name"]
            raw = files[name]
            if len(raw) != item["size_bytes"] or digest(raw) != item["sha256"]:
                raise PublicPresetError("cache_corrupt")
        # Generated metadata is local owner output, never a public attachment.
        for name in GENERATED_FILES if generated else ():
            strict_json(files.pop(name))
        return files
    except (OSError, ValueError, TypeError, UnicodeError, RecursionError):
        raise PublicPresetError("cache_corrupt") from None
    finally:
        os.close(fd)


def _owner_pipeline(directory: Path, record: dict[str, Any], *, generated: bool) -> Pipeline:
    """Apply existing owner parsing, structure and curated security checks."""
    files = _sources(directory, record, generated=generated)
    try:
        descriptor: PipelineDescriptor = load_descriptor_bytes(files["descriptor.yaml"])
        projection = record["projection"]
        observed = {
            "id": descriptor.id, "name": descriptor.name, "version": descriptor.version,
            "license": descriptor.license, "framework": descriptor.framework.value,
            "recipe_format": descriptor.recipe.format.value,
        }
        if (any(projection[key] != value for key, value in observed.items())
                or len(descriptor.id) > 128 or not VERSION.fullmatch(descriptor.version)
                or descriptor.kind.value != "recipe" or descriptor.artifacts
                or descriptor.recipe.path != "pipeline.json"
                or descriptor.recipe.requirements_path not in {None, "requirements.json"}
                or (descriptor.recipe.requirements_path is not None) != ("requirements.json" in files)
                or descriptor.governance.trust.value != "experimental"
                or descriptor.governance.status.value != "draft"
                or descriptor.publication_blockers()
                or (descriptor.provenance is not None and descriptor.provenance.fingerprints)
                or (descriptor.evaluation is not None and (
                    descriptor.evaluation.status.value != "unvalidated" or descriptor.evaluation.validated_at is not None))):
            raise ValueError
        recipe = strict_json(files["pipeline.json"])
        validate_recipe_structure(recipe, descriptor.recipe.format)
        if "requirements.json" in files:
            strict_json(files["requirements.json"])
        # No environment override, strict framework imports, conversion or execution.
        if scan_pipeline_bundle(directory, descriptor, recipe, extra_allowlist=()).findings:
            raise ValueError
        pipeline = Pipeline(descriptor, directory)
        if generated:
            pipeline.verify()
        return pipeline
    except PublicPresetError:
        raise
    except Exception:
        raise PublicPresetError("public_recipe_refused") from None


@dataclass(frozen=True)
class PublicPreset:
    """Verified public bundle and exact public detail, without private identity.

    ``record['projection']`` retains the experimental owner claims unchanged.
    Acquisition and explicit :meth:`load` never execute the recipe.
    """

    directory: Path
    publication_id: str
    record: dict[str, Any]

    def load(self) -> Pipeline:
        """Return the existing owner Pipeline after rechecking the local bytes.

        Framework bridges and execution remain explicit caller actions. This
        local handle cannot establish whether a publication is still active;
        call ``get_public`` again to consult the server before cache reuse.
        """
        _detail(self.record, self.publication_id)
        return _owner_pipeline(self.directory, self.record, generated=True)


def get_public(publication_id: str, *, server_url: str, cache_dir: str | Path | None = None,
               timeout: float = 60.0, ca_bundle: str | Path | None = None) -> PublicPreset:
    """Acquire one explicit public publication through optional Server support.

    Current server detail is mandatory even for a cache hit. Withdrawal, remote
    failure and corrupt cached bytes refuse without a catalogue/private fallback.
    Materialization currently follows the owner's POSIX private-file profile.
    """
    if not isinstance(publication_id, str) or not _PUBLICATION_ID.fullmatch(publication_id):
        raise PublicPresetError("invalid_publication_id")
    try:
        from nirs4all_server.public_client import PublicClient, PublicClientError
    except ImportError:
        raise PublicPresetError("hosted_public_support_unavailable") from None

    try:
        with PublicClient(server_url, timeout=timeout, ca_bundle=ca_bundle) as client:
            record = _detail(client.get_publication(publication_id), publication_id)
            root = (Path(cache_dir) if cache_dir is not None else get_settings().cache_dir) / "hosted-public"
            root = root.absolute()
            namespace = hashlib.sha256(server_url.rstrip("/").encode("utf-8")).hexdigest()
            parent = root / namespace
            for path in (root, parent):
                fd = _directory(path, create=True)
                os.close(fd)
            target = parent / publication_id
            try:
                fd = _directory(target)
            except FileNotFoundError:
                pass
            else:
                os.close(fd)
                _owner_pipeline(target, record, generated=True)
                return PublicPreset(target, publication_id, record)

            stage = Path(tempfile.mkdtemp(prefix=".stage-", dir=parent))
            try:
                bundle = stage / "bundle"
                bundle.mkdir(mode=0o700)
                for item in record["files"]:
                    client.download_file(publication_id, item["name"], bundle / item["name"])
                pipeline = _owner_pipeline(bundle, record, generated=False)
                # Owner writers preserve existing modes; create their outputs
                # privately before writing, independently of the host umask.
                for name in GENERATED_FILES:
                    handle = os.open(bundle / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
                    os.close(handle)
                write_manifests(bundle, pipeline.descriptor)
                from .project_store import fsync_tree

                fsync_tree(bundle)
                _owner_pipeline(bundle, record, generated=True)
                # A publication removed/changed during transfer must not become
                # a newly returned cached success.
                if _detail(client.get_publication(publication_id), publication_id) != record:
                    raise PublicPresetError("publication_changed")
                try:
                    os.rename(bundle, target)
                except OSError as exc:
                    if exc.errno not in {errno.EEXIST, errno.ENOTEMPTY}:
                        raise
                    _owner_pipeline(target, record, generated=True)
                fd = _directory(parent)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
                return PublicPreset(target, publication_id, record)
            finally:
                shutil.rmtree(stage, ignore_errors=True)
    except PublicClientError as exc:
        raise PublicPresetError("public_request_failed", status=getattr(exc, "status", None)) from None
    except PublicPresetError:
        raise
    except (OSError, ValueError, TypeError):
        raise PublicPresetError("public_materialization_failed") from None


def fetch_public(publication_id: str, *, server_url: str, cache_dir: str | Path | None = None,
                 timeout: float = 60.0, ca_bundle: str | Path | None = None) -> PublicPreset:
    """Acquire the same verified public handle as :func:`get_public`."""
    return get_public(publication_id, server_url=server_url, cache_dir=cache_dir, timeout=timeout, ca_bundle=ca_bundle)
