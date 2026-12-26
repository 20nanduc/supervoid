"""Explicit, provisional selection from untrusted native tool suggestions.

Selections are caller-provided and must be scoped to one suggestion snapshot.
They do not authenticate a source, establish semantics, or authorize execution.
"""
from dataclasses import asdict, dataclass
import re

from contracts import Provenance, _label
from native_tool_suggestions import NativeToolSuggestions, _digest
from workflow_mapping import Choice, Proposal, propose_plan, select_mappings, snapshot_id

MAX_CHOICES = 512


@dataclass(frozen=True, slots=True)
class ToolSuggestionChoice:
    suggestion_id: str
    requirement_id: str
    component: str
    resource_ref: str

    def __post_init__(self):
        if type(self.suggestion_id) is not str or re.fullmatch(r"[0-9a-f]{64}", self.suggestion_id) is None:
            raise ValueError("invalid suggestion identifier")
        for value in (self.requirement_id, self.component, self.resource_ref):
            _label(value)


def _build(suggestions, choices):
    if (type(suggestions) is not NativeToolSuggestions or type(choices) is not tuple or
            len(choices) > MAX_CHOICES or any(type(c) is not ToolSuggestionChoice for c in choices)):
        raise ValueError("invalid tool selection")
    if len({(c.requirement_id, c.component) for c in choices}) != len(choices):
        raise ValueError("duplicate tool selection")
    expected = suggestions.suggestion_id
    available = {(s.requirement_id, s.component): s for s in suggestions.suggestions}
    base = suggestions.inventory.base
    requirements = {row.requirement.id: row.requirement for row in base.requirements}
    proposals = [p for row in base.requirements for p in row.candidates]
    for choice in choices:
        if choice.suggestion_id != expected or (choice.requirement_id, choice.component) not in available:
            raise ValueError("stale or unsuggested tool")
        candidate = available[(choice.requirement_id, choice.component)]
        requirement = requirements[choice.requirement_id]
        for event_id in candidate.source_event_ids:
            proposals.append(Proposal(base.application, requirement.id, requirement.kind,
                requirement.resource_group, choice.component, choice.resource_ref,
                "native-" + event_id, Provenance.INFERRED))
    ordered = sorted((asdict(c) for c in choices), key=lambda c: (c["requirement_id"], c["component"], c["resource_ref"]))
    digest = _digest({"version": 1, "suggestion_id": expected, "choices": ordered})
    plan = propose_plan(base.draft, base.application, base.objective, proposals, context_digest=digest)
    plan_id = snapshot_id(plan)
    mapped_choices = tuple(Choice(plan_id, c.requirement_id, c.component, c.resource_ref) for c in choices)
    return select_mappings(plan, mapped_choices)


@dataclass(frozen=True, slots=True)
class NativeToolSelection:
    suggestions: NativeToolSuggestions
    choices: tuple[ToolSuggestionChoice, ...]

    def __post_init__(self):
        _build(self.suggestions, self.choices)

    @property
    def mapping(self): return _build(self.suggestions, self.choices)

    @property
    def independently_verified(self): return False

    @property
    def readiness(self): return "unassessed"

    @property
    def execution_authorized(self): return False


def select_native_tool_suggestions(suggestions, choices):
    return NativeToolSelection(suggestions, choices)
