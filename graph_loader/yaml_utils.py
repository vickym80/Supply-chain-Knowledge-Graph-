"""Shared YAML loading helpers with clear, actionable error messages.

Used by the loader, the Cypher generator, and the validators so malformed
or missing ontology files fail with one consistent, readable error instead
of an obscure ``AttributeError``/``TypeError`` deep inside calling code.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


class OntologyYamlError(ValueError):
    """Raised when an ontology YAML file is missing, empty, or malformed."""


def load_yaml_list(path: Path, *, required: bool = True) -> list[dict[str, Any]]:
    """Load a YAML file expected to contain a top-level list of mappings.

    Returns an empty list for an optional, missing, or empty file. Raises
    `OntologyYamlError` for a required-but-missing file, a YAML parse
    error, or a file whose top-level structure isn't a list of mappings.
    """
    if not path.exists():
        if required:
            raise OntologyYamlError(f"Required ontology file not found: {path}")
        return []

    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise OntologyYamlError(f"Malformed YAML in {path}: {exc}") from exc

    if data is None:
        return []
    if not isinstance(data, list):
        raise OntologyYamlError(
            f"Expected a YAML list of entries in {path}, got {type(data).__name__}"
        )
    for i, entry in enumerate(data):
        if not isinstance(entry, dict):
            raise OntologyYamlError(f"Entry #{i} in {path} is not a mapping: {entry!r}")
    return data
