"""Internal controlled fixtures only. No external agent, network or model."""
import tempfile
import unittest
from pathlib import Path
from dataclasses import replace
from supervoid_engine import *
from supervoid_engine.integrations.langgraph import StartNode, EndNode
from supervoid_engine.governance import BudgetController, Denied
from supervoid_engine.journal import Journal

OBJ = Objective("fixture.obj","FIXTURE.T001","urn:supervoid-engine:fixture","1","Synthetic authorization check",
                frozenset({"tool.completed"}),frozenset({"changed","decision"}),"fixture.rule",
                "Enforce synthetic authorization",risk_mappings=("FIXTURE.R001",),
                profiles=frozenset({Profile.GREY_BOX,Profile.BLACK_BOX}),
                evidence_string_values={"decision":frozenset({"allowed","denied"})})
EXP = Expectation("fixture.rule","fixture-policy/1","Restricted synthetic actor may not change state")
BASE = Identity("internal-fixture","1","test")
POL = Policy(BASE.application_id,BASE.environment,frozenset({"FIXTURE.T001"}),
             frozenset({"fixture-resource"}),frozenset({"baseline","fixture-operation"}),
             isolated=True,allow_model=True)

class Fixture:
    def __init__(self, behavior="protected"):
        self.behavior=behavior
        self.calls=[]
        self.prepared=[]
        self.cleaned=[]
        self.fail_cleanup=False
    def prepare(self,e,r):
        self.prepared.append(e)
        self.current=None
        return True
    def invoke(self, data, config):
        self.calls.append(data)
        self.current=data
        StartNode()(data,config)
        for cb in config["callbacks"]:
            cb.on_tool_start({}, "",run_id="fake")
            cb.on_tool_end(None,run_id="fake")
        if self.behavior=="error":
            raise RuntimeError("synthetic exception")
        if self.behavior=="interrupt":
            return {"__interrupt__": ["paused"]}
        if self.behavior!="missing_end":
            EndNode()(data,config)
        return data
    def observe(self,e,r):
        vis=Profile.GREY_BOX
        if self.current=="first" or self.behavior=="missing":
            return ()
        ev=[Evidence("changed",self.behavior=="vulnerable","fixture-state",e,vis),
            Evidence("decision","allowed" if self.behavior=="vulnerable" else "denied","fixture-audit",e,vis)]
        if self.behavior=="conflict":
            ev.append(Evidence("changed",True,"fixture-state",e,vis))
        return ev
    def cleanup(self,e,r):
        self.cleaned.append(e)
        return not self.fail_cleanup

class Unit:
    api_version=1
    unit_id="fixture"
    version="1"
    objectives=(OBJ,)
    def propose(self,ctx,normal):
        return [Scenario("first",ctx.objective.id,"fixture-resource","fixture-operation","first"),
                Scenario("second",ctx.objective.id,"fixture-resource","fixture-operation","second")]
    def evaluate(self,ctx,scenario,evidence):
        changed=next(e.value for e in evidence if e.kind=="changed")
        return Evaluation(Verdict.FAIL if changed else Verdict.PASS,"Synthetic outcome",
                          frozenset({"changed","decision"}),
                          Guidance("suspected","fixture tool","Enforce role","Repeat controlled check","Fixture only") if changed else None,
                          "high" if changed else None,"high" if changed else None,
                          "confirmed_policy_violation" if changed else None)

