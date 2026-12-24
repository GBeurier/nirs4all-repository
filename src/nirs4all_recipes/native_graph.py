# SPDX-License-Identifier: CeCILL-2.1 OR AGPL-3.0-or-later
"""Native GraphSpec admission through DAG's optional public validation API."""

from __future__ import annotations

import importlib
import json
from typing import Any

from .recipes import RecipeError


class NativeGraphRefusal(RecipeError):
    """A stable refusal for a native recipe that was not admitted by its owner."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def validate_graph_spec(recipe: Any) -> None:
    """Validate a GraphSpec with DAG, without compilation, execution or rewriting.

    Missing owner validation is a refusal for this format. Other Repository
    formats retain their existing dependency-light structural admission.
    """
    try:
        owner = importlib.import_module("dag_ml")
    except ImportError:
        raise NativeGraphRefusal("dagml_graph_validator_unavailable") from None
    validate = getattr(owner, "validate_graph_json", None)
    error = getattr(owner, "DagMlError", None)
    if not callable(validate) or not isinstance(error, type) or not issubclass(error, Exception):
        raise NativeGraphRefusal("dagml_graph_validator_unsupported")
    try:
        validate(json.dumps(recipe, allow_nan=False))
    except error:
        raise NativeGraphRefusal("dagml_graph_invalid") from None
