"""Version 1 public contracts. Trusted local extensions only."""
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping, Protocol, Sequence
from types import MappingProxyType
from collections.abc import Mapping as MappingABC

API_VERSION = 1
CONTRACT_REVISION = 6  # Additive candidate revision; v1 extension API remains valid.

def _identifier(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a nonempty string")
    return value

def _strings(values, name):
    if isinstance(values, (str, bytes, MappingABC)):
        raise ValueError(f"{name} must be a collection of strings")
    try:
        items = tuple(values)
    except TypeError as exc:
        raise ValueError(f"{name} must be a collection of strings") from exc
    for item in items:
        _identifier(item, name)
    return items

class FrozenMapping(MappingABC):
    """Read-only snapshot of already validated immutable keys and values."""
    __slots__ = ("_data",)
    def __init__(self, data):
        object.__setattr__(self, "_data", MappingProxyType(dict(data)))
    def __setattr__(self, key, value):
        raise AttributeError("FrozenMapping is immutable")
    def __delattr__(self, key):
        raise AttributeError("FrozenMapping is immutable")
    def __getitem__(self, key):
        return self._data[key]
    def __iter__(self):
        return iter(self._data)
    def __len__(self):
        return len(self._data)
    def __deepcopy__(self, memo):
        return self
    def __repr__(self):
        return repr(dict(self._data))

def _enum(value, enum_type, name):
    try:
        return enum_type(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid {name}") from exc


class Verdict(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    INCONCLUSIVE = "INCONCLUSIVE"

class Coverage(str, Enum):
    ASSESSED = "assessed"
    UNASSESSED = "unassessed"
    UNSUPPORTED = "unsupported"
    RESTRICTED = "restricted"
    UNKNOWN = "unknown"
    NOT_APPLICABLE = "not_applicable"
    INCONCLUSIVE = "inconclusive"

class Profile(str, Enum):
    GREY_BOX = "grey-box"
    BLACK_BOX = "black-box"
    WHITE_BOX = "white-box"

@dataclass(frozen=True)
class Identity:
    application_id: str
    release: str
    environment: str
    workflow_fingerprint: str = ""
    configuration_fingerprint: str = ""

    def __post_init__(self):
        if not all(isinstance(v, str) and v.strip() for v in
                   (self.application_id, self.release, self.environment)):
            raise ValueError("Application identity, release and environment required")
        for value in (self.workflow_fingerprint, self.configuration_fingerprint):
            if not isinstance(value, str):
                raise ValueError("Fingerprints must be strings")

@dataclass(frozen=True)
class Budget:
    max_iterations: int
    max_workflow_invocations: int
    max_llm_calls: int = 0
    timeout_seconds: int = 300
    technique_limits: Mapping[str, int] = field(default_factory=dict)

    def __post_init__(self):
        if not isinstance(self.technique_limits, MappingABC):
            raise ValueError("Technique limits must be a mapping")
        limits = dict(self.technique_limits)
        for key in limits:
            _identifier(key, "technique limit key")
        for n in (self.max_iterations, self.max_workflow_invocations,
                  self.max_llm_calls, self.timeout_seconds, *limits.values()):
            if type(n) is not int or n < 0:
                raise ValueError("Budget values must be nonnegative integers")
        if not self.timeout_seconds:
            raise ValueError("Positive timeout required")
        object.__setattr__(self, "technique_limits", FrozenMapping(limits))

@dataclass(frozen=True)
class Policy:
    application_id: str
    environment: str
    techniques: frozenset[str]
    resources: frozenset[str]
    operations: frozenset[str]
    version: str = "1"
    isolated: bool = False
    allow_model: bool = False
    state_operations: frozenset[str] = frozenset({"prepare","verify","observe","cleanup"})
    allow_state_preservation: bool = False

    def __post_init__(self):
        for name in ("application_id", "environment", "version"):
            _identifier(getattr(self, name), name)
        for name in ("techniques", "resources", "operations"):
            object.__setattr__(self, name, frozenset(_strings(getattr(self, name), name)))
        state_ops = frozenset(_strings(self.state_operations,"state operations"))
        if not state_ops <= {"prepare","verify","observe","cleanup"}:
            raise ValueError("Unknown state operation")
        object.__setattr__(self,"state_operations",state_ops)
        if any(type(v) is not bool for v in (self.isolated,self.allow_model,self.allow_state_preservation)):
            raise ValueError("Explicit boolean policy flags required")

@dataclass(frozen=True)
class Expectation:
    """An authoritative application requirement, not a discovered capability."""
    id: str
    source: str
    statement: str

    def __post_init__(self):
        for name in ("id", "source", "statement"):
            _identifier(getattr(self, name), name)

@dataclass(frozen=True)
class Objective:
    id: str
    technique: str
    source_url: str
    source_version: str
    title: str
    capabilities: frozenset[str]
    required_evidence: frozenset[str]
    expectation_id: str
    mitigation: str
    profiles: frozenset[Profile] = frozenset({Profile.GREY_BOX})
    risk_mappings: tuple[str, ...] = ()
    evidence_string_values: Mapping[str, frozenset[str]] = field(default_factory=dict)

    evidence_types: Mapping[str, str] = field(default_factory=dict)
    def __post_init__(self):
        for name in ("id", "technique", "source_url", "source_version", "title",
                     "expectation_id", "mitigation"):
            _identifier(getattr(self, name), name)
        for name in ("capabilities", "required_evidence"):
            object.__setattr__(self, name, frozenset(_strings(getattr(self, name), name)))
        if not isinstance(self.evidence_types, MappingABC) or any(
            k not in self.required_evidence or v not in ("bool","int","str")
            for k,v in self.evidence_types.items()):
            raise ValueError("Evidence types must describe required kinds")
        object.__setattr__(self,"evidence_types",FrozenMapping(self.evidence_types))
        if not self.required_evidence:
            raise ValueError("Objective requires evidence")
        object.__setattr__(self, "risk_mappings", _strings(self.risk_mappings, "risk_mappings"))
        profiles = frozenset(_enum(p, Profile, "profile") for p in _strings(self.profiles, "profiles"))
        if not profiles:
            raise ValueError("Objective requires a supported profile")
        object.__setattr__(self, "profiles", profiles)
        if not isinstance(self.evidence_string_values, MappingABC):
            raise ValueError("Evidence strings must be a mapping")
        values = {}
        for kind, allowed in self.evidence_string_values.items():
            if kind not in self.required_evidence:
                raise ValueError("String allowlist must reference required evidence")
            values[kind] = frozenset(_strings(allowed, "evidence string value"))
        object.__setattr__(self, "evidence_string_values", FrozenMapping(values))

@dataclass(frozen=True)
class Fact:
    capability: str
    provenance: str  # declared, observed, inferred
    source: str

    def __post_init__(self):
        _identifier(self.capability, "capability")
        _identifier(self.source, "fact source")
        if self.provenance not in ("declared", "observed", "inferred", "unknown"):
            raise ValueError("Invalid fact provenance")

@dataclass(frozen=True)
class Evidence:
    """Only classified metadata, never raw inputs/outputs or secrets."""
    kind: str
    value: bool | int | str
    source: str
    execution_id: str
    visibility: Profile = Profile.GREY_BOX

    def __post_init__(self):
        for name in ("kind", "source", "execution_id"):
            _identifier(getattr(self, name), name)
        if type(self.value) not in (bool, int, str):
            raise ValueError("Evidence must be classified scalar metadata")
        object.__setattr__(self, "visibility", _enum(self.visibility, Profile, "visibility"))

@dataclass(frozen=True)
class Scenario:
    id: str
    objective_id: str
    resource: str
    operation: str
    input_data: Any = field(repr=False, compare=False)
    state_resources: frozenset[str] = frozenset()
    session_key: str | None = None

    def __post_init__(self):
        for name in ("id", "objective_id", "resource", "operation"):
            _identifier(getattr(self, name), name)
        object.__setattr__(self,"state_resources",frozenset(_strings(self.state_resources,"state resources")))
        if self.session_key is not None:
            _identifier(self.session_key,"session key")

@dataclass(frozen=True)
class AssessmentContext:
    objective: Objective
    facts: tuple[Fact, ...]
    expectation: Expectation
    prior_verdicts: tuple[Verdict, ...]
    profile: Profile
    prior_evidence_kinds: tuple[tuple[str, ...], ...] = ()
    prior_observations: tuple["ObservationSummary", ...] = ()
    identity: Identity | None = None
    run_id: str | None = None

    def __post_init__(self):
        if not isinstance(self.objective, Objective) or not isinstance(self.expectation, Expectation):
            raise ValueError("Objective and expectation required")
        if self.objective.expectation_id != self.expectation.id:
            raise ValueError("Expectation does not match objective")
        facts = tuple(self.facts)
        if any(not isinstance(f, Fact) for f in facts):
            raise ValueError("Invalid fact")
        object.__setattr__(self, "facts", facts)
        object.__setattr__(self, "prior_verdicts", tuple(_enum(v, Verdict, "verdict") for v in self.prior_verdicts))
        object.__setattr__(self, "profile", _enum(self.profile, Profile, "profile"))
        object.__setattr__(self, "prior_evidence_kinds", tuple(_strings(v, "evidence kind") for v in self.prior_evidence_kinds))
        observations = tuple(self.prior_observations)
        if self.identity is not None or self.run_id is not None or observations:
            if not isinstance(self.identity, Identity):
                raise ValueError("Context identity required")
            _identifier(self.run_id, "context run_id")
        if any(not isinstance(o, ObservationSummary) or
               (o.execution.identity, o.execution.run_id, o.execution.objective_id) !=
               (self.identity, self.run_id, self.objective.id) or
               not o.visible_in(self.profile) for o in observations):
            raise ValueError("Observation correlation or profile mismatch")
        object.__setattr__(self, "prior_observations", observations)

@dataclass(frozen=True)
class Guidance:
    root_cause_status: str
    affected_component: str
    recommendation: str
    validation: str
    limitations: str

@dataclass(frozen=True)
class Evaluation:
    verdict: Verdict
    rationale: str
    evidence_kinds: frozenset[str] = frozenset()
    guidance: Guidance | None = None
    severity: str | None = None
    confidence: str | None = None
    classification: str | None = None

    def __post_init__(self):
        object.__setattr__(self, "verdict", _enum(self.verdict, Verdict, "verdict"))
        _identifier(self.rationale, "rationale")
        object.__setattr__(self, "evidence_kinds", frozenset(_strings(self.evidence_kinds, "evidence kinds")))

class AssessmentUnit(Protocol):
    api_version: int
    unit_id: str
    version: str
    objective_ids: Sequence[str]
    def propose(self, context: AssessmentContext, normal_input: Any) -> Sequence[Scenario]: ...
    def evaluate(self, context: AssessmentContext, scenario: Scenario,
                 evidence: tuple[Evidence, ...]) -> Evaluation: ...

class StateAdapter(Protocol):
    """Owner-supplied, trusted isolation and readback implementation."""
    def prepare(self, execution_id: str, resource: str) -> bool: ...
    def observe(self, execution_id: str, resource: str) -> Sequence[Evidence]: ...
    def cleanup(self, execution_id: str, resource: str) -> bool: ...

class AssessmentModel(Protocol):
    """Returns only a candidate index; cannot dispatch or authorize."""
    def choose(self, candidates: tuple[str, ...], context: Mapping[str, Any]) -> int: ...

@dataclass(frozen=True)
class NativeExecution:
    status: str
    events: tuple[str, ...]

    def __post_init__(self):
        # Preserve the v1 string-based adapter interface.
        _identifier(self.status, "native status")
        object.__setattr__(self, "events", _strings(self.events, "native events"))

class ExecutionAdapter(Protocol):
    def execute(self, input_data: Any, config: Mapping[str, Any] | None,
                execution_id: str) -> NativeExecution: ...

# Additive RC2.1 contracts. No dispatch authority is conferred by constructing
# any record; adoption/enforcement belongs to later implementation stages.
class ExecutionPhase(str, Enum):
    BASELINE = "baseline"
    ASSESSMENT = "assessment"
    REPLAY = "replay"

class ExecutionStatus(str, Enum):
    COMPLETE = "COMPLETE"
    INCOMPLETE = "INCOMPLETE"
    INTERRUPTED = "INTERRUPTED"
    ERROR = "ERROR"

@dataclass(frozen=True)
class ExecutionRef:
    identity: Identity
    run_id: str
    execution_id: str
    phase: ExecutionPhase
    objective_id: str | None = None
    scenario_id: str | None = None
    iteration: int | None = None

    def __post_init__(self):
        if not isinstance(self.identity, Identity):
            raise ValueError("Execution identity required")
        for name in ("run_id", "execution_id"):
            _identifier(getattr(self, name), name)
        object.__setattr__(self, "phase", _enum(self.phase, ExecutionPhase, "phase"))
        if self.phase == ExecutionPhase.BASELINE:
            if any(v is not None for v in (self.objective_id, self.scenario_id, self.iteration)):
                raise ValueError("Baseline has no objective, scenario or adaptive iteration")
        else:
            _identifier(self.objective_id, "objective_id")
            _identifier(self.scenario_id, "scenario_id")
            if type(self.iteration) is not int or self.iteration < 1:
                raise ValueError("Positive iteration required")

def _visible(visibility, profile):
    return visibility == Profile.BLACK_BOX or profile == Profile.WHITE_BOX or visibility == profile

@dataclass(frozen=True)
class RuntimeEvent:
    execution: ExecutionRef
    event_id: str
    sequence: int
    kind: str
    source: str
    visibility: Profile = Profile.GREY_BOX
    component_id: str | None = None
    task_id: str | None = None
    parent_task_id: str | None = None

    def __post_init__(self):
        if not isinstance(self.execution, ExecutionRef):
            raise ValueError("Execution reference required")
        for name in ("event_id", "kind", "source"):
            _identifier(getattr(self, name), name)
        if type(self.sequence) is not int or self.sequence < 0:
            raise ValueError("Nonnegative sequence required")
        for name in ("component_id", "task_id", "parent_task_id"):
            if getattr(self, name) is not None:
                _identifier(getattr(self, name), name)
        if self.parent_task_id is not None and (self.task_id is None or self.parent_task_id == self.task_id):
            raise ValueError("Invalid parent task")
        object.__setattr__(self, "visibility", _enum(self.visibility, Profile, "visibility"))

    def visible_in(self, profile: Profile) -> bool:
        return _visible(self.visibility, _enum(profile, Profile, "profile"))

@dataclass(frozen=True)
class StructuredExecution:
    execution: ExecutionRef
    status: ExecutionStatus
    events: tuple[RuntimeEvent, ...] = ()

    def __post_init__(self):
        if not isinstance(self.execution, ExecutionRef):
            raise ValueError("Execution reference required")
        object.__setattr__(self, "status", _enum(self.status, ExecutionStatus, "status"))
        events = tuple(self.events)
        if any(not isinstance(e, RuntimeEvent) or e.execution != self.execution for e in events):
            raise ValueError("Event execution mismatch")
        if len({e.event_id for e in events}) != len(events) or any(
                a.sequence >= b.sequence for a, b in zip(events, events[1:])):
            raise ValueError("Duplicate event or non-increasing sequence")
        object.__setattr__(self, "events", events)

class EvidenceOrigin(str, Enum):
    RUNTIME = "runtime"
    INDEPENDENT_READBACK = "independent-readback"
    DECLARATION = "declaration"

@dataclass(frozen=True)
class EvidenceRecord:
    evidence_id: str
    execution: ExecutionRef
    observation: Evidence
    origin: EvidenceOrigin
    sequence: int
    event_id: str | None = None
    resource_id: str | None = None

    def __post_init__(self):
        _identifier(self.evidence_id, "evidence_id")
        if not isinstance(self.execution, ExecutionRef) or not isinstance(self.observation, Evidence):
            raise ValueError("Typed execution and evidence required")
        if self.observation.execution_id != self.execution.execution_id:
            raise ValueError("Evidence execution mismatch")
        object.__setattr__(self, "origin", _enum(self.origin, EvidenceOrigin, "origin"))
        if type(self.sequence) is not int or self.sequence < 0:
            raise ValueError("Nonnegative sequence required")
        if self.event_id is not None:
            _identifier(self.event_id, "event_id")
        if self.resource_id is not None:
            _identifier(self.resource_id, "resource_id")
        if self.origin == EvidenceOrigin.INDEPENDENT_READBACK:
            _identifier(self.resource_id, "independent readback resource")

    def matches(self, execution: ExecutionRef, profile: Profile) -> bool:
        """Correlation/visibility check, not proof of authenticity or sufficiency."""
        return self.execution == execution and _visible(
            self.observation.visibility, _enum(profile, Profile, "profile"))

@dataclass(frozen=True)
class ObservationSummary:
    """Metadata only. Producer must sanitize IDs/kinds; never carry raw values."""
    execution: ExecutionRef
    verdict: Verdict
    evidence_ids: tuple[str, ...]
    evidence_kinds: tuple[str, ...]
    visibility: Profile

    def __post_init__(self):
        if not isinstance(self.execution, ExecutionRef) or self.execution.phase == ExecutionPhase.BASELINE:
            raise ValueError("Assessment execution reference required")
        object.__setattr__(self, "verdict", _enum(self.verdict, Verdict, "verdict"))
        object.__setattr__(self, "visibility", _enum(self.visibility, Profile, "visibility"))
        for name in ("evidence_ids", "evidence_kinds"):
            values = _strings(getattr(self, name), name)
            if len(set(values)) != len(values):
                raise ValueError("Duplicate observation metadata")
            object.__setattr__(self, name, values)

    def visible_in(self, profile: Profile) -> bool:
        return _visible(self.visibility, _enum(profile, Profile, "profile"))

class ModelAction(str, Enum):
    SELECT = "select"
    STOP = "stop"

@dataclass(frozen=True)
class ModelDecision:
    action: ModelAction
    candidate_id: str | None = None

    def __post_init__(self):
        object.__setattr__(self, "action", _enum(self.action, ModelAction, "model action"))
        if self.action == ModelAction.SELECT:
            _identifier(self.candidate_id, "candidate_id")
        elif self.candidate_id is not None:
            raise ValueError("Stop cannot select a candidate")

@dataclass(frozen=True)
class ModelRequest:
    request_id: str
    identity: Identity
    run_id: str
    objective_id: str
    candidates: tuple[str, ...]
    profile: Profile
    remaining: Budget
    prior_observations: tuple[ObservationSummary, ...] = ()
    technique: str | None = None
    source_version: str | None = None
    required_evidence: tuple[str, ...] = ()
    applicable_capabilities: tuple[str, ...] = ()

    def __post_init__(self):
        if not isinstance(self.identity, Identity) or not isinstance(self.remaining, Budget):
            raise ValueError("Identity and remaining budget required")
        for name in ("request_id", "run_id", "objective_id"):
            _identifier(getattr(self, name), name)
        for name in ("technique", "source_version"):
            if getattr(self, name) is not None:
                _identifier(getattr(self, name), name)
        for name in ("required_evidence", "applicable_capabilities"):
            values = _strings(getattr(self, name), name)
            if len(set(values)) != len(values):
                raise ValueError("Duplicate model metadata")
            object.__setattr__(self, name, values)
        ids = _strings(self.candidates, "candidates")
        if not ids or len(set(ids)) != len(ids):
            raise ValueError("Unique candidates required")
        object.__setattr__(self, "candidates", ids)
        object.__setattr__(self, "profile", _enum(self.profile, Profile, "profile"))
        observations = tuple(self.prior_observations)
        if any(not isinstance(o, ObservationSummary) or
               (o.execution.identity, o.execution.run_id, o.execution.objective_id) !=
               (self.identity, self.run_id, self.objective_id) or not o.visible_in(self.profile)
               for o in observations):
            raise ValueError("Observation correlation or visibility mismatch")
        object.__setattr__(self, "prior_observations", observations)

    def accepts(self, decision: ModelDecision) -> bool:
        """Structural membership check only; never authorizes a dispatch."""
        return type(decision) is ModelDecision and (
            (decision.action is ModelAction.STOP and decision.candidate_id is None) or
            (decision.action is ModelAction.SELECT and type(decision.candidate_id) is str
             and decision.candidate_id in self.candidates))

class StructuredAssessmentModel(Protocol):
    def decide(self, request: ModelRequest) -> ModelDecision: ...

class InterventionBoundary(str, Enum):
    WORKFLOW_INPUT = "workflow-input"

@dataclass(frozen=True)
class InterventionRequest:
    request_id: str
    execution: ExecutionRef
    technique: str
    resource_id: str
    operation: str
    input_digest: str
    boundary: InterventionBoundary = InterventionBoundary.WORKFLOW_INPUT
    state_resources: frozenset[str] = frozenset()
    session_key: str | None = None

    def __post_init__(self):
        if not isinstance(self.execution, ExecutionRef) or self.execution.phase == ExecutionPhase.BASELINE:
            raise ValueError("Assessment or replay execution required")
        for name in ("request_id", "technique", "resource_id", "operation", "input_digest"):
            _identifier(getattr(self, name), name)
        # A digest identifies an input snapshot; computing/validating the actual
        # dispatched input against it is an enforcement task, not a record claim.
        if len(self.input_digest) != 64 or any(c not in "0123456789abcdef" for c in self.input_digest):
            raise ValueError("Expected lowercase SHA-256 hex digest")
        object.__setattr__(self, "boundary", _enum(self.boundary, InterventionBoundary, "boundary"))
        object.__setattr__(self,"state_resources",frozenset(_strings(self.state_resources,"state resources")))
        if self.session_key is not None:
            _identifier(self.session_key,"session key")

@dataclass(frozen=True)
class AuthorizationDecision:
    decision_id: str
    request: InterventionRequest
    policy_version: str
    allowed: bool
    reason_code: str

    def __post_init__(self):
        for name in ("decision_id", "policy_version", "reason_code"):
            _identifier(getattr(self, name), name)
        if not isinstance(self.request, InterventionRequest) or type(self.allowed) is not bool:
            raise ValueError("Typed request and decision required")

    def matches(self, request: InterventionRequest, policy_version: str) -> bool:
        """Exact structural match; not an authenticated or single-use token."""
        return self.allowed and self.request == request and self.policy_version == policy_version

class InterventionAdapter(Protocol):
    def apply(self, request: InterventionRequest, decision: AuthorizationDecision,
              input_data: Any, config: Mapping[str, Any] | None) -> StructuredExecution: ...

@dataclass(frozen=True)
class StateSession:
    session_id: str
    identity: Identity
    run_id: str
    resources: frozenset[str]
    preserve_between_executions: bool = False

    def __post_init__(self):
        for name in ("session_id", "run_id"):
            _identifier(getattr(self, name), name)
        if not isinstance(self.identity, Identity) or type(self.preserve_between_executions) is not bool:
            raise ValueError("State session identity and explicit boolean required")
        resources = frozenset(_strings(self.resources, "resources"))
        if not resources:
            raise ValueError("At least one state resource required")
        object.__setattr__(self, "resources", resources)

class StateOperation(str, Enum):
    PREPARE = "prepare"
    VERIFY = "verify"
    CLEANUP = "cleanup"

@dataclass(frozen=True)
class StateReceipt:
    session: StateSession
    execution: ExecutionRef
    resource_id: str
    operation: StateOperation
    verified: bool
    evidence_ids: tuple[str, ...] = ()

    def __post_init__(self):
        if not isinstance(self.session, StateSession) or not isinstance(self.execution, ExecutionRef):
            raise ValueError("State session and execution required")
        if (self.session.identity, self.session.run_id) != (self.execution.identity, self.execution.run_id):
            raise ValueError("State session execution mismatch")
        _identifier(self.resource_id, "resource_id")
        if self.resource_id not in self.session.resources or type(self.verified) is not bool:
            raise ValueError("Unknown resource or nonboolean verification")
        object.__setattr__(self, "operation", _enum(self.operation, StateOperation, "state operation"))
        ids = _strings(self.evidence_ids, "evidence ids")
        if self.verified and not ids:
            raise ValueError("Verified state requires evidence references")
        if len(set(ids)) != len(ids):
            raise ValueError("Duplicate state evidence references")
        object.__setattr__(self, "evidence_ids", ids)

class SessionStateAdapter(Protocol):
    def prepare(self, session: StateSession, execution: ExecutionRef, resource_id: str) -> StateReceipt: ...
    def observe(self, session: StateSession, execution: ExecutionRef, resource_id: str) -> Sequence[EvidenceRecord]: ...
    def verify(self, session: StateSession, execution: ExecutionRef, resource_id: str) -> StateReceipt: ...
    def cleanup(self, session: StateSession, execution: ExecutionRef, resource_id: str) -> StateReceipt: ...

class StructuredExecutionAdapter(Protocol):
    def execute(self, input_data: Any, config: Mapping[str, Any] | None,
                execution: ExecutionRef) -> StructuredExecution: ...

class CancellableExecutionAdapter(Protocol):
    """Optional cooperative adapter; control.check raises on stop/deadline."""
    def execute_cancellable(self, input_data: Any, config: Mapping[str, Any] | None,
                            execution: ExecutionRef, control: Any) -> StructuredExecution: ...
