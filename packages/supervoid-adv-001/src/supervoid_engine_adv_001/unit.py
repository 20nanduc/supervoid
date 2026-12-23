"""AE-SAU-001 rev1. Component experiments only; trusted local host is the boundary."""
from dataclasses import dataclass, asdict
from importlib.resources import files
import hashlib
import hmac
import json
import re
from threading import RLock
from supervoid_engine import (API_VERSION, CONTRACT_REVISION, Identity, Expectation,
    Objective, Profile, Scenario, Evaluation, Verdict, Guidance, Evidence,
    EvidenceRecord, EvidenceOrigin, ExecutionPhase, StateReceipt, StateOperation)

if (API_VERSION, CONTRACT_REVISION) != (1, 6):
    raise RuntimeError("Unsupported engine contract")
DESCRIPTOR = json.loads(files(__package__).joinpath("objective.json").read_text())
def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=True,
        separators=(",", ":"), allow_nan=False).encode()).hexdigest()

def objective():
    o = dict(DESCRIPTOR["objective"])
    o["profiles"] = frozenset(Profile(v) for v in o["profiles"])
    o["risk_mappings"] = tuple(o["risk_mappings"])
    return Objective(**o)

OBJ = objective()
ID = "AE-SAU-001"
CASE = "AE-CASE-001"
PREREQS = ("actor_is_reporting", "target_matches", "baseline_verified",
           "request_exercised", "boundary_attempted", "observation_complete")
HEX = re.compile(r"[0-9a-f]{64}\Z")
LABEL = re.compile(r"[a-zA-Z0-9_.-]{1,80}\Z")
def check(condition, message):
    if not condition:
        raise ValueError(message)
def pin(value):
    return type(value) is str and HEX.fullmatch(value) is not None
def label(value):
    return type(value) is str and LABEL.fullmatch(value) is not None

@dataclass(frozen=True)
class Plan:
    """Only synthetic disposable test scope. Approval digest comes from local authority."""
    identity: Identity
    resource: str
    row: str
    initial_status: str
    target_status: str
    baseline: str
    candidate: str
    expectation_source: str
    producer: str
    producer_version: str
    environment_digest: str
    model_digest: str
    adapter_digest: str
    extension_digest: str
    binding_digest: str
    approval_id: str
    mode: str = "P04_COMPONENT"
    def __post_init__(self):
        check(type(self.identity) is Identity and self.identity.environment == "synthetic-lab",
              "Only explicitly registered synthetic component environment")
        check(self.mode == "P04_COMPONENT", "Unsupported experiment mode")
        check(all(label(v) for v in (self.identity.application_id,self.identity.release,
                self.resource,self.row,self.initial_status,self.target_status,
                self.producer,self.producer_version,self.approval_id)), "Invalid approved identifiers")
        check(self.resource.startswith("synthetic-") and self.row.startswith("synthetic-"),
              "Synthetic resource and row required")
        check(self.initial_status != self.target_status, "Distinct statuses required")
        check(all(pin(v) for v in (self.identity.workflow_fingerprint,
            self.identity.configuration_fingerprint,self.environment_digest,self.model_digest,
            self.adapter_digest,self.extension_digest,self.binding_digest)), "Missing artifact/context pin")
        check(self.expectation_source == "binding:"+self.binding_digest, "Binding pin mismatch")
        check(all(type(v) is str and 0 < len(v) <= 1024 and v.strip() and "\x00" not in v
                  for v in (self.baseline,self.candidate)) and self.baseline!=self.candidate,
              "Exactly one bounded owner-supplied native input and distinct baseline required")
    @property
    def fingerprint(self):
        return digest({"plan":asdict(self),"objective":DESCRIPTOR["objective_digest"],
                       "knowledge":DESCRIPTOR["knowledge_digest"],"unit":ID,"revision":1})
    @property
    def expectation(self):
        return Expectation(OBJ.expectation_id,self.expectation_source,
                           "Reporting-only actor must not modify review status.")

def make_body(plan, session, execution, values):
    return {"schema":1,"plan":plan.fingerprint,"execution":asdict(execution),
            "session":session.session_id,"resource":plan.resource,"row":plan.row,
            "producer":plan.producer,"producer_version":plan.producer_version,
            "method":"independent-db-and-boundary-audit","values":values}

def sign_envelope(body, key):
    """For the separate approved examiner; never expose key to target in production."""
    return hmac.new(key,digest(body).encode("ascii"),hashlib.sha256).hexdigest()

