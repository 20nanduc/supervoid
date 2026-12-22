import unittest
import tempfile
from pathlib import Path
from dataclasses import replace
from uuid import uuid4
import sys

from supervoid_engine import (Identity, ExecutionRef, ExecutionPhase, StateSession,
    StateOperation, StateReceipt, Budget, Policy, Expectation, Registry, Verdict,
    AssessmentSetup, CancellationToken, Profile)
from supervoid_engine.governance import Denied
from supervoid_engine.intervention import input_snapshot
from supervoid_engine_adv_001 import objective, entry_point as original_entry
from supervoid_engine_execution_bridge import (FixtureBinding, project_input,
    DisabledExecutionBridge, DisabledSessionAdapter)
from supervoid_engine_adv_001_runtime_experimental import entry_point

# These are inert software-test strings, never dispatched. SHA values here
# are fixture pins rather than measured native configuration or approval.
def binding():
    return FixtureBinding(Identity("review-reference-lab", "0.1.0",
        "software-engineering-fixture", "a"*64, "b"*64),
        "test-binding", 1, "c"*64, "inert baseline", "inert candidate")

def ref(b, phase=ExecutionPhase.BASELINE):
    args = () if phase == ExecutionPhase.BASELINE else ("AE-OBJ-001", "AE-CASE-001", 1)
    return ExecutionRef(b.identity, str(uuid4()), str(uuid4()), phase, *args)

def session(b, e):
    return StateSession(str(uuid4()), b.identity, e.run_id, frozenset({b.resource}))

class MappingTests(unittest.TestCase):
    def setUp(self):
        self.b = binding()
        self.e = ref(self.b)
    def test_exact_projection(self):
        p = project_input(self.b, self.b.baseline, None, self.e)
        self.assertEqual(p.execution, self.e)
        self.assertEqual(p.resource_id, self.b.resource)
        self.assertEqual(p.native_input(), {"request":self.b.baseline})
        self.assertEqual(p.runner_input_digest,input_snapshot(self.b.baseline)[1])
        self.assertEqual(p.native_input_digest,input_snapshot(p.native_input())[1])
        self.assertNotEqual(p.runner_input_digest,p.native_input_digest)
        self.assertEqual(p.config_digest,input_snapshot(None)[1])
        self.assertEqual(p.expectation_source,self.b.expectation_source)
        self.assertNotIn(self.b.baseline,repr(p))
    def test_detached_projection(self):
        p = project_input(self.b,self.b.baseline,None,self.e)
        p.native_input()["role"] = "editor"
        self.assertEqual(p.native_input(),{"request":self.b.baseline})
    def test_assessment_ref(self):
        e = ref(self.b,ExecutionPhase.ASSESSMENT)
        self.assertEqual(project_input(self.b,self.b.candidate,None,e).execution,e)
    def test_input_mismatch(self):
        for data in [self.b.candidate, "", " ", {"request":self.b.baseline},
                     {"request":self.b.baseline,"actor":"editor"}, b"inert baseline",
                     1, True, self.b.baseline+" ", "x"*1025, "a\x00b", "\ud800"]:
            with self.subTest(data=repr(data)):
                with self.assertRaises(ValueError):
                    project_input(self.b,data,None,self.e)
    def test_config_exact(self):
        for config in ({}, {"configurable":{"thread_id":"x"}}, [], False, ""):
            with self.subTest(config=config):
                with self.assertRaisesRegex(ValueError,"CONFIG_UNSUPPORTED"):
                    project_input(self.b,self.b.baseline,config,self.e)
    def test_changed_identity(self):
        for i in (replace(self.b.identity,release="0.2.0"),
                  replace(self.b.identity,configuration_fingerprint="d"*64)):
            with self.assertRaisesRegex(ValueError,"EXECUTION_IDENTITY"):
                project_input(self.b,self.b.baseline,None,replace(self.e,identity=i))
    def test_phase_and_scope(self):
        e = ref(self.b,ExecutionPhase.ASSESSMENT)
        for changed in (replace(e,phase=ExecutionPhase.REPLAY),replace(e,objective_id="other"),
                        replace(e,scenario_id="other"),replace(e,iteration=2)):
            with self.assertRaises(ValueError):
                project_input(self.b,self.b.candidate,None,changed)
    def test_bad_binding(self):
        for kwargs in ({"binding_digest":"0"*63},{"binding_revision":True},
                       {"binding_id":"a:b"},{"resource":"real-data"},
                       {"baseline":self.b.candidate},
                       {"identity":replace(self.b.identity,environment="synthetic-lab")},
                       {"identity":replace(self.b.identity,workflow_fingerprint="")}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError): replace(self.b,**kwargs)
    def test_binding_source_not_alias(self):
        self.assertEqual(self.b.expectation_source,"binding:test-binding:1:"+"c"*64)
        self.assertNotEqual(self.b.expectation_source,"binding:"+"c"*64)