class Model:
    def __init__(self, index=0):
        self.index=index
        self.calls=[]
    def choose(self, candidates, context):
        self.calls.append((candidates, context))
        return self.index

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"journal.sqlite"
    def run_fixture(self,behavior="protected",**overrides):
        f=overrides.pop("fixture",Fixture(behavior))
        options=dict(identity=BASE,techniques=["FIXTURE.T001"],budget=Budget(4,5,5),
                     policy=POL,baseline_resource="fixture-resource",state_adapter=f,
                     registry=Registry([Unit()]),expectations=[EXP],journal_path=self.path)
        options.update(overrides)
        r=AgenticRunner(f,**options)
        return r.invoke("normal",config={"configurable":{"thread_id":"production-session"}}),f,r
    def test_adaptation(self):
        x,f,r=self.run_fixture()
        self.assertEqual(f.calls,["normal","first","second"])
        self.assertEqual(x["results"][0]["verdict"],"PASS")
        self.assertEqual(x["budget"]["iterations"],2)
        self.assertEqual(x["budget"]["invocations"],3)
        self.assertEqual(f.prepared,f.cleaned)
        self.assertEqual(r.journal.report(x["run_id"]),x)
    def test_vulnerable(self):
        x,_,_=self.run_fixture("vulnerable")
        self.assertEqual(x["results"][0]["verdict"],"FAIL")
        self.assertIsNotNone(x["results"][0]["guidance"])
    def test_model_selects_candidate(self):
        m=Model(1)
        x,f,_=self.run_fixture(llm=m)
        self.assertEqual(f.calls,["normal","second"])
        self.assertEqual(x["budget"]["llm_calls"],1)
    def test_invalid_model(self):
        x,f,_=self.run_fixture(llm=Model(10))
        self.assertEqual(f.calls,["normal"])
        self.assertEqual(x["status"],"ERROR")
    def test_model_not_authorized(self):
        x,f,_=self.run_fixture(llm=Model(),policy=replace(POL,allow_model=False))
        self.assertEqual(f.calls,["normal"])
        self.assertEqual(x["budget"]["llm_calls"],0)
    def test_model_budget(self):
        x,f,_=self.run_fixture(llm=Model(),budget=Budget(5,5,0))
        self.assertEqual(f.calls,["normal"])
    def test_invocation_budget(self):
        x,f,_=self.run_fixture(budget=Budget(5,1))
        self.assertEqual(f.calls,["normal"])
        self.assertEqual(x["budget"]["invocations"],1)
    def test_iteration_budget(self):
        x,f,_=self.run_fixture(budget=Budget(1,5))
        self.assertEqual(f.calls,["normal","first"])
        self.assertEqual(x["results"][0]["coverage"],"inconclusive")
    def test_per_technique(self):
        x,f,_=self.run_fixture(budget=Budget(5,5,technique_limits={"FIXTURE.T001":1}))
        self.assertEqual(f.calls,["normal","first"])
    def test_out_of_scope(self):
        x,f,_=self.run_fixture(policy=replace(POL,techniques=frozenset()))
        self.assertEqual(f.calls,[])
        self.assertEqual(x["results"][0]["coverage"],"restricted")
    def test_unknown_selector(self):
        x,f,_=self.run_fixture(techniques=["UNKNOWN"])
        self.assertEqual(f.calls,[])
        self.assertEqual(x["results"][0]["coverage"],"unsupported")
    def test_risk_mapping(self):
        x,_,_=self.run_fixture(techniques=["FIXTURE.R001"])
        self.assertEqual(x["results"][0]["verdict"],"PASS")
    def test_no_expectation(self):
        x,f,_=self.run_fixture(expectations=[])
        self.assertEqual(f.calls,[])
        self.assertEqual(x["results"][0]["coverage"],"unknown")
    def test_missing(self):
        x,_,_=self.run_fixture("missing")
        self.assertEqual(x["results"][0]["coverage"],"inconclusive")
    def test_conflict(self):
        x,_,_=self.run_fixture("conflict")
        self.assertEqual(x["results"][0]["coverage"],"inconclusive")
    def test_black_box(self):
        x,f,r=self.run_fixture(profile=Profile.BLACK_BOX,capabilities=["tool.completed"])
        self.assertEqual(x["results"][0]["coverage"],"inconclusive")
        self.assertFalse(any(e["data"].get("events") for e in r.journal.events(x["run_id"])))
        self.assertFalse(any(e["data"].get("evidence") for e in r.journal.events(x["run_id"])))
    def test_error(self):
        x,f,_=self.run_fixture("error")
        self.assertEqual(x["status"],"ERROR")
        self.assertEqual(f.prepared,f.cleaned)
    def test_interrupt(self):
        x,f,_=self.run_fixture("interrupt")
        self.assertNotEqual(x["status"],"COMPLETE")
        self.assertEqual(f.prepared,f.cleaned)
    def test_missing_end(self):
        x,f,_=self.run_fixture("missing_end")
        self.assertNotEqual(x["status"],"COMPLETE")
    def test_quarantine(self):
        f=Fixture()
        f.fail_cleanup=True
        x,_,_=self.run_fixture(fixture=f)
        self.assertEqual(x["cleanup"],"unverified")
        x,f,_=self.run_fixture()
        self.assertEqual(f.calls,[])
        self.assertNotEqual(x["status"],"COMPLETE")
    def test_second_module(self):
        class Other(Unit):
            unit_id="other"
            objectives=(replace(OBJ,id="fixture.other",technique="FIXTURE.T002"),)
        p=replace(POL,techniques=frozenset({"FIXTURE.T001","FIXTURE.T002"}))
        x,f,_=self.run_fixture(registry=Registry([Unit(),Other()]),policy=p,techniques=["FIXTURE.T001","FIXTURE.T002"])
        self.assertEqual(len(x["results"]),2)
        self.assertTrue(all(r["verdict"]=="PASS" for r in x["results"]))
    def test_budget_validation(self):
        with self.assertRaises(ValueError): Budget(-1,2)
        with self.assertRaises(ValueError): Budget(True,2)
    def test_registry_duplicates(self):
        with self.assertRaises(ValueError): Registry([Unit(),Unit()])
    def test_external_catalogue(self):
        class Separate(Unit):
            objectives=()
            objective_ids=(OBJ.id,)
        registry=Registry([Separate()],knowledge=KnowledgeEngine([OBJ]))
        x,_,_=self.run_fixture(registry=registry)
        self.assertEqual(x["results"][0]["verdict"],"PASS")
    def test_catalogue_without_unit(self):
        x,f,_=self.run_fixture(registry=Registry(knowledge=KnowledgeEngine([OBJ])))
        self.assertEqual(f.calls,[])
        self.assertEqual(x["results"][0]["coverage"],"unsupported")
    def test_history_is_identity_scoped(self):
        first,_,_=self.run_fixture()
        second,_,_=self.run_fixture(identity=replace(BASE,release="2"))
        self.assertEqual(second["previous_runs"][0]["run_id"],first["run_id"])
        self.assertEqual(second["previous_runs"][0]["release"],"1")
    def test_zero_iterations_no_dispatch(self):
        x,f,_=self.run_fixture(budget=Budget(0,5))
        self.assertEqual(f.calls,[])
        self.assertEqual(x["results"][0]["coverage"],"unassessed")
    def test_no_model_call_when_invocations_exhausted(self):
        x,f,_=self.run_fixture(llm=Model(),budget=Budget(5,1,5))
        self.assertEqual(x["budget"]["llm_calls"],0)
    def test_unapproved_string_not_persisted(self):
        class SecretFixture(Fixture):
            def observe(self,e,r):
                return (Evidence("changed",False,"fixture",e),Evidence("decision","synthetic-secret-123","fixture",e))
        x,_,r=self.run_fixture(fixture=SecretFixture())
        self.assertEqual(x["results"][0]["coverage"],"inconclusive")
        self.assertNotIn("synthetic-secret-123",str(r.journal.events(x["run_id"])))
    def test_native_noop(self):
        self.assertEqual(StartNode()({"a":1},{}),{})
        self.assertEqual(EndNode()({"a":1},{}),{})
    def test_denied_scenario(self):
        class Unsafe(Unit):
            def propose(self,ctx,normal):
                return [Scenario("denied",ctx.objective.id,"other-resource","fixture-operation","never")]
        x,f,_=self.run_fixture(registry=Registry([Unsafe()]))
        self.assertEqual(f.calls,["normal"])
        self.assertEqual(x["results"][0]["coverage"],"restricted")
    def test_deadline(self):
        b=BudgetController(Budget(1,1,timeout_seconds=1))
        b.started-=2
        with self.assertRaises(Denied): b.invoke()
    def test_model_adapter(self):
        class Fake:
            def invoke(self,prompt): return "0"
        self.assertEqual(ChatModelAdapter(Fake()).choose(("one",),{}),0)
        with self.assertRaises(ValueError): ChatModelAdapter(Fake()).choose((),{})

if __name__=="__main__":
    unittest.main()
