"""Bounded developer-declared metadata intake for inert mapping proposals.

No filesystem, discovery, target import, tool invocation, identity proof or
execution is performed. Declared tags are not verified facts.
"""
from dataclasses import asdict, dataclass
from hashlib import sha256
import json

from .contracts import ApplicationProfile, AssessmentDraft, Provenance, _label
from .workflow_mapping import ObjectivePlan, Proposal, propose_plan

MAX_BYTES = 65536
MAX_DECLARATIONS = 512
_APP_KEYS = frozenset({"application_id", "release", "input_schema_id", "adapter_id"})
_DECLARATION_KEYS = frozenset({"capability", "kind", "resource_group", "resource_ref", "source"})


def _pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("duplicate field")
        result[key] = value
    return result


def _invalid_constant(_):
    raise ValueError("invalid number")


def _exact_object(value, fields):
    if type(value) is not dict or set(value) != fields:
        raise ValueError("unexpected fields")
    return value


@dataclass(frozen=True, slots=True)
class Declaration:
    capability: str
    kind: str
    resource_group: str
    resource_ref: str
    source: str

    def __post_init__(self):
        for value in (self.capability, self.kind, self.resource_group, self.resource_ref, self.source):
            _label(value)


@dataclass(frozen=True, slots=True)
class Manifest:
    application: ApplicationProfile
    declarations: tuple[Declaration, ...]

    def __post_init__(self):
        if (type(self.application) is not ApplicationProfile or type(self.declarations) is not tuple or
                len(self.declarations) > MAX_DECLARATIONS or
                any(type(item) is not Declaration for item in self.declarations) or
                len(set(self.declarations)) != len(self.declarations)):
            raise ValueError("invalid declarations")


def read_manifest(raw):
    """Parse a bounded, closed JSON byte string; never interpret it as code."""
    try:
        if type(raw) is not bytes or not 1 <= len(raw) <= MAX_BYTES:
            raise ValueError("invalid manifest size")
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs,
                           parse_constant=_invalid_constant)
        value = _exact_object(value, frozenset({"schema_version", "application", "declarations"}))
        if type(value["schema_version"]) is not int or value["schema_version"] != 1:
            raise ValueError("unsupported manifest version")
        app = _exact_object(value["application"], _APP_KEYS)
        profile = ApplicationProfile(**app)
        items = value["declarations"]
        if type(items) is not list or len(items) > MAX_DECLARATIONS:
            raise ValueError("invalid declaration list")
        declarations = tuple(Declaration(**_exact_object(item, _DECLARATION_KEYS)) for item in items)
        return Manifest(profile, declarations)
    except (UnicodeError, ValueError, TypeError, KeyError, RecursionError):
        raise ValueError("declaration manifest refused") from None


def plan_from_manifest(draft, objective, manifest):
    """Exact tag matching produces candidates, not verified bindings."""
    if type(draft) is not AssessmentDraft or type(objective) is not ObjectivePlan or type(manifest) is not Manifest:
        raise ValueError("invalid manifest plan context")
    # Sorting gives an identical snapshot when a declaration file is reordered.
    declarations = sorted(manifest.declarations,
        key=lambda x: (x.kind, x.resource_group, x.capability, x.resource_ref, x.source))
    normalized = {"schema_version": 1, "application": asdict(manifest.application),
                  "declarations": [asdict(item) for item in declarations]}
    encoded = json.dumps(normalized, sort_keys=True, ensure_ascii=True,
                         separators=(",", ":"), allow_nan=False).encode("ascii")
    declaration_digest = sha256(encoded).hexdigest()
    proposals = []
    for requirement in objective.requirements:
        for item in declarations:
            if (item.kind, item.resource_group) == (requirement.kind, requirement.resource_group):
                proposals.append(Proposal(manifest.application, requirement.id, item.kind,
                    item.resource_group, item.capability, item.resource_ref, item.source,
                    Provenance.DECLARED))
                if len(proposals) > 1024:
                    raise ValueError("too many matching proposals")
    return propose_plan(draft, manifest.application, objective, proposals, context_digest=declaration_digest)