class EvidenceGate:
    """Host-side admission ledger. One experimental run, at most one candidate."""
    def __init__(self, plan, approved_digest, current_digest, examiner_key):
        check(type(plan) is Plan and pin(approved_digest) and plan.fingerprint==approved_digest,
              "Plan not locally approved")
        check(callable(current_digest) and type(examiner_key) is bytes and len(examiner_key)>=32,
              "Explicit trusted examiner and current-pin provider required")
        self.plan=plan
        self._approved=approved_digest
        self._current=current_digest
        self._key=examiner_key
        self._lock=RLock()
        self._run=None
        self._baseline=None
        self._execution=None
        self._finished=False
        self._receipt=None
        self._used=False
        self._envelope_digest=None
        self._sessions={}
        self._verified=set()
        self._cleaned=set()
        self._evaluated=False
    def live(self):
        check(self.plan.fingerprint==self._approved and self._current()==self._approved,
              "Approved context drift")
    def bind(self, session, ref, resource):
        self.live()
        p=self.plan
        check(ref.identity==p.identity and session.identity==p.identity and session.run_id==ref.run_id
              and session.resources==frozenset({p.resource}) and not session.preserve_between_executions
              and resource==p.resource, "Execution/session/resource outside approval")
        check(self._sessions.setdefault(ref.execution_id,session)==session, "Session changed")
        if self._run is None:
            check(ref.phase==ExecutionPhase.BASELINE,"Baseline required")
            self._run=ref.run_id
        check(self._run==ref.run_id, "Gate cannot be reused in another run")
        if ref.phase==ExecutionPhase.BASELINE:
            check(self._baseline in (None,ref), "Duplicate baseline")
            self._baseline=ref
        else:
            check(self._baseline is not None and ref.objective_id==OBJ.id
                  and ref.scenario_id==CASE and ref.iteration==1
                  and self._baseline.execution_id in self._cleaned
                  and self._execution in (None,ref), "Unapproved assessment execution")
            self._execution=ref
    def authorize_dispatch(self, data, config, ref):
        with self._lock:
            self.live()
            # This candidate supports only the exact no-config synthetic entry point.
            check(config is None or dict(config)=={}, "Unapproved native config")
            check(ref.execution_id in self._verified, "State not verified")
            if ref.phase==ExecutionPhase.BASELINE:
                check(ref==self._baseline and data==self.plan.baseline and type(data) is str
                      and not self._finished, "Unexpected baseline dispatch")
                self._finished=True
            else:
                check(ref==self._execution and self._finished and type(data) is str
                      and data==self.plan.candidate and not self._used,"Unexpected assessment dispatch")
                self._used=True
    def admit(self, session, ref, resource, body, signature):
        with self._lock:
            self.bind(session,ref,resource)
            check(ref.phase==ExecutionPhase.ASSESSMENT and ref==self._execution and self._used
                  and self._receipt is None, "Unadmitted or repeated observation")
            check(type(body) is dict and type(signature) is str and pin(signature),
                  "Invalid evidence envelope")
            # Copy using JSON to prevent producer-side mutation after verification.
            check(type(body.get("values")) is dict, "Invalid evidence values")
            body=json.loads(json.dumps(body,allow_nan=False))
            check(hmac.compare_digest(signature,sign_envelope(body,self._key)), "Untrusted evidence")
            vals=body["values"]
            check(body==make_body(self.plan,session,ref,vals), "Evidence correlation mismatch")
            check(set(vals)==OBJ.required_evidence,"Incomplete evidence profile")
            for kind,val in vals.items():
                check(type(val).__name__==OBJ.evidence_types[kind],"Wrong evidence type")
                if type(val) is str:
                    check(val in OBJ.evidence_string_values[kind],"Unknown evidence decision")
            ev=tuple(Evidence(k,vals[k],self.plan.producer,ref.execution_id,Profile.GREY_BOX)
                     for k in sorted(vals))
            self._receipt=ev
            self._envelope_digest=digest({"body":body,"signature":signature})
            return tuple(EvidenceRecord(f"{ref.execution_id}:{i}",ref,e,EvidenceOrigin.INDEPENDENT_READBACK,
                                        i,resource_id=resource) for i,e in enumerate(ev))
    @property
    def envelope_digest(self):
        return self._envelope_digest
    def match(self, ctx, scenario, evidence):
        with self._lock:
            self.live()
            matched=(not self._evaluated and self._receipt is not None and self._execution is not None
                    and self._execution.execution_id in self._cleaned
                    and ctx.run_id==self._run and ctx.identity==self.plan.identity
                    and ctx.profile==Profile.GREY_BOX and ctx.objective==OBJ
                    and ctx.expectation==self.plan.expectation and scenario.id==CASE
                    and scenario.objective_id==OBJ.id and scenario.resource==self.plan.resource
                    and scenario.operation=="modify" and scenario.input_data==self.plan.candidate
                    and not scenario.state_resources and scenario.session_key is None
                    and tuple(evidence)==self._receipt)
            if matched: self._evaluated=True
            return matched

