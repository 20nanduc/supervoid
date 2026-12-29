"""Inert, bounded adapter-reported workflow metadata for mapping candidates.

No target observer, adapter, workflow or state is invoked here. Inputs are
untrusted claims supplied by the caller; OBSERVED denotes the claimed origin,
not authenticated evidence or an independent verification.
"""
from dataclasses import asdict, dataclass
from enum import Enum
from hashlib import sha256
import json
import re

from .contracts import ApplicationProfile, Provenance, _label, _uuid4
from .workflow_mapping import Proposal, ProposalPlan, propose_plan, snapshot_id

MAX_EVENTS = 512
MAX_SEQUENCE = 1000000


class EventCategory(str, Enum):
    INPUT = "input"
    TOOL = "tool"
    STATE = "state"
    TRANSITION = "transition"


@dataclass(frozen=True, slots=True)
class RunContext:
    project_id: str
    assessment_id: str
    run_id: str
    execution_id: str
    application: ApplicationProfile
    objective_id: str
    objective_revision: str
    plan_revision: str
    plan_snapshot_id: str
    workflow_fingerprint: str

    def __post_init__(self):
        ids=(self.project_id,self.assessment_id,self.run_id,self.execution_id)
        for item in ids: _uuid4(item)
        if len(set(ids)) != len(ids) or type(self.application) is not ApplicationProfile:
            raise ValueError("invalid run identity")
        for value in (self.objective_id,self.objective_revision,self.plan_revision): _label(value)
        for value in (self.plan_snapshot_id,self.workflow_fingerprint):
            if type(value) is not str or re.fullmatch(r"[a-f0-9]{64}",value) is None:
                raise ValueError("invalid fingerprint")


@dataclass(frozen=True, slots=True)
class MetadataEvent:
    context: RunContext
    event_id: str
    sequence: int
    category: EventCategory
    source: str
    capability: str | None = None
    kind: str | None = None
    resource_group: str | None = None
    resource_ref: str | None = None
    from_step: str | None = None
    to_step: str | None = None

    def __post_init__(self):
        if (type(self.context) is not RunContext or type(self.category) is not EventCategory or
                type(self.sequence) is not int or not 1 <= self.sequence <= MAX_SEQUENCE):
            raise ValueError("invalid event")
        _uuid4(self.event_id); _label(self.source)
        values=(self.capability,self.kind,self.resource_group,self.resource_ref)
        if self.category is EventCategory.TRANSITION:
            if any(value is not None for value in values):
                raise ValueError("transition cannot assert capability")
            _label(self.from_step); _label(self.to_step)
        else:
            if self.from_step is not None or self.to_step is not None:
                raise ValueError("invalid event transition")
            for value in values: _label(value)


@dataclass(frozen=True, slots=True)
class MetadataTrace:
    context: RunContext
    events: tuple[MetadataEvent, ...]

    def __post_init__(self):
        if (type(self.context) is not RunContext or type(self.events) is not tuple or
                len(self.events) > MAX_EVENTS or any(type(event) is not MetadataEvent for event in self.events)):
            raise ValueError("invalid trace")
        last = 0
        ids = set()
        for event in self.events:
            if event.context != self.context or event.event_id in ids or event.sequence <= last:
                raise ValueError("conflicting trace identity or order")
            ids.add(event.event_id)
            last = event.sequence

    @property
    def sequence_gaps(self):
        result=[]
        expected=1
        for event in self.events:
            if event.sequence > expected:
                result.append((expected,event.sequence-1))
            expected=event.sequence+1
        return tuple(result)

    @property
    def continuity(self):
        return "no-events" if not self.events else "gaps-detected" if self.sequence_gaps else "no-gaps-detected"

    @property
    def observation_complete(self): return False

    @property
    def independently_verified(self): return False

    @property
    def execution_authorized(self): return False


def trace_id(trace):
    """Content mismatch identifier; this authenticates neither source nor events."""
    if type(trace) is not MetadataTrace:
        raise ValueError("invalid trace")
    data=json.dumps(asdict(trace),sort_keys=True,ensure_ascii=True,
                    separators=(",",":"),allow_nan=False).encode("ascii")
    return sha256(data).hexdigest()


@dataclass(frozen=True, slots=True)
class ReportedTracePlan:
    trace: MetadataTrace
    proposal_plan: ProposalPlan
    matching_event_ids: tuple[str, ...]

    def __post_init__(self):
        if (type(self.trace) is not MetadataTrace or type(self.proposal_plan) is not ProposalPlan or
                type(self.matching_event_ids) is not tuple):
            raise ValueError("invalid reported trace plan")
        context=self.trace.context
        plan=self.proposal_plan
        if ((plan.draft.project_id,plan.draft.assessment_id) != (context.project_id,context.assessment_id) or
                plan.application != context.application or
                (plan.objective.objective_id,plan.objective.objective_revision,plan.objective.plan_revision) !=
                (context.objective_id,context.objective_revision,context.plan_revision)):
            raise ValueError("foreign reported trace plan")
        matched=[]
        for event in self.trace.events:
            if event.category is EventCategory.TRANSITION:
                continue
            rows=[row for row in plan.requirements if
                  (row.requirement.kind,row.requirement.resource_group) == (event.kind,event.resource_group)]
            if rows:
                matched.append(event.event_id)
            for row in rows:
                if not any((p.capability,p.resource_ref,p.source,p.provenance) ==
                           (event.capability,event.resource_ref,"event-"+event.event_id,Provenance.OBSERVED)
                           for p in row.candidates):
                    raise ValueError("reported event missing from plan")
        if self.matching_event_ids != tuple(matched):
            raise ValueError("reported event references differ")

    @property
    def independently_verified(self): return False

    @property
    def readiness(self): return "unassessed"

    @property
    def execution_authorized(self): return False


def propose_reported_observations(base, trace):
    """Add reported capabilities to a scoped plan without verifying claims."""
    if type(base) is not ProposalPlan or type(trace) is not MetadataTrace:
        raise ValueError("invalid observation context")
    context=trace.context
    if ((base.draft.project_id,base.draft.assessment_id) != (context.project_id,context.assessment_id) or
            base.application != context.application or
            (base.objective.objective_id,base.objective.objective_revision,base.objective.plan_revision) !=
            (context.objective_id,context.objective_revision,context.plan_revision) or
            snapshot_id(base) != context.plan_snapshot_id):
        raise ValueError("foreign observation context")
    proposals=[p for row in base.requirements for p in row.candidates]
    matching=[]
    for event in trace.events:
        if event.category is EventCategory.TRANSITION:
            continue
        used=False
        for row in base.requirements:
            req=row.requirement
            if (event.kind,event.resource_group) == (req.kind,req.resource_group):
                proposals.append(Proposal(base.application,req.id,req.kind,req.resource_group,
                    event.capability,event.resource_ref,"event-"+event.event_id,Provenance.OBSERVED))
                used=True
                if len(proposals)>1024:
                    raise ValueError("too many observation proposals")
        if used: matching.append(event.event_id)
    identity={"version":1,"previous":snapshot_id(base),"trace":trace_id(trace)}
    digest=sha256(json.dumps(identity,sort_keys=True,separators=(",",":")).encode("ascii")).hexdigest()
    result=propose_plan(base.draft,base.application,base.objective,proposals,context_digest=digest)
    return ReportedTracePlan(trace,result,tuple(matching))
