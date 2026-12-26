"""Optional installed-package check with a local synthetic LangGraph."""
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
