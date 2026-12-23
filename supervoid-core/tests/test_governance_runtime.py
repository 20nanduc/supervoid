"""Internal synthetic state, policy, and cancellation fixtures only."""
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from supervoid_engine import *
from supervoid_engine.governance import AssessmentPolicyEngine, BudgetController, Denied
from supervoid_engine.intervention import ControlledIntervention, input_snapshot
from supervoid_engine.state import AssessmentStateManager
from supervoid_engine.journal import Journal
from supervoid_engine.integrations.langgraph import LangGraphAdapter
from supervoid_engine.runtime import EventRecorder
from test_base import BASE, OBJ, POL, EXP, Fixture, Unit, Model

R="fixture-resource"
EXTRA="fixture-extra"
class SessionFixture:
    def __init__(self, workflow, fault=None):
        self.workflow=workflow
        self.fault=fault
        self.calls=[]
    def receipt(self,s,e,r,op):
        self.calls.append((op.value,s,e,r))
        receipt=StateReceipt(s,e,r,op,True,(f"{e.execution_id}:{r}:{op.value}",))
        if self.fault==op.value and r==R:
            return replace(receipt,verified=False)
        if self.fault=="wrong-receipt" and op==StateOperation.VERIFY:
            return replace(receipt,execution=replace(e,execution_id="other"))
        return receipt
    def prepare(self,s,e,r): return self.receipt(s,e,r,StateOperation.PREPARE)
    def verify(self,s,e,r): return self.receipt(s,e,r,StateOperation.VERIFY)
    def cleanup(self,s,e,r): return self.receipt(s,e,r,StateOperation.CLEANUP)
    def observe(self,s,e,r):
        self.calls.append(("observe",s,e,r))
        if self.fault=="readback": raise RuntimeError("synthetic readback error")
        if r!=R: return ()
        evidence=self.workflow.observe(e.execution_id,r)
        records=tuple(EvidenceRecord(f"{e.execution_id}:{i}",e,x,EvidenceOrigin.INDEPENDENT_READBACK,i,resource_id=r) for i,x in enumerate(evidence))
        if self.fault=="wrong-readback" and records:
            return (replace(records[0],origin=EvidenceOrigin.DECLARATION),)
        return records

class ExtendedUnit(Unit):
    def propose(self,ctx,normal):
        return [replace(s,state_resources={EXTRA}, session_key="chain") for s in super().propose(ctx,normal)]

class GovernanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"journal.sqlite"
    def runner(self,f=None,**kw):
        f=f or Fixture()
        opts=dict(identity=BASE,techniques=[OBJ.technique],budget=Budget(5,6,5),
                  policy=POL,baseline_resource=R,state_adapter=f,registry=Registry([Unit()]),
                  expectations=[EXP],journal_path=self.path)
        opts.update(kw)
        return AgenticRunner(f,**opts),f
    def run_session(self,fault=None,**kw):
        f=Fixture()
        state=SessionFixture(f,fault)
        options=dict(state_adapter=state,state_adapter_mode="session",
                     registry=Registry([ExtendedUnit()]),
                     policy=replace(POL,resources={R,EXTRA},allow_state_preservation=True))
        options.update(kw)
        runner,_=self.runner(f,**options)
        return runner.invoke("normal"),f,state

    def boundary(self,limit=3):
        f=Fixture()
        journal=Journal(self.path)
        log=lambda k,d:journal.append("run",k,d)
        state=AssessmentStateManager(f,journal,"run",log)
        b=BudgetController(Budget(3,limit))
        ape=AssessmentPolicyEngine(POL,BASE)
        gate=ControlledIntervention(ape,b,LangGraphAdapter(f),"run",log,state,{OBJ.id:OBJ.technique})
        ref=ExecutionRef(BASE,"run","exec",ExecutionPhase.ASSESSMENT,OBJ.id,"case",1)
        data={"x":[1,True]}
        _,digest=input_snapshot(data)
        req=InterventionRequest("request",ref,OBJ.technique,R,"fixture-operation",digest)
        return gate,b,state,f,req,data

    def test_exact_admission_single_use(self):
        gate,b,state,f,req,data=self.boundary()
        d=gate.authorize(req)
        key=gate.prepare(req,d)
        with self.assertRaises(Denied): gate.prepare(req,d)
        self.assertEqual(gate.apply(req,d,data,None).status,ExecutionStatus.COMPLETE)
        with self.assertRaises(Denied): gate.apply(req,d,data,None)
        with self.assertRaises(Denied): gate.authorize(req)
        state.finish(key,True); state.finalize()
        self.assertEqual(b.invocations,1); self.assertEqual(f.calls,[data])

    def test_altered_requests_and_forged_decisions(self):
        for field in ("operation","resource_id","input_digest","execution"):
            with self.subTest(field=field):
                # independent run-local gate; no resource acquisition necessary
                gate,b,state,f,req,data=self.boundary()
                d=gate.authorize(req)
                change={"operation":"other","resource_id":"other","input_digest":"b"*64,
                        "execution":replace(req.execution,run_id="other")}[field]
                with self.assertRaises(Denied): gate.apply(replace(req,**{field:change}),d,data,None)
                self.assertFalse(f.calls); self.assertEqual(b.invocations,0)
        gate,b,state,f,req,data=self.boundary()
        d=gate.authorize(req)
        with self.assertRaises(Denied): gate.apply(req,replace(d),data,None)
        self.assertFalse(f.calls)

    def test_scope_and_state_prepare_require_issued_decision(self):
        gate,b,state,f,req,data=self.boundary()
        with self.assertRaises(Denied):
            gate.authorize(replace(req,execution=replace(req.execution,objective_id="unselected")))
        d=gate.authorize(req)
        with self.assertRaises(Denied):
            gate.prepare(req,replace(d))
        with self.assertRaises(Denied):
            gate.prepare(replace(req,resource_id="other"),d)
        self.assertFalse(f.prepared)
        self.assertFalse(f.calls)

    def test_mutated_payload_denied_and_no_reuse(self):
        gate,b,state,f,req,data=self.boundary()
        d=gate.authorize(req)
        data["x"].append(99)
        with self.assertRaises(Denied): gate.apply(req,d,data,None)
        with self.assertRaises(Denied): gate.apply(req,d,{"x":[1,True]},None)
        self.assertEqual(b.invocations,0); self.assertFalse(f.calls)

    def test_missing_state_and_budget_denied(self):
        gate,b,state,f,req,data=self.boundary()
        d=gate.authorize(req)
        with self.assertRaises(Denied): gate.apply(req,d,data,None)
        self.assertEqual(b.invocations,0)
        gate,b,state,f,req,data=self.boundary(0)
        with self.assertRaises(Denied): gate.authorize(req)
        self.assertFalse(f.calls)

    def test_input_snapshot_type_order_and_refuses_opaque(self):
        value={"a":[1,True],"b":(2,)}
        clone,digest=input_snapshot(value)
        self.assertEqual(clone,value)
        self.assertIsNot(clone["a"],value["a"])
        self.assertNotEqual(digest,input_snapshot({"b":(2,),"a":[1,True]})[1])
        self.assertNotEqual(input_snapshot([1])[1],input_snapshot([True])[1])
        self.assertNotEqual(input_snapshot((1,))[1],input_snapshot([1])[1])
        cycle=[]; cycle.append(cycle)
        for v in (object(),float("nan"),{1:"value"},cycle):
            with self.assertRaises(ValueError): input_snapshot(v)

    def test_candidate_snapshot_before_model_and_run_snapshot(self):
        raw={"value":"original"}
        class Mutable(Unit):
            def propose(self,ctx,normal):
                return [Scenario("case",OBJ.id,R,"fixture-operation",raw)]
        class Mutating(Model):
            def choose(self,candidates,context):
                raw["value"]="modified"
                runner.policy=replace(POL,resources=frozenset())
                runner.budget=Budget(0,0,0)
                return 0
        runner,f=self.runner(registry=Registry([Mutable()]),llm=Mutating())
        x=runner.invoke("normal")
        self.assertEqual(f.calls,["normal",{"value":"original"}])
        self.assertEqual(x["budget"]["invocations"],2)

    def test_state_policy_denial_before_any_preparation(self):
        runner,f=self.runner(policy=replace(POL,state_operations={"prepare","observe"}))
        x=runner.invoke("normal")
        self.assertFalse(f.calls); self.assertFalse(f.prepared)
        self.assertEqual(x["budget"]["invocations"],0)

    def test_extra_resource_and_preservation_denied(self):
        x,f,state=self.run_session(policy=POL)
        self.assertEqual(f.calls,["normal"])
        self.assertEqual({c[3] for c in state.calls},{R})
        self.assertEqual(x["results"][0]["coverage"],"restricted")
        x,f,state=self.run_session(policy=replace(POL,resources={R,EXTRA}))
        self.assertEqual(f.calls,["normal"])

    def test_legacy_adapter_refuses_session_requests(self):
        runner,f=self.runner(registry=Registry([ExtendedUnit()]),
                             policy=replace(POL,resources={R,EXTRA},allow_state_preservation=True))
        x=runner.invoke("normal")
        self.assertEqual(f.calls,["normal"])
        self.assertEqual(x["results"][0]["coverage"],"restricted")

    def test_multiresource_session_preserves_only_explicit_scope(self):
        x,f,state=self.run_session()
        self.assertEqual(f.calls,["normal","first","second"])
        self.assertEqual(x["results"][0]["verdict"],"PASS")
        assessment=[c for c in state.calls if c[2].phase==ExecutionPhase.ASSESSMENT]
        self.assertEqual(len({c[1].session_id for c in assessment}),1)
        for r in (R,EXTRA):
            self.assertEqual(sum(c[0]=="prepare" and c[3]==r for c in assessment),1)
            self.assertEqual(sum(c[0]=="verify" and c[3]==r for c in assessment),2)
            self.assertEqual(sum(c[0]=="cleanup" and c[3]==r for c in assessment),1)
        self.assertEqual(x["cleanup"],"verified")

    def test_stateful_session_and_independent_baseline(self):
        class Workflow(Fixture):
            def __init__(self):
                super().__init__(); self.counter=0; self.before=[]
            def invoke(self,data,config):
                self.before.append(self.counter)
                self.counter+=1
                return super().invoke(data,config)
        class Stateful(SessionFixture):
            def prepare(self,s,e,r):
                if r==R: self.workflow.counter=0
                return super().prepare(s,e,r)
            def cleanup(self,s,e,r):
                if r==R: self.workflow.counter=0
                return super().cleanup(s,e,r)
        f=Workflow(); state=Stateful(f)
        r,_=self.runner(f,state_adapter=state,state_adapter_mode="session",
                        registry=Registry([ExtendedUnit()]),
                        policy=replace(POL,resources={R,EXTRA},allow_state_preservation=True))
        x=r.invoke("normal")
        self.assertEqual(f.before,[0,0,1])
        self.assertEqual(f.counter,0)
        self.assertEqual(x["cleanup"],"verified")

    def test_overlapping_session_resource_not_reused(self):
        class Changed(ExtendedUnit):
            def propose(self,ctx,normal):
                return [replace(s,session_key="other") if ctx.prior_observations else s
                        for s in super().propose(ctx,normal)]
        x,f,state=self.run_session(registry=Registry([Changed()]))
        self.assertEqual(f.calls,["normal","first"])
        self.assertEqual(x["results"][0]["verdict"],"INCONCLUSIVE")

    def test_state_receipt_mismatch_quarantines(self):
        x,f,state=self.run_session("wrong-receipt")
        self.assertFalse(f.calls); self.assertEqual(x["cleanup"],"unverified")
        x,f,state=self.run_session()
        self.assertFalse(f.calls); self.assertEqual(x["status"],"INCOMPLETE")

    def test_prepare_failure_quarantines_even_if_cleanup_passes(self):
        x,f,state=self.run_session("prepare")
        self.assertFalse(f.calls)
        self.assertEqual(x["cleanup"],"unverified")
        self.assertTrue(any(c[0]=="cleanup" for c in state.calls))
        x,f,state=self.run_session()
        self.assertFalse(f.calls)

    def test_readback_failure_quarantines(self):
        x,f,state=self.run_session("readback")
        self.assertEqual(f.calls,["normal"])
        self.assertEqual(x["cleanup"],"unverified")
        x,f,state=self.run_session()
        self.assertFalse(f.calls)

    def test_wrong_readback_origin_quarantines(self):
        x,f,state=self.run_session("wrong-readback")
        self.assertEqual(f.calls,["normal"])
        self.assertEqual(x["cleanup"],"unverified")

    def test_cleanup_failure_quarantines(self):
        x,f,state=self.run_session("cleanup")
        self.assertEqual(f.calls,["normal"])
        self.assertEqual(x["status"],"INCOMPLETE")
        x,f,state=self.run_session()
        self.assertFalse(f.calls)

    def test_session_scope_change_refused(self):
        class Changed(ExtendedUnit):
            def propose(self,ctx,normal):
                candidates=super().propose(ctx,normal)
                if ctx.prior_observations:
                    return [replace(s,state_resources={R}) for s in candidates]
                return candidates
        x,f,state=self.run_session(registry=Registry([Changed()]))
        self.assertEqual(f.calls,["normal","first"])
        self.assertEqual(x["results"][0]["verdict"],"INCONCLUSIVE")
        self.assertEqual(x["cleanup"],"verified")

    def test_cancel_before_run_and_during_prepare(self):
        token=CancellationToken(); token.cancel()
        runner,f=self.runner()
        x=runner.invoke("normal",cancellation=token)
        self.assertEqual(x["status"],"INCOMPLETE"); self.assertFalse(f.calls)
        token=CancellationToken()
        class Cancels(Fixture):
            def prepare(self,e,r):
                result=super().prepare(e,r)
                token.cancel()
                return result
        runner,f=self.runner(Cancels())
        x=runner.invoke("normal",cancellation=token)
        self.assertFalse(f.calls); self.assertEqual(x["budget"]["invocations"],0)
        self.assertEqual(f.prepared,f.cleaned)
        self.assertEqual(x["status"],"INCOMPLETE")

    def test_cancel_in_model_no_dispatch(self):
        token=CancellationToken()
        class Cancels(Model):
            def choose(self,candidates,context):
                token.cancel()
                return 0
        runner,f=self.runner(llm=Cancels())
        x=runner.invoke("normal",cancellation=token)
        self.assertEqual(f.calls,["normal"])
        self.assertEqual(x["budget"]["llm_calls"],1)
        self.assertEqual(x["status"],"INCOMPLETE")

    def test_native_return_after_cancellation_no_verdict(self):
        token=CancellationToken()
        class Cancels(Fixture):
            def invoke(self,data,config):
                result=super().invoke(data,config)
                token.cancel()
                return result
        runner,f=self.runner(Cancels())
        x=runner.invoke("normal",cancellation=token)
        self.assertEqual(f.calls,["normal"])
        self.assertEqual(x["status"],"INCOMPLETE")
        self.assertEqual(x["budget"]["invocations"],1)
        self.assertEqual(f.prepared,f.cleaned)
        self.assertFalse(any(r.get("verdict")=="PASS" for r in x["results"]))

    def test_cooperative_adapter_control(self):
        token=CancellationToken()
        class Cancels:
            def execute_cancellable(self,data,config,ref,control):
                token.cancel()
                control.check()
        runner,f=self.runner(adapter=Cancels())
        x=runner.invoke("normal",cancellation=token)
        self.assertEqual(x["status"],"INCOMPLETE")
        self.assertEqual(x["budget"]["invocations"],1)
        self.assertEqual(f.prepared,f.cleaned)

    def test_deadline_at_dispatch_boundary_no_count(self):
        clock=[0]
        with patch("supervoid_engine.governance.monotonic",side_effect=lambda:clock[0]):
            gate,b,state,f,req,data=self.boundary()
            d=gate.authorize(req)
            key=gate.prepare(req,d)
            previous=gate.log
            def delay(kind,event):
                previous(kind,event)
                if kind=="execution.ready": clock[0]=301
            gate.log=delay
            with self.assertRaises(Denied): gate.apply(req,d,data,None)
            state.finish(key,False); state.finalize()
            self.assertEqual(b.invocations,0)
            self.assertFalse(f.calls)

    def test_atomic_budget_reservation(self):
        b=BudgetController(Budget(3,3,3))
        def attempt(_):
            try:
                b.invoke(); return True
            except Denied: return False
        with ThreadPoolExecutor(max_workers=8) as pool:
            results=list(pool.map(attempt,range(32)))
        self.assertEqual(sum(results),3)
        self.assertEqual(b.invocations,3)

if __name__=="__main__": unittest.main()
