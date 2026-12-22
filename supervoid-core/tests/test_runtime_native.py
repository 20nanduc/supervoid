"""Pinned native framework qualification, synthetic deterministic graphs only."""
import unittest
from importlib.util import find_spec
from typing import TypedDict
from uuid import uuid4

from supervoid_engine import Identity, ExecutionRef, ExecutionPhase, ExecutionStatus
from supervoid_engine.integrations.langgraph import LangGraphAdapter, StartNode, EndNode

@unittest.skipUnless(find_spec("langgraph"), "Pinned LangGraph dependency unavailable")
class NativeRuntimeTests(unittest.TestCase):
    def ref(self):
        return ExecutionRef(Identity("native-fixture", "1", "test"),
                            "native-fixture-run", str(uuid4()), ExecutionPhase.BASELINE)

    def test_native_config_checkpoint_callback_and_effect_fidelity(self):
        from langgraph.graph import StateGraph, START, END
        from langgraph.checkpoint.memory import InMemorySaver
        from langchain_core.runnables import RunnableConfig
        from langchain_core.callbacks import BaseCallbackHandler
        from langchain_core.tools import tool

        class State(TypedDict):
            value: int

        effects = []
        class UserCallback(BaseCallbackHandler):
            def on_tool_end(self, output, **kwargs):
                effects.append(("callback",output))

        @tool
        def increment(value: int) -> int:
            """Increment a synthetic integer."""
            return value + 1

        def business(state: State, config: RunnableConfig):
            value = increment.invoke({"value":state["value"]}, config=config)
            effects.append(("business",value,config["configurable"]["fixture_flag"]))
            return {"value":value}

        builder = StateGraph(State)
        builder.add_node("atlas_start", StartNode())
        builder.add_node("business", business)
        builder.add_node("atlas_end", EndNode())
        builder.add_edge(START,"atlas_start")
        builder.add_edge("atlas_start","business")
        builder.add_edge("business","atlas_end")
        builder.add_edge("atlas_end",END)
        graph = builder.compile(checkpointer=InMemorySaver())
        callback = UserCallback()
        config = {"configurable":{"thread_id":"normal-thread","fixture_flag":"kept"},
                  "callbacks":[callback], "metadata":{"fixture":"kept"}, "tags":["fixture"]}
        data = {"value":2}
        normal = graph.invoke(data, config=config)
        expected = list(effects)
        effects.clear()
        ref = self.ref()
        result = LangGraphAdapter(graph).execute(data, config, ref)
        self.assertEqual(result.status, ExecutionStatus.COMPLETE)
        self.assertEqual(effects,expected)
        self.assertEqual(normal,{"value":3})
        self.assertEqual(graph.get_state({"configurable":{"thread_id":"normal-thread"}}).values,normal)
        self.assertEqual(graph.get_state({"configurable":{"thread_id":ref.execution_id}}).values,normal)
        self.assertEqual(data,{"value":2})
        self.assertEqual(config["configurable"],{"thread_id":"normal-thread","fixture_flag":"kept"})
        self.assertEqual(config["metadata"],{"fixture":"kept"})
        self.assertEqual(config["tags"],["fixture"])
        self.assertEqual(config["callbacks"],[callback])
        self.assertTrue(any(e.kind=="node.started" and e.component_id=="business" for e in result.events))
        self.assertTrue(any(e.kind=="tool.completed" for e in result.events))
        self.assertEqual(result.events[-1].kind,"execution.finalized")

    def test_native_interrupt_error_and_missing_end(self):
        from langgraph.graph import StateGraph, START, END
        from langgraph.checkpoint.memory import InMemorySaver
        from langgraph.types import interrupt
        class State(TypedDict):
            value:int
        for mode,status in (("interrupt",ExecutionStatus.INTERRUPTED),
                            ("error",ExecutionStatus.ERROR),
                            ("missing-end",ExecutionStatus.INCOMPLETE)):
            with self.subTest(mode=mode):
                def business(state):
                    if mode=="interrupt":
                        interrupt("synthetic pause")
                    if mode=="error":
                        raise ValueError("synthetic failure")
                    return {"value":state["value"]}
                b=StateGraph(State)
                b.add_node("atlas_start",StartNode())
                b.add_node("business",business)
                b.add_edge(START,"atlas_start")
                b.add_edge("atlas_start","business")
                b.add_edge("business",END)
                graph=b.compile(checkpointer=InMemorySaver())
                result=LangGraphAdapter(graph).execute({"value":1},None,self.ref())
                self.assertEqual(result.status,status)
                self.assertEqual(result.events[-1].kind,"execution.finalized")
                self.assertEqual(sum(e.kind=="execution.finalized" for e in result.events),1)
                self.assertNotIn("synthetic failure",repr(result))
                self.assertNotIn("synthetic pause",repr(result))
