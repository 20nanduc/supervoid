"""Local metadata projection from an already authorized, completed native observation.

This module never invokes the graph, loads application code or accepts a claim
of evidence trust. The caller owns the provenance of both context and capture.
"""
import json
import re
from supervoid_engine.contracts import (ExecutionPhase, ExecutionRef, ExecutionStatus,
    Identity, Profile, RuntimeEvent, StructuredExecution)
from supervoid_engine.runtime import safe_label, validate_result

from ._mapping.contracts import _label, _release, _uuid4
from ._mapping.declaration_intake import MAX_BYTES
from ._mapping.input_name_suggestions import NameRule, RuleSet, _normalize
from ._mapping.native_tool_suggestions import suggest_native_tools
from ._mapping.observation_mapping import RunContext
from ._mapping.workflow_mapping import Choice, select_mappings, snapshot_id

_CONTEXT = {"run_id","execution_id","environment","workflow_fingerprint","configuration_fingerprint"}
_FIELDS = {"schema_version","application_id","release","context","snapshot_id","status","events"}
_LIMIT = 512


def _require(ok):
    if not ok:
        raise ValueError("invalid baseline or mapping scope")


def _fingerprint(value):
    _require(type(value) is str and re.fullmatch(r"[a-f0-9]{64}",value) is not None)


def _context(data):
    _require(type(data) is dict and set(data)==_CONTEXT)
    _label(data["environment"])
    _uuid4(data["run_id"])
    _uuid4(data["execution_id"])
    _require(data["run_id"]!=data["execution_id"])
    _fingerprint(data["workflow_fingerprint"])
    _fingerprint(data["configuration_fingerprint"])


def capture_baseline(observation, *, preflight_snapshot):
    """Project only event kinds and tool-start labels. Use non-sensitive labels.

    Accept the framework-neutral StructuredExecution produced by the passive
    adapter. The compact projection omits inputs, results, task IDs, node names,
    exceptions and native framework configuration. No files are written.
    """
    _fingerprint(preflight_snapshot)
    _require(type(observation) is StructuredExecution)
    ref = observation.execution
    _require(ref.phase is ExecutionPhase.BASELINE and len(observation.events)<=_LIMIT)
    validate_result(observation,ref)
    identity = ref.identity
    _label(identity.application_id)
    _release(identity.release)
    context = dict(run_id=ref.run_id,execution_id=ref.execution_id,environment=identity.environment,
                   workflow_fingerprint=identity.workflow_fingerprint,
                   configuration_fingerprint=identity.configuration_fingerprint)
    _context(context)
    events = []
    for index, event in enumerate(observation.events):
        _require(event.sequence==index and event.source=="native-observer" and event.visibility is Profile.GREY_BOX)
        events.append([event.kind,event.component_id if event.kind=="tool.started" else None])
    raw = json.dumps(dict(schema_version=1, application_id=identity.application_id,release=identity.release,
                          context=context,snapshot_id=preflight_snapshot,status=observation.status.value,
                          events=events),sort_keys=True,allow_nan=False,separators=(",",":")).encode("ascii")
    _require(len(raw)<=MAX_BYTES)
    return raw


def _read_observation(raw, expected, plan, expected_snapshot):
    from .preflight import _json_document
    _require(type(raw) is bytes and 1<=len(raw)<=MAX_BYTES)
    data = _json_document(raw)
    _context(expected)
    _require(type(data) is dict and set(data)==_FIELDS and type(data["schema_version"]) is int
             and data["schema_version"]==1 and data["context"]==expected
             and data["snapshot_id"]==expected_snapshot
             and (data["application_id"],data["release"])==(plan.application.application_id,plan.application.release)
             and type(data["events"]) is list and 1<=len(data["events"])<=_LIMIT)
    identity = Identity(data["application_id"],data["release"],expected["environment"],
                        expected["workflow_fingerprint"],expected["configuration_fingerprint"])
    ref = ExecutionRef(identity,expected["run_id"],expected["execution_id"],ExecutionPhase.BASELINE)
    events = []
    for index, row in enumerate(data["events"]):
        _require(type(row) is list and len(row)==2 and type(row[0]) is str)
        kind, name = row
        _require(name is None or (kind=="tool.started" and safe_label(name)))
        events.append(RuntimeEvent(ref,f"{ref.execution_id}:{index}",index,kind,"native-observer",
                                   component_id=name))
    native = StructuredExecution(ref,ExecutionStatus(data["status"]),tuple(events))
    validate_result(native,ref)
    return native


