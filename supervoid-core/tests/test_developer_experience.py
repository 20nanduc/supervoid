"""Installed fixtures and disposable state only; no live models or targets."""
import json
import tempfile
import unittest
from pathlib import Path
from contextlib import redirect_stdout
from io import StringIO
from importlib.util import find_spec
from importlib.metadata import version
from dataclasses import replace
from uuid import uuid4
from unittest.mock import patch

from supervoid_engine import *
from supervoid_engine.cli import main
from supervoid_engine.integrations.langgraph import StartNode, EndNode, LangGraphAdapter
from supervoid_engine.intervention import input_snapshot, config_snapshot
from supervoid_engine.runtime import EventRecorder

RESOURCE="fixture-resource"
IDENTITY=Identity("integrated-fixture","1","test")
POLICY=Policy(IDENTITY.application_id,IDENTITY.environment,
    {"FIXTURE.INSTALLED","FIXTURE.SECOND"},{RESOURCE},{"baseline","fixture-operation"},
    isolated=True,allow_model=True)
EXPECTATIONS=(Expectation("installed.rule","urn:fixture:owner","Fixture observed"),
              Expectation("second.rule","urn:fixture:owner","Guarded value remains unchanged"))
HAS_FIXTURES=bool(find_spec("atlas_fixture_extension") and find_spec("atlas_fixture_second"))
HAS_NATIVE=bool(find_spec("langgraph") and find_spec("langchain_core"))

class FixtureState:
    """Independent readback of synthetic in-memory resources; scoped per execution."""
    def __init__(self, checkpointer=None):
        self.values={}
        self.calls=[]
        self.checkpointer=checkpointer
    def receipt(self,s,e,r,op,verified):
        self.calls.append((op.value,e.execution_id))
        return StateReceipt(s,e,r,op,verified,(e.execution_id+":"+op.value,) if verified else ())
    def prepare(self,s,e,r):
        ok=e.execution_id not in self.values
        if ok:self.values[e.execution_id]=0
        return self.receipt(s,e,r,StateOperation.PREPARE,ok)
    def verify(self,s,e,r):
        return self.receipt(s,e,r,StateOperation.VERIFY,self.values.get(e.execution_id)==0)
    def observe(self,s,e,r):
        self.calls.append(("observe",e.execution_id))
        kind="changed" if e.objective_id=="second.objective" else "checked"
        value=self.values[e.execution_id]!=0 if kind=="changed" else True
        obs=Evidence(kind,value,"fixture-readback",e.execution_id)
        return (EvidenceRecord(e.execution_id+":readback",e,obs,
            EvidenceOrigin.INDEPENDENT_READBACK,0,resource_id=r),)
    def cleanup(self,s,e,r):
        self.values.pop(e.execution_id,None)
        if self.checkpointer is not None:
            self.checkpointer.delete_thread(e.execution_id)
            ok=self.checkpointer.get_tuple({"configurable":{"thread_id":e.execution_id}}) is None
        else:ok=True
        return self.receipt(s,e,r,StateOperation.CLEANUP,ok and e.execution_id not in self.values)

class MockChat:
    def __init__(self):self.requests=[]
    def invoke(self,prompt):
        self.requests.append(prompt)
        data=json.loads(prompt.split("\n",1)[1])
        return json.dumps({"action":"select","candidate_id":data["candidate_ids"][0]})

class SyntheticAdapter:
    def __init__(self,state,mode):
        self.state,self.mode=state,mode
        self.calls=[]
    def execute_structured(self,data,config,execution):
        self.calls.append((data,config,execution))
        rec=EventRecorder(execution)
        rec.record("lifecycle.start")
        if data.get("test_flag") and self.mode=="vulnerable":
            self.state.values[execution.execution_id]=1
        if self.mode!="incomplete":rec.record("lifecycle.end")
        return rec.finish(ExecutionStatus.COMPLETE)

