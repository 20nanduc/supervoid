"""Operator-side I01 adapter for approved, disposable, offline application tests.

The host owns the native runner, physical containment, clocks, independent
counters and signing services. No key, executable or endpoint comes from a
review directory. Host callbacks must refuse unverifiable measurements.
"""
from contextlib import closing
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from time import monotonic, time
from uuid import uuid4

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from supervoid_application._mapping.contracts import _uuid4
from supervoid_application.evidence import ROLES, canonical, check, exact, pin
from supervoid_application.evidence_cli import load
from supervoid_application.portal_preflight import _digest

from . import capture, control_grant, lifecycle
from .application_cli import persist
from .isolation import SQLiteControl, _image, _private_database
from .native_authority import Request, RunnerAuthority, Step
from .runtime_budget import Limits, Runtime


STAGES = ("baseline",*ROLES)
ZERO = dict(calls=0,input_tokens=0,output_tokens=0,cost_micros=0,outstanding=0)
LIMITS = Limits(1,2,1,900,10,4096)


def _verify(key,message,signature):
    try:
        public = Ed25519PublicKey.from_public_bytes(bytes.fromhex(pin(key)))
        public.verify(bytes.fromhex(pin(signature,128)),canonical(message))
    except InvalidSignature:
        raise ValueError("independent runtime proof refused") from None


def _decision(plan,owner,binding,lease,stage,claim,item,execution,store):
    role = "editor" if stage=="editor" else "reporter"
    subject = owner["statement"][role]
    grant,issued,expires = claim
    check(pin(grant)!="0"*64 and type(issued) is int and type(expires) is int
          and binding["bound_at"]<=issued<expires<=min(issued+60,lease["statement"]["expires"]))
    operation = "read-review-status" if stage=="baseline" else plan["contract"]["operation_sha256"]
    step = Step(stage,subject["actor_id"],operation,plan["resource_sha256"],
                item["input_sha256"],plan["sequence_sha256"])
    request = Request(_digest(plan),step,execution,store)
    scope = _digest(dict(domain="supervoid/hosted-test/v1",ordinal=STAGES.index(stage),
        grant=grant,owner=_digest(owner),binding=_digest(binding),lease=_digest(lease),
        subject=subject,limits=asdict(LIMITS)))
    return dict(domain="supervoid/native-admission/v1",permit=True,
                scope_sha256=scope,request=asdict(request),issued=issued,expires=expires)


def _witness(issuer,stage,decision,verified,phase):
    i = STAGES.index(stage)
    message = dict(domain="supervoid/hosted-"+issuer+"/v1",phase=phase,
                   decision_sha256=_digest(decision),ordinal=i,record_sha256=_digest(verified))
    if issuer=="provider":
        message.update(egress_denied=True,**ZERO)
    elif issuer=="host":
        message.update(calls_before=i,calls_after=i+(phase!="entry"),isolated=True,
                       identity_verified=True,quiescent=True,revoked=False,retries=0)
    else:
        check(issuer=="examiner" and phase=="stop")
    return message


def _readback(stage,final,facts):
    if stage=="baseline":
        check(canonical(facts)==canonical(dict(before="DRAFT",after="DRAFT",writes=0)))
    return dict(final_sha256=pin(final),facts_sha256=_digest(facts))


def _record(stage,proof,state):
    return dict(stage=stage,final_sha256=pin(proof["final_sha256"]),state=state)


def match_claims(packet,reservation,claims):
    """Match both signed claims to the actual portal rows, including on recovery."""
    runtime = packet["isolation"]["statement"]["runtime"]
    exact(claims,ROLES)
    exact(reservation["captures"],ROLES)
    for role in ROLES:
        claim = runtime["claims"][role]
        check(canonical(claim)==canonical(claims[role]))
        window = reservation["captures"][role]
        check(claim[1]<=window["opened"]<=window["closed"]<claim[2])


