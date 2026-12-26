"""Load reviewed, display-only objective metadata from the local runtime.

The enclosing runtime bundle must be independently authenticated by its owner.
This manifest and its wheel hashes alone do not establish source authenticity.
The loader never imports objective code and grants no execution authority.
"""
import json
from pathlib import Path
import re

from supervoid_engine_backend.objective_catalog_candidate import Maturity, Property
from supervoid_engine_backend.objective_catalog_loader_candidate import WheelObjectiveSource, load_catalog
from supervoid_engine_backend.objective_wheel_reader_candidate import ReviewedPresentation

MAX_MANIFEST = 65536
MAX_SOURCES = 64
_SOURCE_KEYS = frozenset({"wheel", "wheel_sha256", "distribution", "distribution_version",
    "descriptor_path", "objective_id", "objective_digest", "revision", "property",
    "question", "scope", "prerequisites", "maturity"})


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate field")
        result[key] = value
    return result


def _constant(_):
    raise ValueError("invalid number")


def _linked(path):
    return any(p.is_symlink() or getattr(p, "is_junction", lambda: False)()
               for p in (path, *path.parents))


def load_runtime_catalog(manifest_path, wheelhouse):
    """Build a catalog from bounded local inputs inside an approved context."""
    try:
        manifest_path, wheelhouse = Path(manifest_path), Path(wheelhouse)
        if _linked(manifest_path) or not manifest_path.is_file() or _linked(wheelhouse) or not wheelhouse.is_dir():
            raise ValueError("invalid inputs")
        with manifest_path.open("rb") as handle:
            raw = handle.read(MAX_MANIFEST + 1)
        if len(raw) > MAX_MANIFEST:
            raise ValueError("oversized manifest")
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs, parse_constant=_constant)
        if (type(data) is not dict or set(data) != {"schema_version", "sources"}
            or type(data["schema_version"]) is not int or data["schema_version"] != 1
            or type(data["sources"]) is not list or not 1 <= len(data["sources"]) <= MAX_SOURCES):
            raise ValueError("invalid manifest")
        sources = []
        for row in data["sources"]:
            if type(row) is not dict or set(row) != _SOURCE_KEYS:
                raise ValueError("invalid source")
            name = row["wheel"]
            if (type(name) is not str or len(name) > 180 or
                re.fullmatch(r"[A-Za-z0-9_.+-]+\.whl", name) is None):
                raise ValueError("invalid wheel name")
            wheel = wheelhouse / name
            if _linked(wheel) or not wheel.is_file():
                raise ValueError("invalid wheel")
            prereqs = row["prerequisites"]
            if type(prereqs) is not list:
                raise ValueError("invalid prerequisites")
            presentation = ReviewedPresentation(row["objective_id"], row["objective_digest"],
                row["revision"], Property(row["property"]), row["question"], row["scope"],
                tuple(prereqs), Maturity(row["maturity"]))
            sources.append(WheelObjectiveSource(wheel, row["wheel_sha256"], row["distribution"],
                row["distribution_version"], row["descriptor_path"], presentation))
        return load_catalog(tuple(sources))
    except (OSError, UnicodeError, ValueError, TypeError, KeyError, RecursionError):
        raise ValueError("objective catalog manifest refused") from None
