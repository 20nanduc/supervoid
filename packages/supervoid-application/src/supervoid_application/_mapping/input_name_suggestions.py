"""Unverified, objective-supplied field-name suggestions; no agent execution.

Names may be misleading. The caller supplies role vocabulary; the engine does
not define a particular agent's field names or determine semantic correctness.
"""
from dataclasses import dataclass
from hashlib import sha256
import json
import re

from .contracts import Provenance, _label
from .declaration_intake import _invalid_constant, _pairs
from .input_schema_mapping import FieldHint, FieldNeed, InputPlan, SchemaShape, SegmentKind, add_input_shape, read_input_shape
from .python_static_intake import Inspection, inspect_callable
from .workflow_mapping import ProposalPlan

MAX_RULES = 128
MAX_ALIASES = 32
MAX_RULE_BYTES = 65536


def _normalize(value):
    """ASCII token comparison only; no substring or external model matching."""
    if type(value) is not str or not 1 <= len(value) <= 128 or not value.isascii():
        return None
    if re.fullmatch(r"[A-Za-z0-9_.:-]+", value) is None:
        return None
    text = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", value)
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", text)
    parts = re.findall(r"[a-z0-9]+", text.lower())
    return " ".join(parts) if parts else None


@dataclass(frozen=True, slots=True)
class NameRule:
    semantic_role: str
    aliases: tuple[str, ...]

    def __post_init__(self):
        _label(self.semantic_role)
        if type(self.aliases) is not tuple or not 1 <= len(self.aliases) <= MAX_ALIASES:
            raise ValueError("invalid aliases")
        normalized = [_normalize(value) for value in self.aliases]
        if any(value is None for value in normalized) or len(set(normalized)) != len(normalized):
            raise ValueError("invalid aliases")


@dataclass(frozen=True, slots=True)
class RuleSet:
    version: str
    source: str
    rules: tuple[NameRule, ...]

    def __post_init__(self):
        _label(self.version); _label(self.source)
        if (type(self.rules) is not tuple or not 1 <= len(self.rules) <= MAX_RULES or
                any(type(rule) is not NameRule for rule in self.rules) or
                len({rule.semantic_role for rule in self.rules}) != len(self.rules)):
            raise ValueError("invalid rule set")


@dataclass(frozen=True, slots=True)
class RuleSpec:
    needs: tuple[FieldNeed, ...]
    rules: RuleSet

    def __post_init__(self):
        if (type(self.needs) is not tuple or not 1 <= len(self.needs) <= MAX_RULES or
                any(type(need) is not FieldNeed for need in self.needs) or
                len({need.requirement_id for need in self.needs}) != len(self.needs) or
                type(self.rules) is not RuleSet or
                not {rule.semantic_role for rule in self.rules.rules} <= {need.semantic_role for need in self.needs}):
            raise ValueError("invalid rule specification")


def read_rule_spec(raw):
    """Parse untrusted local suggestion vocabulary; no authority is implied."""
    try:
        if type(raw) is not bytes or not 1 <= len(raw) <= MAX_RULE_BYTES:
            raise ValueError("invalid rules size")
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs, parse_constant=_invalid_constant)
        if (type(data) is not dict or set(data) != {"schema_version", "version", "source", "needs", "rules"} or
                type(data["schema_version"]) is not int or data["schema_version"] != 1 or
                type(data["needs"]) is not list or not 1 <= len(data["needs"]) <= MAX_RULES or
                type(data["rules"]) is not list or not 1 <= len(data["rules"]) <= MAX_RULES):
            raise ValueError("invalid rules format")
        needs = []
        for row in data["needs"]:
            if (type(row) is not dict or set(row) != {"requirement_id", "semantic_role", "accepted_types"} or
                    type(row["accepted_types"]) is not list):
                raise ValueError("invalid need")
            needs.append(FieldNeed(row["requirement_id"],row["semantic_role"],tuple(row["accepted_types"])))
        rules = []
        for row in data["rules"]:
            if (type(row) is not dict or set(row) != {"semantic_role", "aliases"} or
                    type(row["aliases"]) is not list):
                raise ValueError("invalid rule")
            rules.append(NameRule(row["semantic_role"],tuple(row["aliases"])))
        return RuleSpec(tuple(needs), RuleSet(data["version"],data["source"],tuple(rules)))
    except (UnicodeError, ValueError, TypeError, KeyError, RecursionError):
        raise ValueError("suggestion rules refused") from None


