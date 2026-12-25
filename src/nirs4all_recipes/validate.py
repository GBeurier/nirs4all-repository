# SPDX-License-Identifier: CeCILL-2.1 OR AGPL-3.0-or-later
"""Static (hermetic) validation of catalogue pipelines.

This is the CI gate: no network, no heavy framework imports. It checks descriptor
schema validity, recipe structure, bundle checksums, and the security scan, and reports
publication readiness. Strict framework-level recipe validation is opt-in and imported
lazily.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from importlib import import_module
from pathlib import Path

from .manifest import verify_bundle
from .recipes import RecipeError, is_n4m_class, load_recipe_file, recipe_class_refs, validate_recipe_structure
from .schema import PipelineDescriptor, RecipeFormat
from .security import scan_pipeline_bundle
from .store import (
    DESCRIPTOR_FILENAME,
    list_pipeline_ids,
    load_descriptor_file,
    pipeline_dir,
)


@dataclass
class ValidationReport:
    """The outcome of validating a single pipeline."""

    pipeline_id: str
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    security_findings: list[str] = field(default_factory=list)
    publication_blockers: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        """``True`` when there are no errors or security findings."""
        return not self.errors and not self.security_findings


def validate_pipeline(
    root: Path,
    pipeline_id: str,
    *,
    strict: bool = False,
    extra_allowlist: tuple[str, ...] = (),
) -> ValidationReport:
    """Statically validate one pipeline bundle and return a :class:`ValidationReport`."""
    report = ValidationReport(pipeline_id=pipeline_id)
    path = pipeline_dir(root, pipeline_id)
    descriptor_path = path / DESCRIPTOR_FILENAME

    if not descriptor_path.is_file():
        report.errors.append(f"missing {DESCRIPTOR_FILENAME}")
        return report

    try:
        descriptor: PipelineDescriptor = load_descriptor_file(descriptor_path)
    except Exception as exc:
        report.errors.append(f"descriptor invalid: {exc}")
        return report

    if descriptor.id != pipeline_id:
        report.errors.append(f"descriptor id {descriptor.id!r} != directory name {pipeline_id!r}")

    recipe_path = path / descriptor.recipe.path
    if not recipe_path.is_file():
        report.errors.append(f"recipe file missing: {descriptor.recipe.path}")
        return report

    try:
        recipe = load_recipe_file(recipe_path)
    except Exception as exc:
        report.errors.append(f"recipe could not be parsed: {exc}")
        return report

    try:
        validate_recipe_structure(recipe, descriptor.recipe.format)
    except RecipeError as exc:
        report.errors.append(f"recipe structure invalid: {exc}")

    scan = scan_pipeline_bundle(path, descriptor, recipe, extra_allowlist=extra_allowlist)
    report.security_findings.extend(scan.findings)

    if descriptor.recipe.requirements_path is not None:
        try:
            load_recipe_file(path / descriptor.recipe.requirements_path)
        except (OSError, ValueError, UnicodeError):
            report.errors.append("native requirements are missing or not strict JSON")
            return report

    report.errors.extend(verify_bundle(path, descriptor))

    if report.ok and descriptor.recipe.format is RecipeFormat.dagml_graph_spec:
        from .native_graph import NativeGraphRefusal, validate_graph_spec

        try:
            validate_graph_spec(recipe)
        except NativeGraphRefusal as error:
            report.errors.append(error.code)

    if strict and report.ok:
        _check_n4m_classes(recipe, descriptor, report)
        report.warnings.extend(_strict_check(recipe, descriptor))

    report.publication_blockers = descriptor.publication_blockers()
    return report


def _check_n4m_classes(recipe: object, descriptor: PipelineDescriptor, report: ValidationReport) -> None:
    """Look up the classes of n4m that the recipe names. The static scan reads only the form of their path."""
    names = sorted({name for name in recipe_class_refs(recipe, descriptor.recipe.format) if is_n4m_class(name)})
    try:
        missing = [name for name in names if not hasattr(import_module(name.rpartition(".")[0]), name.rpartition(".")[2])]
    except Exception as exc:
        report.warnings.append(f"the classes of n4m were not checked, because n4m cannot be imported: {exc}")
        return
    for name in missing:
        report.errors.append(f"{name} does not exist in the installed nirs4all-methods {import_module('n4m').__version__}")


def _strict_check(recipe: object, descriptor: PipelineDescriptor) -> list[str]:
    """Opt-in framework-level recipe validation; returns warnings (never hard errors)."""
    from .schema import Framework

    warnings: list[str] = []
    if descriptor.framework is Framework.nirs4all:
        try:
            # PipelineConfigs is part of the public nirs4all surface. Do not couple
            # Recipes to its module layout.
            from nirs4all import PipelineConfigs
        except Exception:
            warnings.append("strict nirs4all check skipped: nirs4all not installed")
            return warnings
        try:
            PipelineConfigs(recipe)
        except Exception as exc:  # pragma: no cover - depends on optional dep
            warnings.append(f"nirs4all rejected the recipe: {exc}")
    return warnings


def validate_all(root: Path, *, strict: bool = False, extra_allowlist: tuple[str, ...] = ()) -> list[ValidationReport]:
    """Validate every pipeline in the catalogue at *root*."""
    return [validate_pipeline(root, pid, strict=strict, extra_allowlist=extra_allowlist) for pid in list_pipeline_ids(root)]
