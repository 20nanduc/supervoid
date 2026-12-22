"""Typed, read-only B2/B3 fixture joins. Never issue verified native receipts.

B3 remains sole evaluator; this library only projects an independently supplied
expected scope onto its exact canonical report. Pins establish integrity, not
authentication or execution authority.
"""
from dataclasses import dataclass, asdict
from hashlib import sha256
from supervoid_engine import Identity, ExecutionRef, ExecutionPhase, StateSession, Profile
from supervoid_engine_runtime_offline import canonical, parse, require, sha, uid
from supervoid_engine_runtime_offline.records import inspect_record
from supervoid_engine_evidence_offline import reconcile_fixture, verify_report

MODE = "SYNTHETIC_FIXTURE_ONLY"
OBJ = "AE-OBJ-001"
CASE = "AE-CASE-001"

def label(v):
    require(type(v) is str and 1 <= len(v) <= 80 and
            all(c.isascii() and (c.isalnum() or c in "._-") for c in v), "SCOPE_LABEL")
    return v

def ref_dict(e):
    return {**asdict(e), "phase": e.phase.value}

def identity_check(i):
    require(type(i) is Identity, "SCOPE_IDENTITY")
    for s in (i.application_id, i.release, i.environment): label(s)
    sha(i.workflow_fingerprint); sha(i.configuration_fingerprint)

@dataclass(frozen=True)
class PhaseScope:
    execution: ExecutionRef
    session: StateSession
    resource_id: str
    physical_digest: str
    def __post_init__(self):
        require(type(self.execution) is ExecutionRef and type(self.session) is StateSession,
                "TYPED_PHASE_SCOPE")
        e,s=self.execution,self.session
        identity_check(e.identity)
        uid(e.run_id); uid(e.execution_id); uid(s.session_id)
        require(e.phase in (ExecutionPhase.BASELINE, ExecutionPhase.ASSESSMENT)
                and (e.phase is ExecutionPhase.BASELINE or
                     (e.objective_id,e.scenario_id,e.iteration)==(OBJ,CASE,1)), "SCOPE_PHASE")
        label(self.resource_id); sha(self.physical_digest)
        require(s.identity==e.identity and s.run_id==e.run_id and
                s.resources==frozenset({self.resource_id}) and
                s.preserve_between_executions is False, "SCOPE_SESSION")

@dataclass(frozen=True)
class FixtureReviewScope:
    fixture_sha256: str
    request_digest: str
    policy_digest: str
    binding_source: str
    identity: Identity
    run_id: str
    resource_id: str
    examiner_id: str
    actor_id: str
    row_id: str
    phases: tuple[PhaseScope,...]
    def __post_init__(self):
        for p in (self.fixture_sha256,self.request_digest,self.policy_digest): sha(p)
        identity_check(self.identity); uid(self.run_id)
        for name in (self.resource_id,self.examiner_id,self.actor_id,self.row_id): label(name)
        require(type(self.binding_source) is str,"SCOPE_BINDING")
        parts=self.binding_source.split(":")
        require(len(parts)==4 and parts[0]=="binding","SCOPE_BINDING")
        label(parts[1]); sha(parts[-1])
        rev=parts[2]
        require(rev.isascii() and rev.isdigit() and 1<=len(rev)<=16 and
                rev[0]!="0","SCOPE_BINDING")
        require(type(self.phases) is tuple and 0<=len(self.phases)<=2 and
                all(type(p) is PhaseScope for p in self.phases),"TYPED_PHASES")
        require(all(p.execution.identity==self.identity and p.execution.run_id==self.run_id
                    and p.resource_id==self.resource_id for p in self.phases),"SCOPE_RUN")
        for values in ([p.execution.execution_id for p in self.phases],
                       [p.execution.phase for p in self.phases],
                       [p.session.session_id for p in self.phases],
                       [p.physical_digest for p in self.phases]):
            require(len(set(values))==len(values),"DUPLICATE_PHASE_SCOPE")
        if any(p.execution.phase is ExecutionPhase.ASSESSMENT for p in self.phases):
            require(any(p.execution.phase is ExecutionPhase.BASELINE for p in self.phases),
                    "BASELINE_SCOPE_REQUIRED")