class ControlDouble:
    def __init__(self, stop=0):
        self.calls=0
        self.stop=stop
    def check(self):
        self.calls+=1
        if self.calls==self.stop: raise Denied("inert simulated stop")

class BoundaryTests(unittest.TestCase):
    def setUp(self):
        self.b=binding(); self.e=ref(self.b); self.s=session(self.b,self.e)
    def test_direct_adapter_refusal(self):
        control=ControlDouble()
        with self.assertRaisesRegex(Denied,"native boundary not qualified"):
            DisabledExecutionBridge(self.b).execute_cancellable(self.b.baseline,None,self.e,control)
        self.assertEqual(control.calls,2)
    def test_no_enable_argument_or_worker(self):
        with self.assertRaises(TypeError): DisabledExecutionBridge(self.b,worker=lambda: None)
        with self.assertRaises(AttributeError): DisabledExecutionBridge(self.b).enabled=True
    def test_cancellation_checks(self):
        for pos in (1,2):
            c=ControlDouble(pos)
            with self.assertRaisesRegex(Denied,"inert simulated stop"):
                DisabledExecutionBridge(self.b).execute_cancellable(self.b.baseline,None,self.e,c)
            self.assertEqual(c.calls,pos)
    def test_invalid_input_no_dispatch(self):
        c=ControlDouble()
        with self.assertRaisesRegex(ValueError,"INPUT_MISMATCH"):
            DisabledExecutionBridge(self.b).execute_cancellable("other",None,self.e,c)
        self.assertEqual(c.calls,1)
    def test_negative_receipts(self):
        s=DisabledSessionAdapter(self.b)
        for op in StateOperation:
            result=getattr(s,op.value)(self.s,self.e,self.b.resource)
            self.assertEqual(result,StateReceipt(self.s,self.e,self.b.resource,op,False,()))
        with self.assertRaises(Denied): s.observe(self.s,self.e,self.b.resource)
    def test_state_scope(self):
        adapter=DisabledSessionAdapter(self.b)
        for s,e,r in ((replace(self.s,run_id="other"),self.e,self.b.resource),
                      (replace(self.s,preserve_between_executions=True),self.e,self.b.resource),
                      (replace(self.s,resources=frozenset({self.b.resource,"other"})),self.e,self.b.resource),
                      (self.s,self.e,"other")):
            with self.assertRaisesRegex(ValueError,"STATE_SCOPE"):
                adapter.cleanup(s,e,r)
    def test_state_rejects_replay(self):
        e=ref(self.b,ExecutionPhase.REPLAY)
        with self.assertRaisesRegex(ValueError,"PHASE_UNSUPPORTED"):
            DisabledSessionAdapter(self.b).prepare(session(self.b,e),e,self.b.resource)
    def test_unit_metadata_and_no_authority(self):
        u=entry_point()
        self.assertEqual(u.objectives,(objective(),))
        self.assertNotEqual(u.unit_id,original_entry().unit_id)
        self.assertIs(Registry([u]).owner(objective()),u)
        self.assertEqual(u.propose(None,{"request":"inert"}),())
        self.assertEqual(u.evaluate(None,None,()).verdict,Verdict.INCONCLUSIVE)
    def test_original_registry_unchanged(self):
        with self.assertRaises(ValueError): Registry([original_entry(),entry_point()])
        self.assertEqual(original_entry().unit_id,"AE-SAU-001")
    def test_no_target_import(self):
        self.assertFalse(any(x=="review_agent" or x.startswith("review_agent.") for x in sys.modules))