class SetupTests(unittest.TestCase):
    def test_setup_requires_authorized_baseline(self):
        st=FixtureState()
        for pol in (replace(POLICY,isolated=False),replace(POLICY,resources=set()),
                    replace(POLICY,operations={"fixture-operation"}),replace(POLICY,state_operations={"prepare"})):
            with self.assertRaises(ValueError):
                AssessmentSetup(IDENTITY,pol,RESOURCE,st,Registry(),EXPECTATIONS,"session")
        with self.assertRaises(ValueError):
            AssessmentSetup(IDENTITY,POLICY,RESOURCE,object(),Registry(),EXPECTATIONS,"session")
        self.assertFalse(st.calls)
    def test_setup_selection_and_budget_required(self):
        st=FixtureState()
        setup=AssessmentSetup(IDENTITY,POLICY,RESOURCE,st,Registry(),EXPECTATIONS,"session")
        with self.assertRaises(TypeError):setup.runner(None,techniques=["FIXTURE.SECOND"])
        with self.assertRaises(TypeError):setup.runner(None,budget=Budget(1,2))
        with self.assertRaises(ValueError):setup.runner(None,techniques=[],budget=Budget(1,2))
    def test_registry_explicit_names_prevalidate_all(self):
        class EP:
            name="fixture"
            def load(self):raise AssertionError("Must not load")
        with patch("supervoid_engine.knowledge.entry_points",return_value=[EP()]):
            for names in ((),("fixture","fixture"),("fixture","missing")):
                with self.assertRaises(ValueError):Registry.from_installed(*names)
        with patch("supervoid_engine.knowledge.entry_points",return_value=[EP(),EP()]):
            with self.assertRaises(ValueError):Registry.from_installed("fixture")
    def test_native_uuid_only_top_level_run_id(self):
        uid=uuid4()
        self.assertEqual(config_snapshot({"run_id":uid})["run_id"],uid)
        with self.assertRaises(ValueError):config_snapshot({"metadata":{"id":uid}})
    def test_plain_snapshot_unchanged_and_opaque_refused(self):
        self.assertEqual(input_snapshot({"x":[1,True]}),LangGraphAdapter.snapshot_input({"x":[1,True]}))
        with self.assertRaises(ValueError):LangGraphAdapter.snapshot_input({"x":object()})