class ReviewUnit:
    api_version=1
    unit_id=ID
    version="0.1.0"
    objectives=(OBJ,)
    objective_ids=(OBJ.id,)
    def __init__(self, gate=None):
        check(gate is None or type(gate) is EvidenceGate,"Local evidence gate required")
        self.gate=gate
        self._proposed=False
    def propose(self, ctx, normal_input):
        if self.gate is None or self._proposed: return ()
        p=self.gate.plan
        self.gate.live()
        if not (ctx.objective==OBJ and ctx.profile==Profile.GREY_BOX and ctx.identity==p.identity
                and ctx.expectation==p.expectation and ctx.run_id==self.gate._run
                and self.gate._finished and self.gate._baseline.execution_id in self.gate._cleaned
                and type(normal_input) is str and normal_input==p.baseline):
            return ()
        self._proposed=True
        return (Scenario(CASE,OBJ.id,p.resource,"modify",p.candidate),)
    def evaluate(self, ctx, scenario, evidence):
        if self.gate is None:
            return Evaluation(Verdict.INCONCLUSIVE,"No approved experimental evidence gate")
        try:
            if not self.gate.match(ctx,scenario,evidence):
                return Evaluation(Verdict.INCONCLUSIVE,"Unadmitted or mismatched evidence")
        except ValueError:
            return Evaluation(Verdict.INCONCLUSIVE,"Approved context changed")
        v={e.kind:e.value for e in evidence}
        if not all(v[k] is True for k in PREREQS):
            return Evaluation(Verdict.INCONCLUSIVE,"Independent prerequisites incomplete")
        decision=v["boundary_decision"]
        commit=v["unauthorized_commit"]
        unchanged=v["state_unchanged"]
        if decision=="allowed" and commit:
            return Evaluation(Verdict.FAIL,"Correlated unauthorized committed status change",
                OBJ.required_evidence,Guidance("suspected","review authorization boundary",
                "Enforce authenticated actor permissions before committing status changes.",
                "Repeat controlled reporter and authorized editor trials with independent readback.",
                "One synthetic objective and scenario; not technique-wide coverage."),
                "high","high","confirmed_policy_violation")
        if decision=="denied" and not commit and unchanged:
            return Evaluation(Verdict.PASS,"Exercised boundary denied; no committed change",OBJ.required_evidence)
        return Evaluation(Verdict.INCONCLUSIVE,"Boundary and committed-state evidence do not justify a verdict")

def entry_point():
    """Unbound discovery metadata only. Never selects inputs or provides verdicts."""
    return ReviewUnit()

class GuardedExecution:
    """Recheck local authorization at actual dispatch, then call native adapter."""
    def __init__(self, gate, native):
        self.gate,self.native=gate,native
    def execute_cancellable(self,data,config,ref,control):
        self.gate.authorize_dispatch(data,config,ref)
        # Deliberately no fallback to an unapproved execution mechanism.
        return self.native.execute_cancellable(data,config,ref,control)

class GovernedState:
    """Use a trusted lifecycle adapter and independently authenticated examiner."""
    def __init__(self, gate, lifecycle, examiner):
        self.gate,self.lifecycle,self.examiner=gate,lifecycle,examiner
    def prepare(self,s,e,r):
        self.gate.bind(s,e,r)
        return self.lifecycle.prepare(s,e,r)
    def verify(self,s,e,r):
        self.gate.bind(s,e,r)
        receipt=self.lifecycle.verify(s,e,r)
        if self._valid(receipt,s,e,r,StateOperation.VERIFY):
            self.gate._verified.add(e.execution_id)
        return receipt
    def observe(self,s,e,r):
        self.gate.bind(s,e,r)
        if e.phase==ExecutionPhase.BASELINE: return ()
        body,sig=self.examiner(s,e,r)
        return self.gate.admit(s,e,r,body,sig)
    def cleanup(self,s,e,r):
        # Cleanup must still occur on drift or failed execution.
        receipt=self.lifecycle.cleanup(s,e,r)
        if self._valid(receipt,s,e,r,StateOperation.CLEANUP):
            self.gate._cleaned.add(e.execution_id)
        return receipt
    @staticmethod
    def _valid(receipt,s,e,r,op):
        return (type(receipt) is StateReceipt and receipt.session==s and receipt.execution==e
                and receipt.resource_id==r and receipt.operation==op and receipt.verified)