@dataclass(frozen=True, slots=True)
class AmbiguousField:
    path: tuple
    semantic_roles: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Suggestions:
    hints: tuple[FieldHint, ...]
    ambiguous: tuple[AmbiguousField, ...]
    rules_digest: str

    @property
    def verified(self): return False

    @property
    def execution_authorized(self): return False


def _rules_digest(rules):
    normalized = {"version":rules.version, "source":rules.source,
                  "rules":[{"semantic_role":r.semantic_role,
                            "aliases":sorted(_normalize(a) for a in r.aliases)}
                           for r in sorted(rules.rules,key=lambda r:r.semantic_role)]}
    return sha256(json.dumps(normalized,sort_keys=True,separators=(",",":"),
                             ensure_ascii=True).encode("ascii")).hexdigest()


def suggest_name_hints(shape, needs, rules):
    """Suggest exact normalized-name matches, withholding cross-role collisions."""
    if (type(shape) is not SchemaShape or type(needs) is not tuple or len(needs) > MAX_RULES or
            any(type(need) is not FieldNeed for need in needs) or
            len({need.requirement_id for need in needs}) != len(needs) or type(rules) is not RuleSet):
        raise ValueError("invalid suggestion context")
    roles = {need.semantic_role for need in needs}
    if any(rule.semantic_role not in roles for rule in rules.rules):
        raise ValueError("unrequested semantic role")
    eligible = {role:set() for role in roles}
    for need in needs:
        eligible[need.semantic_role].update(need.accepted_types)
    vocabulary = {rule.semantic_role:{_normalize(alias) for alias in rule.aliases} for rule in rules.rules}
    hints, ambiguous = [], []
    for field in shape.fields:
        if not field.path or field.path[-1].kind is not SegmentKind.PROPERTY:
            continue
        name = _normalize(field.path[-1].name)
        if name is None:
            continue
        matches = tuple(sorted(role for role,terms in vocabulary.items()
                               if field.value_type in eligible[role] and name in terms))
        if len(matches) > 1:
            ambiguous.append(AmbiguousField(field.path,matches))
        elif len(matches) == 1:
            hints.append(FieldHint(matches[0],field.path,rules.source,Provenance.INFERRED))
    if len(hints) > 512:
        raise ValueError("too many suggestions")
    return Suggestions(tuple(hints),tuple(ambiguous),_rules_digest(rules))


@dataclass(frozen=True, slots=True)
class CallableSuggestions:
    inspection: Inspection
    suggestions: Suggestions
    input_plan: InputPlan

    @property
    def execution_authorized(self): return False


def suggest_callable_input(base, source, symbol, needs, rules, resource_ref):
    """Combine passive syntax with objective-supplied vocabulary; never select."""
    if type(base) is not ProposalPlan:
        raise ValueError("invalid plan")
    inspection = inspect_callable(source,symbol)
    shape = read_input_shape(inspection.schema_json)
    suggestions = suggest_name_hints(shape,needs,rules)
    identity = {"version":1,"inspection":inspection.inspection_digest,
                "rules":suggestions.rules_digest}
    digest = sha256(json.dumps(identity,sort_keys=True,separators=(",",":")).encode("ascii")).hexdigest()
    plan = add_input_shape(base,shape,needs,suggestions.hints,resource_ref,inspection_digest=digest)
    return CallableSuggestions(inspection,suggestions,plan)