@dataclass(frozen=True)
class ReviewResult:
    # Original B3 bytes, not a newly authored verdict.
    canonical_report: bytes
    # Separate projection: static recovery states, deliberately not StateReceipt.
    lifecycle_projection: bytes

def review_fixture(raw, *, expected_scope, existing_report=None):
    require(type(expected_scope) is FixtureReviewScope,"EXTERNAL_SCOPE_REQUIRED")
    s=expected_scope
    # Validate exact raw fixture pin, parent record semantics, facts, and canonical verdict.
    report=reconcile_fixture(raw,expected_sha256=s.fixture_sha256)
    require(report["mode"]==MODE and report["presentation_profile"]==Profile.GREY_BOX.value,
            "FIXTURE_GREY_BOX_ONLY")
    require(all(report[k] is False for k in ("native_execution_authorized",
        "containment_qualified","actual_target_execution_authorized","actual_target_qualified",
        "official_support")) and report["security_verdict"] is None,"NATIVE_HOLD")
    original=canonical(report)
    if existing_report is not None:
        verify_report(existing_report,raw,expected_sha256=s.fixture_sha256)
    require(report["identity"]==asdict(s.identity) and report["run_id"]==s.run_id
            and report["request_digest"]==s.request_digest and report["policy_digest"]==s.policy_digest
            and report["binding"]["source"]==s.binding_source and report["objective_id"]==OBJ,
            "REPORT_SCOPE")
    envelope=parse(raw)
    require(envelope["expected_actor_id"]==s.actor_id and envelope["expected_row_id"]==s.row_id,
            "ACTOR_ROW_SCOPE")
    records=[inspect_record(v.encode("utf-8")) for v in envelope["records"]]
    def one(kind):
        rs=[r for r in records if r["record_type"]==kind]
        require(len(rs)==1,"RECORD_SCOPE")
        return rs[0]
    manifest=one("runtime_manifest"); q=one("execution_request")
    require(manifest["examiner_id"]==s.examiner_id and q["logical_resource_id"]==s.resource_id,
            "RESOURCE_EXAMINER_SCOPE")
    expected={p.physical_digest:p for p in s.phases}
    physical={p["record_digest"]:p for p in records if p["record_type"]=="physical_resource_manifest"}
    require(set(physical)==set(expected),"PHASE_SET_SCOPE")
    recovery={r["physical_resource_digest"]:r for r in records if r["record_type"]=="recovery_receipt"}
    phases=[]
    def check(p,r,resource_key="resource_id"):
        require(r["execution_ref"]==ref_dict(p.execution) and r["session_id"]==p.session.session_id
                and r[resource_key]==p.resource_id,"PHASE_CORRELATION")
    for h,p in expected.items():
        r=physical[h]; check(p,r,"logical_resource_id")
        require(r["examiner_id"]==s.examiner_id,"EXAMINER_SCOPE")
        rec=recovery.get(h)
        phases.append({"execution_id":p.execution.execution_id,"phase":p.execution.phase.value,
                       "session_id":p.session.session_id,"resource_id":p.resource_id,
                       "physical_resource_digest":h,"fixture_recovery":rec["state"] if rec else "unknown",
                       "fixture_recovery_digest":rec["record_digest"] if rec else None})
    for ref in report["evidence_refs"]:
        h=ref["physical_resource_digest"]
        require(h in expected,"EVIDENCE_SCOPE")
        check(expected[h],ref)
        require(ref["producer_id"]==s.examiner_id and ref["origin"]=="independent-readback",
                "EVIDENCE_EXAMINER_SCOPE")
    lifecycle=canonical({"schema_version":1,"mode":MODE,
        "fixture_sha256":s.fixture_sha256,"canonical_report_sha256":sha256(original).hexdigest(),
        "run_id":s.run_id,"phases":sorted(phases,key=lambda p:p["phase"],reverse=True),
        "native_state_verified":False,"native_execution_authorized":False,"security_verdict":None})
    return ReviewResult(original,lifecycle)
