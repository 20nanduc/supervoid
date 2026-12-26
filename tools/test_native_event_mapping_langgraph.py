"""Synthetic LangGraph projection smoke test; requires pinned dependencies."""
import sys
import unittest
from importlib.metadata import version
from pathlib import Path
from typing import TypedDict
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "supervoid-core" / "src"))
sys.path.insert(0, str(ROOT / "packages" / "experimental" / "assessment_contract"))
from contracts import ApplicationProfile, AssessmentDraft
from native_event_mapping import ToolRule, project_native_events
from observation_mapping import RunContext
from supervoid_engine import Identity, ExecutionRef, ExecutionPhase, ExecutionStatus
from supervoid_engine.integrations.langgraph import EndNode, LangGraphAdapter, StartNode
from workflow_mapping import ObjectivePlan, Requirement, Step, propose_plan, snapshot_id


class NativeProjectionLangGraphTest(unittest.TestCase):
    def test_actual_synthetic_graph_tool_callbacks_project_as_unverified(self):
        self.assertEqual(version("langgraph"), "1.3.0")
        self.assertEqual(version("langchain-core"), "1.9.5")
        from langgraph.graph import StateGraph, START, END
        from langchain_core.runnables import RunnableConfig
        from langchain_core.tools import tool
        class State(TypedDict):
            value: int
            secret: str
        effects = []
        @tool
        def increment(value: int, secret: str) -> int:
            """Increment an integer in a synthetic graph."""
            effects.append(value)
            return value + 1
        def business(state: State, config: RunnableConfig):
            return {"value": increment.invoke({"value": state["value"], "secret": state["secret"]}, config=config)}
        builder = StateGraph(State)
        builder.add_node("start_marker", StartNode())
        builder.add_node("business", business)
        builder.add_node("end_marker", EndNode())
        builder.add_edge(START, "start_marker")
        builder.add_edge("start_marker", "business")
        builder.add_edge("business", "end_marker")
        builder.add_edge("end_marker", END)
        graph = builder.compile()
        data = {"value": 2, "secret": "DO_NOT_CAPTURE_SYNTHETIC_SECRET"}
        self.assertEqual(graph.invoke(data), {"value": 3, "secret": data["secret"]})
        expected_effects = effects[:]
        effects.clear()
        uid = lambda: str(uuid4())
        app = ApplicationProfile("synthetic-graph", "v1", "input-v1", "langgraph-v1")
        draft = AssessmentDraft(uid(), uid(), "synthetic", "EXPERIMENT-SYNTHETIC", "v1")
        objective = ObjectivePlan("EXPERIMENT-SYNTHETIC", "v1", "p1",
            (Requirement("operation", "arithmetic", "fixture"),), (Step("work", ("operation",)),))
        base = propose_plan(draft, app, objective, [])
        context = RunContext(draft.project_id, draft.assessment_id, uid(), uid(), app,
                             "EXPERIMENT-SYNTHETIC", "v1", "p1", snapshot_id(base), "a" * 64)
        identity = Identity("synthetic-graph", "v1", "test", "a" * 64)
        ref = ExecutionRef(identity, context.run_id, context.execution_id, ExecutionPhase.BASELINE)
        native = LangGraphAdapter(graph).execute(data, None, ref)
        self.assertEqual(native.status, ExecutionStatus.COMPLETE)
        self.assertEqual(effects, expected_effects)
        self.assertTrue(any(e.kind == "tool.started" and e.component_id == "increment" for e in native.events))
        rule = ToolRule("increment", "increment-operation", "arithmetic", "fixture", "synthetic-resource")
        result = project_native_events(base, context, native, (rule,))
        self.assertEqual(result.reported.proposal_plan.requirements[0].candidates[0].capability,
                         "increment-operation")
        self.assertEqual(len(result.source_refs), 1)
        self.assertNotIn("DO_NOT_CAPTURE_SYNTHETIC_SECRET", repr(native))
        self.assertNotIn("DO_NOT_CAPTURE_SYNTHETIC_SECRET", repr(result))
        self.assertFalse(result.observation_complete)
        self.assertFalse(result.independently_verified)
        self.assertEqual(result.readiness, "unassessed")
        self.assertFalse(result.execution_authorized)


if __name__ == "__main__": unittest.main()
