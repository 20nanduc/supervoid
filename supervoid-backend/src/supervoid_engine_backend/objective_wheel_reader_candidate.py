"""Unwired display metadata reader. Never imports or executes wheel code.

The caller must independently authenticate expected_wheel_sha256 and review
the presentation and source mapping. Hash matching alone does not prove origin.
"""
from dataclasses import dataclass
from email.parser import BytesParser
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
import re
from zipfile import BadZipFile, ZipFile
from .assessments import label
from .objective_catalog_candidate import ObjectiveCard, TechniqueReference, Property, Maturity, version_label
from .projects import Invalid

MAX_WHEEL = 16 * 1024 * 1024
MAX_DESCRIPTOR = 64 * 1024
MAX_METADATA = 64 * 1024
MAX_MEMBERS = 1024


def _digest(value):
    return type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate key")
        out[key] = value
    return out


def _bad_constant(_):
    raise ValueError("invalid constant")


@dataclass(frozen=True, slots=True)
class ReviewedPresentation:
    """Caller-supplied editorial binding; not proof of review or authority."""
    objective_id: str
    objective_digest: str
    revision: str
    property: Property
    question: str
    scope: str
    prerequisites: tuple[str, ...]
    maturity: Maturity

    def __post_init__(self):
        label(self.objective_id)
        label(self.revision)
        if not _digest(self.objective_digest):
            raise Invalid("invalid objective digest")
        if type(self.property) is not Property or type(self.maturity) is not Maturity:
            raise Invalid("invalid presentation classification")


def read_objective_card(wheel_path, *, expected_wheel_sha256, expected_name,
                        expected_version, descriptor_path, presentation):
    """Read one bounded objective descriptor from exact, caller-pinned bytes."""
    if not _digest(expected_wheel_sha256) or type(presentation) is not ReviewedPresentation:
        raise Invalid("explicit wheel pin and presentation required")
    label(expected_name)
    version_label(expected_version)
    if type(descriptor_path) is not str or len(descriptor_path) > 256 or "\\" in descriptor_path:
        raise Invalid("invalid descriptor path")
    parts = descriptor_path.split("/")
    if (not parts or any(p in ("", ".", "..") for p in parts)
        or not all(re.fullmatch(r"[A-Za-z0-9_.-]+", p) for p in parts)
        or PurePosixPath(descriptor_path).is_absolute()):
        raise Invalid("invalid descriptor path")
    try:
        with Path(wheel_path).open("rb") as handle:
            raw = handle.read(MAX_WHEEL + 1)
        if len(raw) > MAX_WHEEL or sha256(raw).hexdigest() != expected_wheel_sha256:
            raise ValueError("wheel integrity")
        with ZipFile(BytesIO(raw)) as archive:
            entries = archive.infolist()
            if not 1 <= len(entries) <= MAX_MEMBERS:
                raise ValueError("invalid archive")
            names = [entry.filename for entry in entries]
            if len({name.casefold() for name in names}) != len(names):
                raise ValueError("duplicate archive names")
            metadata_names = [name for name in names if name.endswith(".dist-info/METADATA")]
            if len(metadata_names) != 1 or names.count(descriptor_path) != 1:
                raise ValueError("missing descriptor or metadata")
            descriptor_info = archive.getinfo(descriptor_path)
            metadata_info = archive.getinfo(metadata_names[0])
            if (descriptor_info.is_dir() or metadata_info.is_dir()
                or descriptor_info.file_size > MAX_DESCRIPTOR or metadata_info.file_size > MAX_METADATA):
                raise ValueError("oversized metadata")
            with archive.open(descriptor_info) as handle:
                descriptor_bytes = handle.read(MAX_DESCRIPTOR + 1)
            with archive.open(metadata_info) as handle:
                metadata_bytes = handle.read(MAX_METADATA + 1)
            if len(descriptor_bytes) > MAX_DESCRIPTOR or len(metadata_bytes) > MAX_METADATA:
                raise ValueError("oversized metadata")
        metadata = BytesParser().parsebytes(metadata_bytes, headersonly=True)
        if metadata.get_all("Name") != [expected_name] or metadata.get_all("Version") != [expected_version]:
            raise ValueError("distribution mismatch")
        descriptor = json.loads(descriptor_bytes.decode("utf-8"), object_pairs_hook=_unique,
                                parse_constant=_bad_constant)
        if type(descriptor) is not dict or set(descriptor) != {"objective","objective_digest","knowledge_digest"}:
            raise ValueError("invalid descriptor")
        objective = descriptor["objective"]
        if type(objective) is not dict or not _digest(descriptor["knowledge_digest"]):
            raise ValueError("invalid objective")
        canonical = json.dumps(objective,sort_keys=True,ensure_ascii=True,
                               separators=(",",":"),allow_nan=False).encode("ascii")
        objective_digest = sha256(canonical).hexdigest()
        if (objective_digest != descriptor["objective_digest"]
            or objective_digest != presentation.objective_digest
            or objective.get("id") != presentation.objective_id):
            raise ValueError("objective binding mismatch")
        technique = TechniqueReference(label(objective.get("technique")),
            version_label(objective.get("source_version")),
            "Source association only; technique-wide support not established.")
        return ObjectiveCard(presentation.objective_id,presentation.revision,
            presentation.property,presentation.question,presentation.scope,
            presentation.prerequisites,(technique,),objective_digest,presentation.maturity)
    except (OSError, ValueError, TypeError, KeyError, RecursionError, BadZipFile,
            RuntimeError, NotImplementedError, OverflowError, EOFError):
        raise Invalid("objective metadata refused") from None
