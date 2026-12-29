"""Project existing structured runtime metadata into provisional mappings.

This module does not execute a graph, install callbacks or authenticate results.
A tool name match is a caller-declared mapping, not proof of tool semantics,
resource identity, source ownership, or completeness.
"""
from dataclasses import asdict, dataclass, replace
from hashlib import sha256
import json
from uuid import uuid4

from .contracts import _label, _uuid4
from .observation_mapping import EventCategory, MetadataEvent, MetadataTrace, RunContext, propose_reported_observations
from supervoid_engine.contracts import ExecutionPhase, StructuredExecution
from supervoid_engine.runtime import validate_result
from .workflow_mapping import ProposalPlan, snapshot_id

MAX_RULES = 64
MAX_MAPPED_EVENTS = 512


@dataclass(frozen=True, slots=True)
class ToolRule:
    component: str
    capability: str
    kind: str
    resource_group: str
    resource_ref: str

    def __post_init__(self):
        for value in (self.component, self.capability, self.kind, self.resource_group, self.resource_ref):
            _label(value)


def validate_native_context(base, context, native):
    """Check structural scope only; the caller's claims are not authenticated."""
    if (type(base) is not ProposalPlan or type(context) is not RunContext or
            type(native) is not StructuredExecution):
        raise ValueError("invalid native context")
    ref = native.execution
    identity = ref.identity
    if ((ref.run_id, ref.execution_id) != (context.run_id, context.execution_id) or
            (identity.application_id, identity.release, identity.workflow_fingerprint) !=
            (context.application.application_id, context.application.release, context.workflow_fingerprint) or
            (ref.phase is not ExecutionPhase.BASELINE and ref.objective_id != context.objective_id)):
        raise ValueError("foreign native execution")
    validate_result(native, ref)
    # Use the existing mapper's complete plan/context validation, even for an empty trace.
    propose_reported_observations(base, MetadataTrace(context, ()))


def _map(base, context, native, rules, event_ids):
    if (type(rules) is not tuple or
            not 1 <= len(rules) <= MAX_RULES or any(type(r) is not ToolRule for r in rules) or
            len({r.component for r in rules}) != len(rules) or
            type(event_ids) is not tuple or len(event_ids) > MAX_MAPPED_EVENTS):
        raise ValueError("invalid native projection")
    for event_id in event_ids:
        _uuid4(event_id)
    if len(set(event_ids)) != len(event_ids):
        raise ValueError("duplicate projected event id")
    validate_native_context(base, context, native)
    by_component = {r.component: r for r in rules}
    events = []
    source_refs = []
    for event in native.events:
        if event.kind != "tool.started" or event.component_id not in by_component:
            continue
        rule = by_component[event.component_id]
        if len(events) >= len(event_ids):
            raise ValueError("missing projected event id")
        event_id = event_ids[len(events)]
        events.append(MetadataEvent(context, event_id, event.sequence + 1, EventCategory.TOOL,
            "native-runtime-report", rule.capability, rule.kind, rule.resource_group, rule.resource_ref))
        source_refs.append((event.event_id, event_id))
        if len(events) > MAX_MAPPED_EVENTS:
            raise ValueError("too many mapped native events")
    trace = MetadataTrace(context, tuple(events))
    if len(events) != len(event_ids):
        raise ValueError("unexpected projected event id")
    reported = propose_reported_observations(base, trace)
    identity_data = {"version": 1, "reported_plan": snapshot_id(reported.proposal_plan),
                     "native": asdict(native), "rules": [asdict(r) for r in sorted(rules, key=lambda x: x.component)]}
    data = json.dumps(identity_data, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    digest = sha256(data.encode("ascii")).hexdigest()
    return replace(reported, proposal_plan=replace(reported.proposal_plan, context_digest=digest)), tuple(source_refs)


@dataclass(frozen=True, slots=True)
class NativeProjection:
    base: ProposalPlan
    context: RunContext
    native: StructuredExecution
    rules: tuple[ToolRule, ...]
    event_ids: tuple[str, ...]

    def __post_init__(self):
        _map(self.base, self.context, self.native, self.rules, self.event_ids)

    @property
    def reported(self): return _map(self.base, self.context, self.native, self.rules, self.event_ids)[0]

    @property
    def source_refs(self): return _map(self.base, self.context, self.native, self.rules, self.event_ids)[1]

    @property
    def source_truncated(self): return any(e.kind == "observation.truncated" for e in self.native.events)

    @property
    def native_sequence_gaps(self):
        return any(event.sequence != index for index, event in enumerate(self.native.events))

    @property
    def observation_complete(self): return False

    @property
    def independently_verified(self): return False

    @property
    def readiness(self): return "unassessed"

    @property
    def execution_authorized(self): return False


def project_native_events(base, context, native, rules):
    if (type(native) is not StructuredExecution or type(rules) is not tuple or
            len(rules) > MAX_RULES or any(type(rule) is not ToolRule for rule in rules)):
        raise ValueError("invalid native projection")
    components = {rule.component for rule in rules}
    count = sum(1 for event in native.events if event.kind == "tool.started" and event.component_id in components)
    if count > MAX_MAPPED_EVENTS:
        raise ValueError("too many mapped native events")
    return NativeProjection(base, context, native, rules, tuple(str(uuid4()) for _ in range(count)))