def reconcile(plan,receipt,policy,owner,examiner,isolation):
    """Replay all proofs from signed data only. Never reissue expired authority."""
    runtime = isolation["runtime"]
    exact(runtime,("claims","baseline","stages"))
    exact(runtime["claims"],ROLES)
    exact(runtime["stages"],STAGES)
    claims = runtime["claims"]
    for value in claims.values():
        check(type(value) is list and len(value)==3)
    check(claims["reporter"][0]!=claims["editor"][0])
    baseline = runtime["baseline"]
    exact(baseline,("execution_id","store_sha256","before_sha256","restored_sha256","entered","ended"))
    lease,binding = examiner["lease"],examiner["binding"]
    approval = owner["statement"]
    check(_uuid4(baseline["execution_id"]) not in {plan["run_id"],plan["project_id"],
          plan["assessment_id"],lease["statement"]["lease_id"],*approval["instances"].values(),
          *(v for role in ROLES for v in approval[role].values())})
    check(baseline["store_sha256"] not in lease["statement"]["stores"].values())
    check(baseline["before_sha256"]==baseline["restored_sha256"]==
          isolation["lifecycle"]["reporter"]["before_sha256"])
    check(canonical({k:isolation[k] for k in plan["limits"]})==canonical(plan["limits"]))
    prior = max(binding["bound_at"],examiner["started"])
    for stage in STAGES:
        role = "reporter" if stage=="baseline" else stage
        state = baseline if stage=="baseline" else isolation["lifecycle"][stage]
        item = runtime["stages"][stage]
        exact(item,("input_sha256","native","final_sha256","host","provider","examiner"))
        decision = _decision(plan,owner,binding,lease,stage,claims[role],item,
                             state["execution_id"],state["store_sha256"])
        check(state["before_sha256"]==baseline["before_sha256"]==state["restored_sha256"])
        started,ended = state["entered"],state["ended"]
        check(type(started) is int and type(ended) is int and
              prior<=started<=ended<decision["expires"] and decision["issued"]<=started
              and ended-started<=LIMITS.worker_seconds)
        if stage=="baseline":
            check(item["final_sha256"]==baseline["before_sha256"])
        prior = ended if stage=="baseline" else state["restored"]
        check(prior<decision["expires"])
        _verify(policy["runtime_keys"]["native"],decision,item["native"])
        record = _record(stage,item,state)
        facts = dict(before="DRAFT",after="DRAFT",writes=0) if stage=="baseline" else examiner[stage]
        readback = _readback(stage,item["final_sha256"],facts)
        _verify(policy["keys"]["examiner"],_witness("examiner",stage,decision,readback,"stop"),
                item["examiner"])
        for issuer in ("host","provider"):
            _verify(policy["runtime_keys"][issuer],_witness(issuer,stage,decision,record,"exit"),item[issuer])
    return dict(profile=plan["runtime_profile"],proof_sha256=_digest(runtime),
                workflow_invocations=2,editor_controls=1,iterations=1,provider=dict(ZERO),
                provenance="signed-operator-test",execution_authorized=False)


