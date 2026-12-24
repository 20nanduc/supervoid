"""Build a display-only catalog from explicitly supplied, pinned wheel sources.

The caller is responsible for separately authenticating pins and reviewing the
presentation bindings. This module does not discover plugins, run code, infer
applicability, or establish permission to create or run an assessment.
"""
from dataclasses import dataclass
from pathlib import Path

from .objective_catalog_candidate import ObjectiveCatalog
from .objective_wheel_reader_candidate import ReviewedPresentation, read_objective_card
from .projects import Invalid

MAX_SOURCES = 64


@dataclass(frozen=True, slots=True)
class WheelObjectiveSource:
    wheel_path: Path
    expected_wheel_sha256: str
    expected_name: str
    expected_version: str
    descriptor_path: str
    presentation: ReviewedPresentation


def load_catalog(sources):
    """Return a complete immutable-card snapshot, or fail without a catalog.

    Paths and pins must come from the trusted caller, never from an HTTP request.
    Each descriptor's format is constrained by the current metadata reader; this
    is not yet a general loader for future objective/technique schemas.
    """
    if type(sources) is not tuple or not 1 <= len(sources) <= MAX_SOURCES:
        raise Invalid("invalid catalog sources")
    if any(type(source) is not WheelObjectiveSource for source in sources):
        raise Invalid("invalid catalog sources")
    cards = []
    for source in sources:
        cards.append(read_objective_card(
            source.wheel_path,
            expected_wheel_sha256=source.expected_wheel_sha256,
            expected_name=source.expected_name,
            expected_version=source.expected_version,
            descriptor_path=source.descriptor_path,
            presentation=source.presentation,
        ))
    return ObjectiveCatalog(tuple(cards))
