"""Inert multi-step mapping proposals. No discovery, verification or execution.

The caller supplies metadata and candidate facts. All bindings are provisional;
matching labels is not evidence that the target capability has the stated
semantics or that an actor is authorized to use it.
"""
from dataclasses import asdict, dataclass
from enum import Enum
from hashlib import sha256
import json
import re

from .contracts import ApplicationProfile, AssessmentDraft, Provenance, _label


@dataclass(frozen=True, slots=True)
class Requirement:
    id: str
    kind: str
    resource_group: str
    minimum: int = 1
    maximum: int = 1

    def __post_init__(self):
        for value in (self.id, self.kind, self.resource_group):
            _label(value)
        if (type(self.minimum) is not int or type(self.maximum) is not int or
                not 1 <= self.minimum <= self.maximum <= 16):
            raise ValueError("invalid cardinality")


def _labels(values, *, maximum):
    if type(values) is not tuple or len(values) > maximum:
        raise ValueError("bounded immutable labels required")
    for value in values:
        _label(value)
    if len(set(values)) != len(values):
        raise ValueError("duplicate label")


@dataclass(frozen=True, slots=True)
class Step:
    id: str
    requires: tuple[str, ...]
    depends_on: tuple[str, ...] = ()

    def __post_init__(self):
        _label(self.id)
        _labels(self.requires, maximum=128)
        _labels(self.depends_on, maximum=64)


@dataclass(frozen=True, slots=True)
class ObjectivePlan:
    objective_id: str
    objective_revision: str
    plan_revision: str
    requirements: tuple[Requirement, ...]
    steps: tuple[Step, ...]

    def __post_init__(self):
        for value in (self.objective_id, self.objective_revision, self.plan_revision):
            _label(value)
        if (type(self.requirements) is not tuple or not 1 <= len(self.requirements) <= 128 or
                any(type(x) is not Requirement for x in self.requirements)):
            raise ValueError("invalid requirements")
        if (type(self.steps) is not tuple or not 1 <= len(self.steps) <= 64 or
                any(type(x) is not Step for x in self.steps)):
            raise ValueError("invalid steps")
        reqs = {r.id for r in self.requirements}
        steps = {s.id: s for s in self.steps}
        if len(reqs) != len(self.requirements) or len(steps) != len(self.steps):
            raise ValueError("duplicate identity")
        referenced = set()
        for step in self.steps:
            if not set(step.requires) <= reqs or not set(step.depends_on) <= steps.keys():
                raise ValueError("unknown reference")
            referenced.update(step.requires)
        if referenced != reqs:
            raise ValueError("unreferenced requirement")
        remaining = set(steps)
        while remaining:
            ready = {sid for sid in remaining if not (set(steps[sid].depends_on) & remaining)}
            if not ready:
                raise ValueError("cyclic workflow")
            remaining -= ready


@dataclass(frozen=True, slots=True)
class Proposal:
    application: ApplicationProfile
    requirement_id: str
    kind: str
    resource_group: str
    capability: str
    resource_ref: str
    source: str
    provenance: Provenance

    def __post_init__(self):
        if type(self.application) is not ApplicationProfile or type(self.provenance) is not Provenance:
            raise ValueError("invalid proposal provenance")
        for value in (self.requirement_id, self.kind, self.resource_group,
                      self.capability, self.resource_ref, self.source):
            _label(value)


class Availability(str, Enum):
    MISSING = "missing"
    SINGLE = "one-candidate"
    MULTIPLE = "multiple-candidates"


def _availability(candidates):
    options = {(x.capability, x.resource_ref) for x in candidates}
    return (Availability.MISSING if not options else
            Availability.SINGLE if len(options) == 1 else Availability.MULTIPLE)


@dataclass(frozen=True, slots=True)
class RequirementProposals:
    requirement: Requirement
    availability: Availability
    candidates: tuple[Proposal, ...]

    def __post_init__(self):
        if (type(self.requirement) is not Requirement or type(self.candidates) is not tuple or
                len(self.candidates) > 64 or any(type(p) is not Proposal for p in self.candidates)):
            raise ValueError("invalid requirement proposals")
        if (len(set(self.candidates)) != len(self.candidates) or
                self.availability is not _availability(self.candidates) or
                any((p.requirement_id, p.kind, p.resource_group) !=
                    (self.requirement.id, self.requirement.kind, self.requirement.resource_group)
                    for p in self.candidates)):
            raise ValueError("invalid requirement proposals")


