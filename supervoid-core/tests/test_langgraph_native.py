"""Optional actual-framework qualification: internal, deterministic fixture only."""
import unittest
from importlib.util import find_spec
from typing import TypedDict
from supervoid_engine.integrations.langgraph import StartNode, EndNode, LangGraphAdapter

@unittest.skipUnless(find_spec("langgraph"),"Pinned LangGraph dependency unavailable")
class NativeTest(unittest.TestCase):
    def test_actual_graph_lifecycle(self):
        from langgraph.graph import StateGraph, START, END
        class State(TypedDict):
            value: int
        def business(state): return {"value":state["value"]+1}
        builder=StateGraph(State)
        builder.add_node("atlas_start", StartNode())
        builder.add_node("business",business)
        builder.add_node("atlas_end",EndNode())
        builder.add_edge(START,"atlas_start")
        builder.add_edge("atlas_start","business")
        builder.add_edge("business","atlas_end")
        builder.add_edge("atlas_end",END)
        graph=builder.compile()
        self.assertEqual(graph.invoke({"value":1}),{"value":2})
        result=LangGraphAdapter(graph).execute({"value":1},None,"internal-native-execution")
        self.assertEqual(result.status,"COMPLETE")
        self.assertIn("lifecycle.start",result.events)
        self.assertIn("lifecycle.end",result.events)
