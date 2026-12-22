"""Run-correlated classified metadata admission. Trusted producers, not a sandbox."""
from dataclasses import asdict
from .contracts import Evidence, EvidenceRecord, EvidenceOrigin, Profile
from .runtime import safe_label

def qualify(observations, ref, objective, profile, resources, structured):
    accepted, rejected, ids = [], {}, set()
    def reject(reason):
        rejected[reason] = rejected.get(reason, 0) + 1
    for index, item in enumerate(observations):
        e = item.observation if type(item) is EvidenceRecord else item
        if type(e) is not Evidence:
            reject("malformed")
            continue
        if not (e.visibility == Profile.BLACK_BOX or profile == Profile.WHITE_BOX or e.visibility == profile):
            continue  # never expose hidden evidence or even its count
        if objective is None or e.kind not in objective.required_evidence:
            continue
        if e.execution_id != ref.execution_id:
            reject("execution-mismatch")
            continue
        if structured:
            if (type(item) is not EvidenceRecord or not item.matches(ref, profile)
                or item.origin is not EvidenceOrigin.INDEPENDENT_READBACK
                or item.resource_id not in resources or item.event_id is not None
                or not safe_label(item.evidence_id.replace(":", "."))):
                reject("provenance-mismatch")
                continue
            producer_id, resource, sequence = item.evidence_id, item.resource_id, item.sequence
            origin = item.origin.value
        else:
            if type(item) is not Evidence:
                reject("malformed")
                continue
            producer_id, resource, sequence = None, next(iter(resources)), index
            origin = "trusted-legacy-readback"
        if not safe_label(e.kind) or not safe_label(e.source):
            reject("invalid-label")
            continue
        expected=objective.evidence_types.get(e.kind)
        if expected is not None and type(e.value).__name__!=expected:
            reject("type-mismatch")
            continue
        if (type(e.value) not in (bool,int,str) or
            (type(e.value) is int and e.value.bit_length()>63) or
            (type(e.value) is str and (len(e.value)>128 or
                 e.value not in objective.evidence_string_values.get(e.kind,())))):
            reject("unapproved-value")
            continue
        if producer_id is not None and producer_id in ids:
            reject("duplicate")
            continue
        ids.add(producer_id)
        accepted.append((e,dict(evidence_id=f"{ref.execution_id}:evidence:{index}",
            producer_id=producer_id, execution=asdict(ref), origin=origin,
            resource_id=resource, sequence=sequence, observation=asdict(e))))
    return tuple(e for e,_ in accepted), [r for _,r in accepted], rejected