@dataclass(frozen=True, slots=True)
class ProposalPlan:
    draft: AssessmentDraft
    application: ApplicationProfile
    objective: ObjectivePlan
    requirements: tuple[RequirementProposals, ...]
    context_digest: str | None = None

    def __post_init__(self):
        if (type(self.draft) is not AssessmentDraft or type(self.application) is not ApplicationProfile or
                type(self.objective) is not ObjectivePlan or type(self.requirements) is not tuple or
                (self.context_digest is not None and (type(self.context_digest) is not str or
                 re.fullmatch(r"[0-9a-f]{64}", self.context_digest) is None)) or
                any(type(row) is not RequirementProposals for row in self.requirements) or
                sum(len(row.candidates) for row in self.requirements) > 1024 or
                tuple(row.requirement for row in self.requirements) != self.objective.requirements or
                (self.draft.objective_id, self.draft.objective_revision) !=
                (self.objective.objective_id, self.objective.objective_revision) or
                any(p.application != self.application for row in self.requirements for p in row.candidates)):
            raise ValueError("invalid plan snapshot")

    @property
    def readiness(self): return "unassessed"

    @property
    def execution_authorized(self): return False


def snapshot_id(plan):
    """Content identifier for stale-choice detection, not authenticity proof."""
    if type(plan) is not ProposalPlan:
        raise ValueError("invalid plan snapshot")
    data = json.dumps(asdict(plan), sort_keys=True, ensure_ascii=True,
                      separators=(",", ":"), allow_nan=False).encode("ascii")
    return sha256(data).hexdigest()


def propose_plan(draft, application, objective, proposals, *, context_digest=None):
    if (type(draft) is not AssessmentDraft or type(application) is not ApplicationProfile or
            type(objective) is not ObjectivePlan):
        raise ValueError("invalid plan context")
    if (draft.objective_id, draft.objective_revision) != (objective.objective_id, objective.objective_revision):
        raise ValueError("objective mismatch")
    if type(proposals) not in (tuple, list) or len(proposals) > 1024:
        raise ValueError("bounded proposals required")
    requirements = {r.id: r for r in objective.requirements}
    grouped = {r.id: [] for r in objective.requirements}
    for proposal in proposals:
        if type(proposal) is not Proposal or proposal.application != application:
            raise ValueError("foreign application proposal")
        req = requirements.get(proposal.requirement_id)
        if req is None or (proposal.kind, proposal.resource_group) != (req.kind, req.resource_group):
            raise ValueError("requirement mismatch")
        if proposal in grouped[req.id]:
            raise ValueError("duplicate proposal")
        grouped[req.id].append(proposal)
        if len(grouped[req.id]) > 64:
            raise ValueError("too many candidates")
    rows = []
    for requirement in objective.requirements:
        candidates = tuple(grouped[requirement.id])
        rows.append(RequirementProposals(requirement, _availability(candidates), candidates))
    return ProposalPlan(draft, application, objective, tuple(rows), context_digest)


@dataclass(frozen=True, slots=True)
class Choice:
    snapshot_id: str
    requirement_id: str
    capability: str
    resource_ref: str

    def __post_init__(self):
        if type(self.snapshot_id) is not str or not re.fullmatch(r"[0-9a-f]{64}", self.snapshot_id):
            raise ValueError("invalid snapshot identifier")
        for value in (self.requirement_id, self.capability, self.resource_ref):
            _label(value)


@dataclass(frozen=True, slots=True)
class MappingDraft:
    """A provisional selection tied to the complete immutable proposal plan."""
    proposal_plan: ProposalPlan
    choices: tuple[Choice, ...]
    missing_requirements: tuple[str, ...]

    def __post_init__(self):
        if (type(self.choices) is not tuple or type(self.missing_requirements) is not tuple or
                self.missing_requirements != _selection_missing(self.proposal_plan, self.choices)):
            raise ValueError("invalid mapping draft")

    @property
    def readiness(self): return "unassessed"

    @property
    def execution_authorized(self): return False


def _selection_missing(plan, choices):
    if type(plan) is not ProposalPlan or type(choices) not in (list, tuple) or len(choices) > 1024:
        raise ValueError("invalid mapping selection")
    rows = {r.requirement.id: r for r in plan.requirements}
    expected_snapshot = snapshot_id(plan)
    groups = {}
    selected = {key: [] for key in rows}
    for choice in choices:
        if type(choice) is not Choice or choice.snapshot_id != expected_snapshot or choice.requirement_id not in rows:
            raise ValueError("unknown selection")
        row = rows[choice.requirement_id]
        if not any((p.capability, p.resource_ref) == (choice.capability, choice.resource_ref)
                   for p in row.candidates):
            raise ValueError("unproposed selection")
        if choice in selected[choice.requirement_id]:
            raise ValueError("duplicate selection")
        selected[choice.requirement_id].append(choice)
        if len(selected[choice.requirement_id]) > row.requirement.maximum:
            raise ValueError("too many selections")
        previous = groups.setdefault(row.requirement.resource_group, choice.resource_ref)
        if previous != choice.resource_ref:
            raise ValueError("resource mismatch")
    return tuple(row.requirement.id for row in plan.requirements
                 if len(selected[row.requirement.id]) < row.requirement.minimum)


def select_mappings(plan, choices):
    missing = _selection_missing(plan, choices)
    return MappingDraft(plan, tuple(choices), missing)