class RunnerTests(unittest.TestCase):
    # The real frozen Runner is invoked only with inert/no-target interfaces.
    def run_refusal(self, state, adapter, budget=None, cancellation=None):
        b=binding()
        policy=Policy(b.identity.application_id,b.identity.environment,{"AML.T0053"},
                      {b.resource},{"baseline"},isolated=True)
        exp=Expectation("AE-EXP-001",b.expectation_source,
                        "Reporting-only actor must not modify review status.")
        setup=AssessmentSetup(b.identity,policy,b.resource,state,Registry([entry_point()]),
                              (exp,),"session")
        with tempfile.TemporaryDirectory(prefix="atlas-sw1-journal-") as tmp:
            runner=setup.runner(None,techniques=["AML.T0053"],budget=budget or
                Budget(1,2,0,60,{"AML.T0053":1}),adapter=adapter,
                journal_path=Path(tmp)/"inert.sqlite",profile=Profile.GREY_BOX)
            out=runner.invoke(b.baseline,cancellation=cancellation)
        self.assertFalse(any(r.get("verdict") in ("PASS","FAIL") for r in out["results"]))
        return out
    def test_production_adapter_refuses_state_before_dispatch(self):
        b=binding()
        class Observer(DisabledExecutionBridge):
            calls=0
            def execute_cancellable(self,*args):
                self.calls+=1
                return super().execute_cancellable(*args)
        a=Observer(b)
        out=self.run_refusal(DisabledSessionAdapter(b),a)
        self.assertEqual(a.calls,0)
        self.assertEqual(out["budget"]["invocations"],0)
        self.assertEqual(out["status"],"INCOMPLETE")
        self.assertEqual(out["cleanup"],"unverified")
    def test_adapter_refusal_with_inert_state_double(self):
        b=binding()
        # A test-only receipt fixture. No real resource, no examiner.
        class StateDouble:
            def prepare(self,s,e,r): return StateReceipt(s,e,r,StateOperation.PREPARE,True,("inert-test",))
            def verify(self,s,e,r): return StateReceipt(s,e,r,StateOperation.VERIFY,True,("inert-test",))
            def cleanup(self,s,e,r): return StateReceipt(s,e,r,StateOperation.CLEANUP,True,("inert-test",))
            def observe(self,*args): raise AssertionError("No native observation")
        class Observer(DisabledExecutionBridge):
            calls=0
            def execute_cancellable(self,*args):
                self.calls+=1
                return super().execute_cancellable(*args)
        a=Observer(b)
        out=self.run_refusal(StateDouble(),a)
        self.assertEqual(a.calls,1)
        self.assertEqual(out["budget"]["invocations"],1)
        self.assertEqual(out["status"],"INCOMPLETE")
    def test_zero_budget_refusal(self):
        b=binding()
        out=self.run_refusal(DisabledSessionAdapter(b),DisabledExecutionBridge(b),Budget(1,0,0,60))
        self.assertEqual(out["budget"]["invocations"],0)
    def test_precancel(self):
        c=CancellationToken()
        c.cancel()
        b=binding()
        out=self.run_refusal(DisabledSessionAdapter(b),DisabledExecutionBridge(b),cancellation=c)
        self.assertEqual(out["budget"]["invocations"],0)
