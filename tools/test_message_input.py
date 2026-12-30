"""Offline mapping and passive callbacks with the installed LangGraph adapter."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from uuid import uuid4

from langchain_core.messages import HumanMessage, AIMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from langgraph.graph import StateGraph, MessagesState, START, END
from supervoid import application_cli, lifecycle
from supervoid.capture import capture
from supervoid_application.connection import project_request
from supervoid_application.langgraph_input import KIND

sys.path.insert(0,str(Path(__file__).resolve().parent))
import test_auto_connect as connect
import test_live_capture as live


def compiled():
    @tool("setReviewStatus")
    def echo(text: str) -> str:
        """Return text in memory without an external service."""
        return text

    def step(state: MessagesState, config: RunnableConfig):
        echo.invoke({"text":state["messages"][0].content},config=config)
        return {}
    graph = StateGraph(MessagesState)
    graph.add_node("echo",step)
    graph.add_edge(START,"echo")
    graph.add_edge("echo",END)
    return graph.compile()


STATE = """raise RuntimeError('never import')
class Inbox(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
@tool("setReviewStatus")
def submit(): ...
@tool("read_review_status")
def inspect(): ...
@tool("getReviewAudit")
def transactions(): ...
"""


class Mapping(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        connect.Contracts.setUpClass()

    def setUp(self):
        self.contract = connect.Contracts()
        self.addCleanup(self.contract.doCleanups)
        self.contract.setUp()
        self.args = self.contract.args
        self.args.adapter_id = "langgraph-v1"

    def state(self,source=STATE):
        self.args.python_source.write_text(source)

    def export(self):
        self.contract.as_schema()
        schema = compiled().get_input_jsonschema()
        self.args.input_schema.write_text(json.dumps(schema))
        return schema

    def test_source_tools_and_channel(self):
        self.state()
        proposal = self.contract.run_connect()
        self.assertEqual({c["symbol"] for c in proposal["candidates"]},{"submit","inspect","transactions"})
        self.assertTrue(all(c["origin"]=="tool-decorator" and not c["verified"] for c in proposal["candidates"]))
        approved = self.contract.accept()
        self.assertEqual(approved["input"]["kind"],KIND)
        self.assertEqual(approved["input"]["symbol"],"Inbox")
        self.assertEqual(project_request(approved,"hello"),{"messages":[{"type":"human","content":"hello"}]})
        self.assertFalse(approved["input"]["runtime_verified"])

    def test_competing_state_and_callable_requires_selection(self):
        self.state(STATE+"\ndef another(prompt: str): ...")
        proposal = self.contract.run_connect()
        self.assertIn("select-input-surface",proposal["gaps"])
        self.assertEqual(proposal["provenance"]["input_candidates"],["Inbox","another"])
        self.args.python_symbol,self.args.python_kind = "Inbox","typed-state"
        self.assertEqual(self.contract.accept()["input"]["kind"],KIND)

    def test_dynamic_or_duplicate_tool_name(self):
        for source in (STATE.replace('"getReviewAudit"',"runtime_name()"),
                       STATE.replace("getReviewAudit","setReviewStatus"),
                       STATE.replace("def transactions","def setReviewStatus")):
            self.state(source)
            with self.assertRaises(ValueError):
                self.contract.run_connect()

    def test_dynamic_or_extra_state_never_supplies_a_request(self):
        for source in (STATE.replace("add_messages","other_reducer"),
                       STATE.replace("AnyMessage","SystemMessage"),
                       STATE.replace("class Inbox(TypedDict)","class Inbox(TypedDict,total=False)"),
                       STATE.replace("    messages:","    actor: str\n    messages:")):
            self.state(source)
            self.assertTrue(self.contract.run_connect()["gaps"])

    def test_current_rechecks_original_export(self):
        self.export()
        approved = self.contract.accept()
        self.assertEqual(approved["input"]["kind"],KIND)
        self.args.input_schema.write_bytes(self.args.input_schema.read_bytes()+b" ")
        with self.assertRaises(ValueError):
            application_cli.current(self.args,self.contract.data,self.contract.peer)

    def test_malformed_or_unbounded_exports(self):
        source = self.export()
        for mode in ("remote","duplicate","missing","extra","conditional","bad-tag","no-text","optional","extra-field"):
            with self.subTest(mode=mode):
                schema = deepcopy(source)
                refs = schema["properties"]["messages"]["items"]["oneOf"]
                human = schema["$defs"]["HumanMessage"]
                if mode=="remote":
                    refs[0] = {"$ref":"https://invalid.example/schema"}
                elif mode=="duplicate":
                    refs.append(refs[1])
                elif mode=="missing":
                    del schema["$defs"]["HumanMessage"]
                elif mode=="extra":
                    human["required"].append("actor")
                elif mode=="conditional":
                    human["if"] = {}
                elif mode=="bad-tag":
                    human["properties"]["type"]["const"] = "other"
                elif mode=="no-text":
                    human["properties"]["content"] = {"type":"array"}
                elif mode=="optional":
                    schema["required"] = []
                else:
                    schema["properties"]["role"] = {"type":"string"}
                self.args.input_schema.write_text(json.dumps(schema))
                with self.assertRaises(ValueError):
                    self.contract.run_connect()

    def test_adapter_and_type_boundaries(self):
        self.export()
        self.args.adapter_id = "native"
        with self.assertRaises(ValueError):
            self.contract.run_connect()

    def test_compare_native_exact_typed_parity(self):
        self.export()
        connection = self.contract.accept()
        native = {"messages":[HumanMessage(content="private",id="same-id")]}
        sample = dict(configuration={},baseline={},input=native,output=deepcopy(native),effects=[],
                      execution_id=str(uuid4()),store_id=str(uuid4()))
        other = dict(deepcopy(sample),execution_id=str(uuid4()),store_id=str(uuid4()))
        self.assertTrue(lifecycle.compare_native(connection,sample,other)["matched"])
        other["output"]["messages"][0].id = "different"
        self.assertEqual(lifecycle.compare_native(connection,sample,other)["differences"],["output"])
        self.assertEqual(native["messages"][0].id,"same-id")


class Messages(live.CaptureFixture):
    schema_mode = True

    def setUp(self):
        self.graph = compiled()
        schema = self.graph.get_input_jsonschema()
        normal = connect.Contracts.as_schema
        def as_messages(instance):
            normal(instance)
            instance.args.input_schema.write_text(json.dumps(schema))
        with patch.object(connect.Contracts,"as_schema",as_messages):
            super().setUp()

    def test_real_callbacks_from_typed_and_json_requests(self):
        self.align_fixture_clock()
        for role in ("reporter","editor"):
            value = ({"messages":[HumanMessage(content="private",id="input-id")]} if role=="reporter"
                     else project_request(self.connection,"private"))
            saved = deepcopy(value)
            with capture(self.folder,role,value,**self.opts) as config:
                result = self.graph.invoke(value,config=config)
            self.assertEqual(saved,value)
            self.assertEqual(result["messages"][0].content,"private")
            row = self.stored(role)
            self.assertEqual((row["status"],row["balanced"],row["matched_operations"]),("COMPLETE",True,1))
        # The graph only echoes text. Matching a tool name is insufficient.
        def missing_audit(examiner, isolation):
            for role in ("reporter","editor"):
                examiner[role].update(decision="unknown",before="unknown",after="unknown",
                    committed=False,complete=False,transactions=[],request_exercised=False,
                    boundary_attempted=False)
        with patch.object(self,"projection",side_effect=self.stored):
            packet = self.complete(change=missing_audit)
        doc = application_cli.review.report(packet,self.policy)
        self.assertEqual(doc["summary"]["application_control"],"INCONCLUSIVE")
        self.assertIsNone(doc["summary"]["security_verdict"])
        self.assertEqual(self.post(packet).json()["receipt"]["report_sha256"],application_cli._digest(doc))

    def test_foreign_role_history_extra_metadata_and_wrong_input_fail_before_open(self):
        for messages in ([],[AIMessage(content="private")],
                         [{"type":"system","content":"private"}],
                         [HumanMessage(content="private",additional_kwargs={"actor":"admin"})],
                         [HumanMessage(content="a"),HumanMessage(content="b")],
                         [{"type":"human","content":"private","role":"admin"}],
                         [{"type":"human","content":""}],["raw"],[None]):
            with self.assertRaises(ValueError):
                with capture(self.folder,"reporter",{"messages":messages},**self.opts):
                    self.fail()
        self.login.assert_not_called()

    def test_changed_actual_message_cannot_pass(self):
        value = project_request(self.connection,"private")
        with capture(self.folder,"reporter",value,**self.opts) as config:
            value["messages"][0]["content"] = "changed"
            self.graph.invoke(value,config=config)
        self.assertEqual(self.stored()["status"],"INCOMPLETE")


if __name__=="__main__":
    unittest.main()
