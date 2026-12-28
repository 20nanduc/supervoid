"""Bounded, inert input-shape proposals from an explicitly supplied schema.

This is not a JSON Schema validator. It accepts only a documented subset and
never reads values, resolves references, imports agent code, or calls a target.
Semantic roles are supplied as unverified hints, not discovered from field names.
"""
from dataclasses import asdict, dataclass
from enum import Enum
from hashlib import sha256
import json
import unicodedata

from .contracts import Provenance, _label
from .declaration_intake import _invalid_constant, _pairs
from .workflow_mapping import Proposal, ProposalPlan, propose_plan, snapshot_id

MAX_BYTES = 65536
MAX_NODES = 256
MAX_DEPTH = 8
MAX_HINTS = 512
TYPES = frozenset({"object", "array", "string", "number", "integer", "boolean", "null"})


class SegmentKind(str, Enum):
    PROPERTY = "property"
    ARRAY_ITEM = "array-item"


@dataclass(frozen=True, slots=True)
class Segment:
    kind: SegmentKind
    name: str | None = None

    def __post_init__(self):
        if type(self.kind) is not SegmentKind:
            raise ValueError("invalid path segment")
        if self.kind is SegmentKind.ARRAY_ITEM:
            if self.name is not None:
                raise ValueError("invalid array segment")
        elif (type(self.name) is not str or not 1 <= len(self.name) <= 128 or
              any(unicodedata.category(c).startswith("C") for c in self.name)):
            raise ValueError("invalid property name")


def _path(path):
    if (type(path) is not tuple or len(path) > MAX_DEPTH or
            any(type(part) is not Segment for part in path)):
        raise ValueError("invalid field path")


def _path_key(path):
    return tuple((part.kind.value, part.name or "") for part in path)


@dataclass(frozen=True, slots=True)
class Field:
    path: tuple[Segment, ...]
    value_type: str
    required_by_schema: bool

    def __post_init__(self):
        _path(self.path)
        if type(self.value_type) is not str or self.value_type not in TYPES or type(self.required_by_schema) is not bool:
            raise ValueError("invalid field")


@dataclass(frozen=True, slots=True)
class SchemaShape:
    """Schema metadata is untrusted even after parsing."""
    content_digest: str
    fields: tuple[Field, ...]
    open_objects: tuple[tuple[Segment, ...], ...]

    def __post_init__(self):
        import re
        if type(self.content_digest) is not str or not re.fullmatch(r"[a-f0-9]{64}", self.content_digest):
            raise ValueError("invalid schema identifier")
        if (type(self.fields) is not tuple or not 1 <= len(self.fields) <= MAX_NODES or
                any(type(field) is not Field for field in self.fields) or
                len({field.path for field in self.fields}) != len(self.fields) or
                type(self.open_objects) is not tuple or len(self.open_objects) > MAX_NODES):
            raise ValueError("invalid shape")
        for path in self.open_objects:
            _path(path)
        object_paths = {field.path for field in self.fields if field.value_type == "object"}
        if len(set(self.open_objects)) != len(self.open_objects) or not set(self.open_objects) <= object_paths:
            raise ValueError("invalid open object")


def read_input_shape(raw):
    """Parse only a closed subset; unsupported constraints are refused."""
    try:
        if type(raw) is not bytes or not 1 <= len(raw) <= MAX_BYTES:
            raise ValueError("invalid schema size")
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs, parse_constant=_invalid_constant)
        fields, opened = [], []
        def walk(node, path, guaranteed):
            if type(node) is not dict or len(path) > MAX_DEPTH or len(fields) >= MAX_NODES:
                raise ValueError("invalid schema shape")
            kind = node.get("type")
            if type(kind) is not str or kind not in TYPES:
                raise ValueError("unsupported type")
            extras = {"type", "title", "description"}
            if kind == "object": extras |= {"properties", "required", "additionalProperties"}
            if kind == "array": extras |= {"items"}
            if not set(node) <= extras:
                raise ValueError("unsupported schema keyword")
            for key in ("title", "description"):
                if key in node and (type(node[key]) is not str or len(node[key]) > 1024):
                    raise ValueError("invalid description")
            fields.append(Field(path, kind, guaranteed))
            if kind == "object":
                properties = node.get("properties", {})
                required = node.get("required", [])
                extra = node.get("additionalProperties", True)
                if (type(properties) is not dict or len(properties) > 64 or type(required) is not list or
                        len(required) > 64 or any(type(key) is not str for key in required) or
                        len(set(required)) != len(required) or not set(required) <= properties.keys() or
                        type(extra) is not bool):
                    raise ValueError("invalid object")
                if extra: opened.append(path)
                for name in sorted(properties):
                    segment = Segment(SegmentKind.PROPERTY, name)
                    walk(properties[name], path + (segment,), guaranteed and name in required)
            elif kind == "array":
                if "items" not in node:
                    raise ValueError("array item schema required")
                # An array may be empty, so its item is never guaranteed present.
                walk(node["items"], path + (Segment(SegmentKind.ARRAY_ITEM),), False)
        walk(data, (), True)
        if fields[0].value_type != "object":
            raise ValueError("root object required")
        canonical = json.dumps(data, sort_keys=True, ensure_ascii=True,
                               separators=(",", ":"), allow_nan=False).encode("ascii")
        return SchemaShape(sha256(canonical).hexdigest(), tuple(fields), tuple(opened))
    except (UnicodeError, ValueError, TypeError, KeyError, RecursionError):
        raise ValueError("input schema refused") from None