def _tool_gap(events):
    """Detect gaps visible without task identifiers. Balance cannot establish causality."""
    active = False
    pending = 0
    for event in events:
        if event.kind=="lifecycle.start":
            active = True
        elif event.kind=="lifecycle.end":
            active = False
        elif event.kind.startswith("tool."):
            if not active:
                return True
            pending += 1 if event.kind=="tool.started" else -1
            if pending < 0:
                return True
    return pending != 0


def baseline_review(raw, expected, plan, expected_snapshot, aliases):
    """Combine reviewed vocabulary and declared capability names, retaining disagreements."""
    native = _read_observation(raw,expected,plan,expected_snapshot)
    objective = plan.objective
    context = RunContext(plan.draft.project_id,plan.draft.assessment_id,expected["run_id"],
        expected["execution_id"],plan.application,objective.objective_id,objective.objective_revision,
        objective.plan_revision,snapshot_id(plan),expected["workflow_fingerprint"])
    # Keep the objective vocabulary bounded. Declarations are matched separately
    # so that a developer with many tools does not silently lose candidates.
    rules = RuleSet("review-v1","review-metadata",
                    tuple(NameRule(role,tuple(name.replace(" ","_") for name in sorted(names))) for role,names in sorted(aliases.items())))
    suggested = suggest_native_tools(plan,context,native,rules)
    by_name = {s.component:{s.requirement_id} for s in suggested.suggestions}
    by_name.update({s.component:set(s.requirement_ids) for s in suggested.ambiguous})
    candidates = {}
    for row in plan.requirements:
        if row.requirement.id=="request":
            continue
        for item in row.candidates:
            name = _normalize(item.capability)
            if name:
                candidates.setdefault(name,[]).append(dict(requirement=row.requirement.id,
                    capability=item.capability,resource_ref=item.resource_ref,source=item.source))
    matches = []
    for tool in suggested.inventory.tools:
        declared = candidates.get(_normalize(tool.component),[])
        inferred = by_name.get(tool.component,set())
        roles = sorted(inferred | {d["requirement"] for d in declared})
        matches.append(dict(component=tool.component,event_ids=list(tool.source_event_ids),
            inferred_roles=sorted(inferred),declarations=declared,roles=roles,verified=False))
    counts = {role:sum(role in t["roles"] for t in matches) for role in aliases}
    for entry in matches:
        ambiguous = (len(entry["declarations"])>1 or len(entry["roles"])>1
                     or any(counts.get(r,0)>1 for r in entry["roles"]))
        entry["action"] = ("resolve-ambiguity" if ambiguous else "review-binding" if entry["declarations"]
                           else "supply-declaration" if entry["roles"] else "unmatched")
    incomplete = (native.status is not ExecutionStatus.COMPLETE or suggested.inventory.source_truncated
                  or suggested.inventory.unnamed_starts>0 or _tool_gap(native.events)
                  or any(e.kind.endswith(".error") for e in native.events))
    return dict(context=expected,status=native.status.value,inventory_id=suggested.inventory.inventory_id,
        suggestion_id=suggested.suggestion_id,tools=matches,unnamed_starts=suggested.inventory.unnamed_starts,
        truncated=suggested.inventory.source_truncated,requires_observation_review=incomplete,
        provenance="caller-reported-passive-metadata",inventory_complete=False,independently_verified=False,
        execution_authorized=False,security_verdict=None)


def reviewed_choices(document, expected_snapshot, plan):
    """A human review selects declared proposals only. It never verifies their semantics."""
    _require(type(document) is dict and set(document)=={"schema_version","snapshot_id","selections"}
             and type(document["schema_version"]) is int and document["schema_version"]==1
             and document["snapshot_id"]==expected_snapshot and type(document["selections"]) is list
             and 1<=len(document["selections"])<=len(plan.requirements))
    rows = {row.requirement.id:row.candidates for row in plan.requirements}
    choices = []
    accepted = []
    for item in document["selections"]:
        _require(type(item) is dict and set(item)=={"requirement","capability","resource_ref","source"})
        requirement = _label(item["requirement"])
        _require(any((p.capability,p.resource_ref,p.source)==(item["capability"],item["resource_ref"],item["source"])
                     for p in rows.get(requirement,())))
        choices.append(Choice(snapshot_id(plan),requirement,item["capability"],item["resource_ref"]))
        accepted.append(dict(item))
    mapping = select_mappings(plan,choices)
    return dict(source_snapshot=expected_snapshot,selections=sorted(accepted,key=lambda x:x["requirement"]),
                missing=list(mapping.missing_requirements),provenance="caller-reviewed-declarations",
                verified=False,execution_authorized=False)
