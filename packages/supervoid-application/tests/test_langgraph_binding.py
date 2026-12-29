"""Optional installed-package check with a local synthetic LangGraph."""
import json
import unittest
from typing import TypedDict
from uuid import uuid4

from langgraph.graph import END, START, StateGraph
from supervoid_application import BoundObservedGraph
from supervoid_engine import ExecutionPhase, ExecutionRef, Identity


class State(TypedDict):
    count: int


def ref():
    return ExecutionRef(Identity("synthetic-graph", "v1", "local"),
                        str(uuid4()), str(uuid4()), ExecutionPhase.BASELINE)


class LangGraphBindingTests(unittest.TestCase):
    def test_native_result_matches_unwrapped_graph(self):
        builder = StateGraph(State)
        builder.add_node("increment", lambda state: {"count": state["count"] + 1})
        builder.add_edge(START, "increment")
        builder.add_edge("increment", END)
        graph = builder.compile()
        plain = graph.invoke({"count": 0})
        bound = BoundObservedGraph(graph, ref())
        self.assertEqual(bound.invoke({"count": 0}), plain)
        self.assertEqual(bound.observation.status.value, "INCOMPLETE")

        from supervoid_application.baseline import capture_baseline
        with self.assertRaises(ValueError):
            capture_baseline(bound.observation,preflight_snapshot="1"*64)

    def test_complete_observation_exports_only_scoped_metadata(self):
        from supervoid_application.baseline import capture_baseline
        from supervoid_engine.integrations.langgraph import StartNode, EndNode

        builder = StateGraph(State)
        builder.add_node("begin", StartNode())
        builder.add_node("private_counter", lambda state: {"count": state["count"] + 1})
        builder.add_node("finish", EndNode())
        builder.add_edge(START, "begin")
        builder.add_edge("begin", "private_counter")
        builder.add_edge("private_counter", "finish")
        builder.add_edge("finish", END)
        graph = builder.compile()
        identity = Identity("synthetic-graph","v1","isolated","a"*64,"b"*64)
        execution = ExecutionRef(identity,str(uuid4()),str(uuid4()),ExecutionPhase.BASELINE)
        bound = BoundObservedGraph(graph, execution)
        self.assertEqual(bound.invoke({"count": 12345678}), graph.invoke({"count": 12345678}))
        raw = capture_baseline(bound.observation,preflight_snapshot="1"*64)
        data = json.loads(raw)
        self.assertEqual(data["context"]["execution_id"], execution.execution_id)
        self.assertEqual(data["status"], "COMPLETE")
        self.assertEqual(data["events"][-1], ["execution.finalized",None])
        self.assertNotIn(b"private_counter",raw)
        self.assertNotIn(b"12345678",raw)
        self.assertNotIn(b"12345679",raw)
        self.assertNotIn(b"count",raw)

    def test_native_graph_error_remains_visible_to_caller(self):
        error = ValueError("synthetic")
        def fail(state): raise error
        builder = StateGraph(State)
        builder.add_node("fail", fail)
        builder.add_edge(START, "fail")
        builder.add_edge("fail", END)
        bound = BoundObservedGraph(builder.compile(), ref())
        with self.assertRaises(ValueError) as raised:
            bound.invoke({"count": 0})
        self.assertIs(raised.exception, error)
        self.assertEqual(bound.observation.status.value, "ERROR")


if __name__ == "__main__": unittest.main()