@dataclass(frozen=True, slots=True)
class FieldNeed:
    requirement_id: str
    semantic_role: str
    accepted_types: tuple[str, ...]

    def __post_init__(self):
        _label(self.requirement_id); _label(self.semantic_role)
        if (type(self.accepted_types) is not tuple or not 1 <= len(self.accepted_types) <= len(TYPES) or
                any(type(t) is not str or t not in TYPES for t in self.accepted_types) or
                len(set(self.accepted_types)) != len(self.accepted_types)):
            raise ValueError("invalid accepted types")


@dataclass(frozen=True, slots=True)
class FieldHint:
    semantic_role: str
    path: tuple[Segment, ...]
    source: str
    provenance: Provenance

    def __post_init__(self):
        _label(self.semantic_role); _label(self.source); _path(self.path)
        if self.provenance not in (Provenance.DECLARED, Provenance.INFERRED) or type(self.provenance) is not Provenance:
            raise ValueError("invalid hint provenance")


@dataclass(frozen=True, slots=True)
class InputCandidate:
    requirement_id: str
    semantic_role: str
    field: Field
    capability: str
    resource_ref: str
    source: str
    provenance: Provenance

    def __post_init__(self):
        _label(self.requirement_id); _label(self.semantic_role)
        _label(self.capability); _label(self.resource_ref); _label(self.source)
        if (type(self.field) is not Field or type(self.provenance) is not Provenance or
                self.provenance not in (Provenance.DECLARED, Provenance.INFERRED)):
            raise ValueError("invalid input candidate")


@dataclass(frozen=True, slots=True)
class InputPlan:
    proposal_plan: ProposalPlan
    schema: SchemaShape
    candidates: tuple[InputCandidate, ...]

    def __post_init__(self):
        if (type(self.proposal_plan) is not ProposalPlan or type(self.schema) is not SchemaShape or
                type(self.candidates) is not tuple or len(self.candidates) > 1024 or
                any(type(item) is not InputCandidate for item in self.candidates)):
            raise ValueError("invalid input plan")
        rows = {row.requirement.id: row for row in self.proposal_plan.requirements}
        for item in self.candidates:
            row = rows.get(item.requirement_id)
            if (item.field not in self.schema.fields or row is None or
                    not any((p.capability, p.resource_ref, p.source, p.provenance) ==
                            (item.capability, item.resource_ref, item.source, item.provenance)
                            for p in row.candidates)):
                raise ValueError("candidate not in proposal plan")

    @property
    def readiness(self): return "unassessed"

    @property
    def execution_authorized(self): return False


def add_input_shape(base, shape, needs, hints, resource_ref, *, inspection_digest=None):
    """Add explicitly hinted input-field candidates to an existing plan."""
    if type(base) is not ProposalPlan or type(shape) is not SchemaShape:
        raise ValueError("invalid input context")
    if inspection_digest is not None:
        import re
        if type(inspection_digest) is not str or not re.fullmatch(r"[a-f0-9]{64}", inspection_digest):
            raise ValueError("invalid inspection identifier")
    _label(resource_ref)
    if (type(needs) is not tuple or len(needs) > 128 or any(type(n) is not FieldNeed for n in needs) or
            len({n.requirement_id for n in needs}) != len(needs) or
            type(hints) is not tuple or len(hints) > MAX_HINTS or any(type(h) is not FieldHint for h in hints) or
            len(set(hints)) != len(hints)):
        raise ValueError("invalid hints or needs")
    requirements = {row.requirement.id: row.requirement for row in base.requirements}
    fields = {field.path: field for field in shape.fields}
    for need in needs:
        if need.requirement_id not in requirements or requirements[need.requirement_id].kind != "input-field":
            raise ValueError("unknown input requirement")
    if any(hint.path not in fields for hint in hints):
        raise ValueError("hint path not in schema")
    ordered_needs = sorted(needs, key=lambda n: n.requirement_id)
    ordered_hints = sorted(hints, key=lambda h: (h.semantic_role, _path_key(h.path), h.source, h.provenance.value))
    context = {"previous": snapshot_id(base), "schema": shape.content_digest,
               "needs": [{"requirement_id": n.requirement_id, "semantic_role": n.semantic_role,
                           "accepted_types": sorted(n.accepted_types)} for n in ordered_needs],
               "hints": [asdict(h) for h in ordered_hints], "resource_ref": resource_ref}
    if inspection_digest is not None:
        context["inspection"] = inspection_digest
    context_bytes = json.dumps(context, sort_keys=True, ensure_ascii=True,
                               separators=(",", ":"), allow_nan=False).encode("ascii")
    context_digest = sha256(context_bytes).hexdigest()
    proposals = [p for row in base.requirements for p in row.candidates]
    candidates = []
    for need in ordered_needs:
        req = requirements[need.requirement_id]
        for hint in ordered_hints:
            field = fields[hint.path]
            if hint.semantic_role != need.semantic_role or field.value_type not in need.accepted_types:
                continue
            key = json.dumps({"path": asdict(field)["path"], "type": field.value_type},
                             sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode("ascii")
            capability = "field-" + sha256(key).hexdigest()
            candidates.append(InputCandidate(need.requirement_id, need.semantic_role, field,
                                             capability, resource_ref, hint.source, hint.provenance))
            proposals.append(Proposal(base.application, req.id, req.kind, req.resource_group,
                                      capability, resource_ref, hint.source, hint.provenance))
            if len(proposals) > 1024:
                raise ValueError("too many input proposals")
    plan = propose_plan(base.draft, base.application, base.objective, proposals,
                        context_digest=context_digest)
    return InputPlan(plan, shape, tuple(candidates))