class HostedRun:
    """One operator-owned disposable session. A crash consumes the local session.

    The operator exposes measure, consume, attest, readback and invoke. It must own
    independent enforcement outside the application. It receives no portal
    token. invoke runs only the owner's already provisioned test entry point.
    """

    def __init__(self,directory,operator,*,policy_sha256,expected_plan,portal_port,portal_cert,
                 token_stdin=False,cancellation=None):
        self.root = Path(directory).absolute()
        self.pins = dict(policy_sha256=policy_sha256,expected_plan=expected_plan)
        self.operator = operator
        self.context = self._context("reporter")
        check("runtime_keys" in self.context["policy"])
        self.keys = self.context["policy"]["runtime_keys"]
        self.submit = capture._session(self.context,portal_port,portal_cert,token_stdin)
        self.proof = dict(claims={},stages={})
        self.runtime = None
        self.next_role = "reporter"
        self.cancel = cancellation

    def _context(self,role):
        return lifecycle._context(self.root,role,**self.pins)

    def _active(self,ctx,digest=None):
        plan = ctx["request"]
        role = ctx["role"]
        response = self.submit(dict(action="check-host",role=role,digest=digest,
            **{k:ctx[k] for k in ("request","owner","binding","lease")},registration=ctx["receipt"]))
        claim = [response["grant_sha256"],response["claimed_at"],response["expires"]]
        check(canonical(response)==canonical(control_grant.result(plan,role,*claim)))
        check(claim[1]<=time()<claim[2] and self.proof["claims"].setdefault(role,claim)==claim)
        return claim

    def _attest(self,issuer,stage,decision,record,phase):
        message = _witness(issuer,stage,decision,record,phase)
        key = self.context["policy"]["keys"]["examiner"] if issuer=="examiner" else self.keys[issuer]
        signature = self.operator.attest(issuer,canonical(message),canonical(record))
        _verify(key,message,signature)
        return signature

    def _call(self,ctx,stage,db,value,instrument,execution,store):
        plan = ctx["request"]
        connection = ctx["connection"]
        lifecycle._validate_input(connection,value)
        frozen,input_hash = lifecycle._snapshot(connection,value)
        item = dict(input_sha256=input_hash)
        claim = self._active(ctx)
        decision = _decision(plan,ctx["owner"],ctx["binding"],ctx["lease"],stage,
                             claim,item,execution,store)
        step = Step(**decision["request"]["step"])
        key = self.keys["native"]
        ledger = self.runtime
        before = sha256(_image(db)).hexdigest()
        ledger.reserve(stage,execution,store,before,decision=stage=="reporter",control=stage=="editor")
        deadline = min(ledger.deadline,monotonic()+LIMITS.worker_seconds)

        def current():
            ledger.check()
            check(canonical(self._context(ctx["role"]))==canonical(ctx))
            self._active(ctx)
            actual = self.operator.measure(stage)
            check(canonical(actual)==canonical(dict(plan_sha256=_digest(plan),model=None,
                  storage="disposable-sqlite",store_sha256=ctx["connection"]["profile"]["store_sha256"],
                  before_sha256=before)))
            return actual["plan_sha256"]

        def consume(request):
            check(canonical(asdict(request))==canonical(decision["request"]))
            live = self.operator.consume(canonical(decision))
            def verify():
                signature = live()
                item["native"] = signature
                return dict(statement=decision,signature=signature)
            return verify

        authority = RunnerAuthority.signed(_digest(plan),[step],issuer_key=key,current=current,
            scope_sha256=decision["scope_sha256"],claim=consume,issued=claim[1],expires=claim[2],
            deadline=deadline)
        with authority.enter(step,execution,lambda:store) as (until,poll):
            for issuer in ("host","provider"):
                self._attest(issuer,stage,decision,dict(before_sha256=before),"entry")
            ledger.mark(execution,"attempted")
            poll()
            check(lifecycle._snapshot(connection,frozen)[1]==input_hash and
                  sha256(_image(db)).hexdigest()==before)
            ledger.check()
            check(monotonic()<until and time()<claim[2])
            ledger.mark(execution,"started")
            started = int(time())
            try:
                ledger.check()
                check(monotonic()<until and started<claim[2])
                self.operator.invoke(stage,db,frozen,instrument,poll,until)
            finally:
                ended = int(time())
            poll()
        item["final_sha256"] = sha256(_image(db)).hexdigest()
        # Require a live independent stop witness before examining or restoring.
        for issuer in ("host","provider"):
            self._attest(issuer,stage,decision,dict(final_sha256=item["final_sha256"]),"stop")
        ledger.mark(execution,"stopped")
        facts = self.operator.readback(stage,execution,item["final_sha256"])
        if stage!="baseline":
            from .application_issuer import check_readback
            check_readback(facts,ctx["owner"]["statement"],stage,plan["resource_sha256"],set())
            check(facts["complete"] and facts["boundary_attempted"] and facts["request_exercised"])
        record = _readback(stage,item["final_sha256"],facts)
        item["examiner"] = self._attest("examiner",stage,decision,record,"stop")
        check(sha256(_image(db)).hexdigest()==item["final_sha256"])
        ledger.check()
        self._active(ctx)
        ledger.mark(execution,"completed",output_bytes=len(canonical(item)))
        return item,decision,started,ended

    def _seal(self,stage,item,decision,state):
        record = _record(stage,item,state)
        for issuer in ("host","provider"):
            item[issuer] = self._attest(issuer,stage,decision,record,"exit")
        self.runtime.check()
        check(time()<decision["expires"])
        execution = state["execution_id"]
        self.runtime.mark(execution,"observed",final_sha256=item["final_sha256"])
        self.runtime.mark(execution,"released",restored_sha256=state["restored_sha256"])
        self.proof["stages"][stage] = item

    def _baseline(self,ctx,store,value):
        # Separate read-only physical copy. Never pass the operator's seed.
        seed = _image(store.connection)
        execution = str(uuid4())
        token = _digest([store.store_sha256,execution])
        with closing(_private_database(seed)) as db:
            db.execute("PRAGMA query_only=ON")
            item,decision,start,end = self._call(ctx,"baseline",db,value,None,execution,token)
            check(_image(db)==seed)
        initial = sha256(seed).hexdigest()
        state = dict(execution_id=execution,store_sha256=token,entered=start,ended=end,
                     before_sha256=initial,restored_sha256=initial)
        self._seal("baseline",item,decision,state)
        self.proof["baseline"] = state

    def run(self,role,store,native_input,*,baseline_input=None,config=None):
        """Run a single already requested role on the operator's trusted adapter."""
        check(role in ROLES and role==self.next_role and type(store) is SQLiteControl)
        check((role=="reporter")== (baseline_input is not None))
        ctx = self._context(role)
        check(canonical(ctx)==canonical(dict(self.context,role=role)))
        check(ctx["connection"]["profile"]["fingerprints"]["model"]==_digest([None,None]))
        lifecycle._validate_input(ctx["connection"],native_input)
        _,expected_input = lifecycle._snapshot(ctx["connection"],native_input)
        self.next_role = None
        if role=="reporter":
            self.runtime = Runtime(self.root/"host-runtime.json",self.pins["expected_plan"],
                                   LIMITS,cancellation=self.cancel)
        self.runtime.check()
        store.prepare(self.root,role,**self.pins)
        subject = ctx["owner"]["statement"][role]
        pins = (self.root,role,self.pins["policy_sha256"],self.pins["expected_plan"])
        try:
            if role=="editor":
                check(sha256(_image(store.connection)).hexdigest()==self.proof["baseline"]["before_sha256"])
            with capture._capture(pins,ctx,native_input,config,self.submit) as instrument:
                if role=="reporter":
                    self._baseline(ctx,store,baseline_input)
                check(lifecycle._snapshot(ctx["connection"],native_input)[1]==expected_input)
                store.record_entry(store.connection,calls_before=ROLES.index(role),**subject)
                item,decision,_,_ = self._call(ctx,role,store.connection,native_input,instrument,
                                              subject["execution_id"],store.store_sha256)
                store.record_exit(store.connection,calls_after=ROLES.index(role)+1)
            observed = load(self.root/(role+"-observation.json"))
            check(observed["status"]=="COMPLETE" and observed["balanced"]
                  and observed["matched_operations"]==1)
            self._active(ctx,_digest(observed))
            self.runtime.check()
            check(time()<decision["expires"] and sha256(_image(store.connection)).hexdigest()==item["final_sha256"])
            state = store.restore(quiescent=True,revoked=False)
            self._seal(role,item,decision,state)
        except BaseException:
            store.quarantine()
            raise
        if role=="reporter":
            self.next_role = "editor"
        else:
            self.runtime.verify()
            check(self.runtime.snapshot()["counts"]==dict(iterations=1,workflow_invocations=2,controls=1,
                denied=0,attempted=3,started=3,stopped=3,completed=3,released=3,provider_calls=0,
                spend=0,retries=0,resumes=0))
            persist(self.root/"host-proof.json",self.proof)
        return self.runtime.snapshot()["counts"]
