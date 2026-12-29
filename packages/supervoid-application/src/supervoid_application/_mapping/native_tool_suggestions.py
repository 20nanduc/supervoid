"""Bounded, unverified tool-name suggestions from existing runtime records.

No workflow is executed here. Tool names and event records are caller-reported;
exact name matches are inferred suggestions, not proof of capabilities or scope.
"""
from dataclasses import asdict, dataclass
from hashlib import sha256
import json

from .contracts import Provenance, _label
from .input_name_suggestions import RuleSet, _normalize, _rules_digest
from .native_event_mapping import validate_native_context
from .workflow_mapping import ProposalPlan, snapshot_id
from .observation_mapping import RunContext
from supervoid_engine.contracts import StructuredExecution

MAX_TOOL_STARTS = 512


def _digest(value):
    data = json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    return sha256(data.encode("ascii")).hexdigest()


@dataclass(frozen=True, slots=True)
class ReportedTool:
    component: str
    source_event_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ToolSuggestion:
    requirement_id: str
    component: str
    source_event_ids: tuple[str, ...]

    @property
    def provenance(self): return Provenance.INFERRED

    @property
    def verified(self): return False


@dataclass(frozen=True, slots=True)
class AmbiguousTool:
    component: str
    requirement_ids: tuple[str, ...]
    source_event_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class NativeToolInventory:
    base: ProposalPlan
    context: RunContext
    native: StructuredExecution

    def __post_init__(self):
        validate_native_context(self.base, self.context, self.native)
        if sum(e.kind == "tool.started" for e in self.native.events) > MAX_TOOL_STARTS:
            raise ValueError("too many reported tool starts")

    @property
    def tools(self):
        grouped = {}
        for event in self.native.events:
            if event.kind == "tool.started" and event.component_id is not None:
                grouped.setdefault(event.component_id, []).append(event.event_id)
        return tuple(ReportedTool(name, tuple(grouped[name])) for name in sorted(grouped))

    @property
    def unnamed_starts(self):
        return sum(e.kind == "tool.started" and e.component_id is None for e in self.native.events)

    @property
    def source_truncated(self): return any(e.kind == "observation.truncated" for e in self.native.events)

    @property
    def inventory_id(self):
        return _digest({"version": 1, "base": snapshot_id(self.base),
                        "context": asdict(self.context), "native": asdict(self.native)})

    @property
    def inventory_complete(self): return False

    @property
    def independently_verified(self): return False

    @property
    def execution_authorized(self): return False


@dataclass(frozen=True, slots=True)
class NativeToolSuggestions:
    inventory: NativeToolInventory
    rules: RuleSet

    def __post_init__(self):
        if type(self.inventory) is not NativeToolInventory or type(self.rules) is not RuleSet:
            raise ValueError("invalid suggestion context")
        requested = {row.requirement.id for row in self.inventory.base.requirements}
        if not {rule.semantic_role for rule in self.rules.rules} <= requested:
            raise ValueError("unrequested requirement")

    def _partition(self):
        vocabulary = {r.semantic_role: {_normalize(a) for a in r.aliases} for r in self.rules.rules}
        suggestions, ambiguous, unmatched = [], [], []
        for tool in self.inventory.tools:
            # Component names outside the mapping label contract cannot become proposals.
            try:
                _label(tool.component)
                name = _normalize(tool.component)
            except ValueError:
                name = None
            matches = tuple(sorted(role for role, aliases in vocabulary.items() if name is not None and name in aliases))
            if len(matches) == 1:
                suggestions.append(ToolSuggestion(matches[0], tool.component, tool.source_event_ids))
            elif len(matches) > 1:
                ambiguous.append(AmbiguousTool(tool.component, matches, tool.source_event_ids))
            else:
                unmatched.append(tool)
        return tuple(suggestions), tuple(ambiguous), tuple(unmatched)

    @property
    def suggestions(self): return self._partition()[0]

    @property
    def ambiguous(self): return self._partition()[1]

    @property
    def unmatched(self): return self._partition()[2]

    @property
    def suggestion_id(self):
        return _digest({"version": 1, "inventory": self.inventory.inventory_id, "rules": _rules_digest(self.rules)})

    @property
    def inventory_complete(self): return False

    @property
    def independently_verified(self): return False

    @property
    def readiness(self): return "unassessed"

    @property
    def execution_authorized(self): return False


def suggest_native_tools(base, context, native, rules):
    return NativeToolSuggestions(NativeToolInventory(base, context, native), rules)