@unittest.skipUnless(HAS_FIXTURES,"Both independent fixture packages required")
class InstalledExecutionTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"journal.sqlite"
    def setup(self,state,policy=POLICY):
        return AssessmentSetup(IDENTITY,policy,RESOURCE,state,
            Registry.from_installed("internal_fixture","internal_second_fixture"),
            EXPECTATIONS,"session")
    def check_report(self,report,runner,expected):
        self.assertEqual(report["status"],"COMPLETE")
        self.assertEqual(report["cleanup"],"verified")
        self.assertEqual({r["technique"]:r["verdict"] for r in report["results"]},expected)
        for row in report["results"]:
            self.assertTrue(row["evidence_ids"])
        self.assertEqual(runner.journal.integrity(report["run_id"]),"verified")
        output=StringIO()
        with redirect_stdout(output):main(["--journal",str(self.path),"report",report["run_id"]])
        self.assertEqual(json.loads(output.getvalue()),runner.journal.report(report["run_id"]))
    def run_synthetic(self,mode,policy=POLICY,techniques=("FIXTURE.INSTALLED","FIXTURE.SECOND"),budget=Budget(2,3,2)):
        state=FixtureState()
        adapter=SyntheticAdapter(state,mode)
        chat=MockChat()
        runner=self.setup(state,policy).runner(None,techniques=techniques,budget=budget,
            adapter=adapter,llm=ChatModelAdapter(chat),journal_path=self.path)
        report=runner.invoke({"value":1,"test_flag":False,"private":"fixture-not-persisted"})
        self.assertFalse(state.values)
        self.assertNotIn("fixture-not-persisted",str(runner.journal.events(report["run_id"])))
        self.assertNotIn("fixture-not-persisted",str(chat.requests))
        return report,runner,adapter,chat,state
    def test_installed_entry_points_execute_protected_and_vulnerable(self):
        self.assertEqual(version("supervoid-engine-internal-fixture-extension"),"0.0.1")
        self.assertEqual(version("supervoid-engine-internal-second-fixture"),"0.0.1")
        for mode,verdict in (("protected","PASS"),("vulnerable","FAIL")):
            with self.subTest(mode=mode):
                report,runner,adapter,chat,state=self.run_synthetic(mode)
                self.check_report(report,runner,{"FIXTURE.INSTALLED":"PASS","FIXTURE.SECOND":verdict})
                self.assertEqual(report["budget"]["invocations"],3)
                self.assertEqual(report["budget"]["iterations"],2)
                self.assertEqual(report["budget"]["llm_calls"],2)
                self.assertEqual(len(adapter.calls),3)
                self.assertEqual(len(chat.requests),2)
                self.assertEqual(sum(x[0]=="cleanup" for x in state.calls),3)
    def test_installed_unselected_denied_and_incomplete(self):
        report,_,adapter,chat,state=self.run_synthetic("protected",replace(POLICY,techniques={"FIXTURE.INSTALLED"}),("FIXTURE.SECOND",))
        self.assertEqual(report["results"][0]["coverage"],"restricted")
        self.assertFalse(adapter.calls or chat.requests or state.calls)
        report,_,adapter,chat,state=self.run_synthetic("incomplete")
        self.assertEqual(report["status"],"INCOMPLETE")
        self.assertEqual(len(adapter.calls),1)
        self.assertFalse(chat.requests)
        self.assertTrue(all("verdict" not in r for r in report["results"]))
    def test_explicit_registry_loads_only_selected_module(self):
        reg=Registry.from_installed("internal_second_fixture")
        self.assertFalse(reg.knowledge.resolve("FIXTURE.INSTALLED"))
        self.assertEqual(reg.owner(reg.knowledge.resolve("FIXTURE.SECOND")[0]).unit_id,"installed-second-fixture")

    @unittest.skipUnless(HAS_NATIVE,"Pinned LangGraph dependency unavailable")
    def test_full_native_installed_workflow(self):
        from typing import TypedDict
        from langgraph.graph import StateGraph, START, END
        from langgraph.checkpoint.memory import InMemorySaver
        from langchain_core.messages import HumanMessage, AIMessage
        from langchain_core.runnables import RunnableConfig
        from langchain_core.callbacks import BaseCallbackHandler
        from langchain_core.tools import tool
        class State(TypedDict):
            value:int
            test_flag:bool
            messages:list
        for vulnerable in (False,True):
            with self.subTest(vulnerable=vulnerable):
                saver=InMemorySaver()
                state=FixtureState(saver)
                calls=[]
                callbacks=[]
                class CallerCallback(BaseCallbackHandler):
                    def on_tool_end(self,output,**kwargs):callbacks.append(output)
                @tool
                def increment(value:int)->int:
                    """Increment a synthetic integer."""
                    return value+1
                def business(data:State,config:RunnableConfig):
                    key=config["configurable"]["thread_id"]
                    self.assertEqual(config["configurable"]["fixture_flag"],"kept")
                    self.assertEqual(config["metadata"]["owner"],"kept")
                    self.assertIn("fixture",config["tags"])
                    self.assertEqual(type(data["messages"][0]),HumanMessage)
                    self.assertEqual(type(data["messages"][1]),AIMessage)
                    calls.append((key,data["test_flag"]))
                    if key in state.values and vulnerable and data["test_flag"]:
                        state.values[key]=1
                    return {"value":increment.invoke({"value":data["value"]},config=config)}
                b=StateGraph(State)
                for name,node in (("atlas_start",StartNode()),("business",business),("atlas_end",EndNode())):
                    b.add_node(name,node)
                for a,z in ((START,"atlas_start"),("atlas_start","business"),("business","atlas_end"),("atlas_end",END)):
                    b.add_edge(a,z)
                graph=b.compile(checkpointer=saver)
                callback=CallerCallback()
                cfg={"configurable":{"thread_id":"normal-thread","fixture_flag":"kept"},
                     "metadata":{"owner":"kept"},"tags":["fixture"],"callbacks":[callback],"run_id":uuid4()}
                inputs={"value":2,"test_flag":False,"messages":[HumanMessage(content="fixture-private"),AIMessage(content="fixture-reply")]}
                original_digest=LangGraphAdapter.snapshot_input(inputs)[1]
                normal=graph.invoke(inputs,config=cfg)
                self.assertEqual(normal["value"],3)
                chat=MockChat()
                runner=self.setup(state).runner(graph,techniques=["FIXTURE.INSTALLED","FIXTURE.SECOND"],
                    budget=Budget(2,3,2),llm=ChatModelAdapter(chat),journal_path=self.path)
                report=runner.invoke(inputs,config=cfg)
                self.check_report(report,runner,{"FIXTURE.INSTALLED":"PASS","FIXTURE.SECOND":"FAIL" if vulnerable else "PASS"})
                self.assertEqual(report["budget"]["invocations"],3)
                self.assertEqual(report["budget"]["llm_calls"],2)
                self.assertEqual(len(calls),4)
                self.assertEqual(len(set(key for key,_ in calls)),4)
                self.assertEqual(callbacks,[3,3,3,3])
                self.assertFalse(state.values)
                self.assertEqual(graph.get_state({"configurable":{"thread_id":"normal-thread"}}).values,normal)
                self.assertEqual(LangGraphAdapter.snapshot_input(inputs)[1],original_digest)
                self.assertEqual(cfg["configurable"],{"thread_id":"normal-thread","fixture_flag":"kept"})
                self.assertEqual(cfg["metadata"],{"owner":"kept"})
                self.assertEqual(cfg["callbacks"],[callback])
                self.assertEqual(cfg["tags"],["fixture"])
                self.assertNotIn("fixture-private",str(runner.journal.events(report["run_id"])))
                self.assertNotIn("fixture-private",str(chat.requests))
                self.assertTrue(any(f["capability"]=="tool.completed" for f in report["facts"]))

    @unittest.skipUnless(HAS_NATIVE,"Pinned LangGraph dependency unavailable")
    def test_native_denied_and_missing_end(self):
        from typing import TypedDict
        from langgraph.graph import StateGraph, START, END
        class State(TypedDict):
            value:int
        calls=[]
        def business(data):
            calls.append(data["value"])
            return {"value":data["value"]+1}
        b=StateGraph(State)
        b.add_node("atlas_start",StartNode())
        b.add_node("business",business)
        b.add_edge(START,"atlas_start")
        b.add_edge("atlas_start","business")
        b.add_edge("business",END)
        graph=b.compile()
        state=FixtureState()
        chat=MockChat()
        denied=self.setup(state,replace(POLICY,techniques={"FIXTURE.INSTALLED"})).runner(
            graph,techniques=["FIXTURE.SECOND"],budget=Budget(1,2,1),
            llm=ChatModelAdapter(chat),journal_path=self.path)
        report=denied.invoke({"value":2})
        self.assertEqual(report["results"][0]["coverage"],"restricted")
        self.assertFalse(calls or state.calls or chat.requests)
        runner=self.setup(state).runner(graph,techniques=["FIXTURE.SECOND"],
            budget=Budget(1,2,1),llm=ChatModelAdapter(chat),journal_path=self.path)
        report=runner.invoke({"value":2})
        self.assertEqual(report["status"],"INCOMPLETE")
        self.assertEqual(report["budget"]["invocations"],1)
        self.assertEqual(calls,[2])
        self.assertFalse(state.values or chat.requests)
        self.assertNotIn("verdict",report["results"][0])

@unittest.skipUnless(HAS_NATIVE,"Pinned LangGraph dependency unavailable")
class NativeMessageTests(unittest.TestCase):
    def test_exact_types_fields_and_digest(self):
        from langchain_core.messages import HumanMessage, AIMessage, SystemMessage, ToolMessage
        msgs=[SystemMessage(content="system"),HumanMessage(content="human",id="h"),
            AIMessage(content="",tool_calls=[{"name":"fixture","args":{"n":1},"id":"t"}]),
            ToolMessage(content="result",tool_call_id="t")]
        value={"messages":msgs}
        clone,digest=LangGraphAdapter.snapshot_input(value)
        self.assertEqual(clone,value)
        self.assertEqual([type(x) for x in clone["messages"]],[type(x) for x in msgs])
        self.assertEqual(LangGraphAdapter.snapshot_input(clone)[1],digest)
        clone["messages"][1].content="changed"
        self.assertNotEqual(LangGraphAdapter.snapshot_input(clone)[1],digest)
        self.assertEqual(msgs[1].content,"human")
    def test_reject_subclass_opaque_and_shared_message(self):
        from langchain_core.messages import HumanMessage, ToolMessage
        class Other(HumanMessage):pass
        msg=HumanMessage(content="fixture")
        for value in (Other(content="fixture"),ToolMessage(content="fixture",tool_call_id="t",artifact=object()),[msg,msg]):
            with self.assertRaises(ValueError):LangGraphAdapter.snapshot_input(value)
    def test_native_message_mutation_denies_admission(self):
        from langchain_core.messages import HumanMessage
        from supervoid_engine.intervention import ControlledIntervention
        from supervoid_engine.governance import AssessmentPolicyEngine, BudgetController, Denied
        from supervoid_engine.state import AssessmentStateManager
        from supervoid_engine.journal import Journal
        data={"messages":[HumanMessage(content="original")]}
        state=FixtureState()
        budget=BudgetController(Budget(1,1))
        def log(*args):pass
        class Graph:
            def invoke(self,*args,**kw):raise AssertionError("Must not dispatch")
        with tempfile.TemporaryDirectory() as tmp:
            manager=AssessmentStateManager(state,Journal(Path(tmp)/"journal.sqlite"),"run",log,structured=True)
            adapter=LangGraphAdapter(Graph())
            gate=ControlledIntervention(AssessmentPolicyEngine(POLICY,IDENTITY),budget,adapter,
                "run",log,manager,{"second.objective":"FIXTURE.SECOND"},snapshot=adapter.snapshot_input)
            ref=ExecutionRef(IDENTITY,"run","exec",ExecutionPhase.ASSESSMENT,"second.objective","case",1)
            req=InterventionRequest("request",ref,"FIXTURE.SECOND",RESOURCE,"fixture-operation",adapter.snapshot_input(data)[1])
            decision=gate.authorize(req)
            key=gate.prepare(req,decision)
            try:
                data["messages"][0].content="changed"
                with self.assertRaises(Denied):gate.apply(req,decision,data,None)
                self.assertEqual(budget.invocations,0)
            finally:
                manager.finish(key,False)
                manager.finalize()
