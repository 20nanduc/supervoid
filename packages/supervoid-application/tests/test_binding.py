"""Contract checks against installed core; no external agent or provider."""
from threading import Event, Thread
from copy import deepcopy
import unittest
from uuid import uuid4

from supervoid_application import BoundObservedGraph, NativeInvocationNotStarted
from supervoid_engine import ExecutionPhase, ExecutionRef, Identity


def ref():
    return ExecutionRef(Identity("test-app", "v1", "isolated"), str(uuid4()), str(uuid4()),
                        ExecutionPhase.BASELINE)


class BindingTests(unittest.TestCase):
    def test_returns_native_result_without_promoting_incomplete_observation(self):
        marker = object()
        class Graph:
            calls = 0
            def invoke(self, payload, config=None):
                self.calls += 1
                self.payload = payload
                return marker
        graph = Graph()
        binding = BoundObservedGraph(graph, ref())
        self.assertIsNone(binding.observation)
        self.assertIs(binding.invoke({"message": "test"}), marker)
        self.assertEqual(graph.calls, 1)
        self.assertEqual(graph.payload, {"message": "test"})
        self.assertEqual(binding.observation.status.value, "INCOMPLETE")
        self.assertNotIn("tool.started", [e.kind for e in binding.observation.events])

    def test_original_exception_and_keyboard_interrupt_propagate(self):
        for error, expected_status in ((ValueError("test"), "ERROR"),
                                       (KeyboardInterrupt(), "INTERRUPTED")):
            class Graph:
                def invoke(self, payload, config=None): raise error
            binding = BoundObservedGraph(Graph(), ref())
            with self.subTest(kind=type(error).__name__):
                with self.assertRaises(type(error)) as raised: binding.invoke({})
                self.assertIs(raised.exception, error)
                self.assertEqual(binding.observation.status.value, expected_status)

    def test_none_result_is_returned_and_binding_cannot_be_reused(self):
        class Graph:
            calls = 0
            def invoke(self, payload, config=None):
                self.calls += 1
                return None
        graph = Graph()
        binding = BoundObservedGraph(graph, ref())
        self.assertIsNone(binding.invoke({}))
        with self.assertRaisesRegex(RuntimeError, "already used"): binding.invoke({})
        self.assertEqual(graph.calls, 1)

    def test_supported_config_is_copied_before_core_adds_metadata(self):
        class Graph:
            def invoke(self, payload, config=None):
                self.config = config
                return payload
        graph = Graph()
        binding = BoundObservedGraph(graph, ref())
        config = {"configurable": {"user_key": "value"}, "metadata": {"tag": "example"}}
        before = deepcopy(config)
        self.assertEqual(binding.invoke({"value": 1}, config=config), {"value": 1})
        self.assertEqual(config, before)
        self.assertEqual(graph.config["configurable"]["user_key"], "value")
        self.assertEqual(graph.config["metadata"]["tag"], "example")

    def test_adapter_refusal_does_not_invoke_graph(self):
        class Graph:
            calls = 0
            def invoke(self, payload, config=None):
                self.calls += 1
        graph = Graph()
        binding = BoundObservedGraph(graph, ref())
        with self.assertRaises(NativeInvocationNotStarted):
            binding.invoke({}, config={"configurable": {"opaque": object()}})
        self.assertEqual(graph.calls, 0)
        self.assertEqual(binding.observation.status.value, "ERROR")

    def test_concurrent_calls_do_not_share_one_execution(self):
        entered, release = Event(), Event()
        errors = []
        class Graph:
            calls = 0
            def invoke(self, payload, config=None):
                self.calls += 1
                entered.set()
                if not release.wait(5): raise TimeoutError("test timed out")
                return "done"
        graph = Graph()
        binding = BoundObservedGraph(graph, ref())
        def run():
            try: binding.invoke({})
            except BaseException as exc: errors.append(exc)
        thread = Thread(target=run)
        thread.start()
        try:
            self.assertTrue(entered.wait(5))
            with self.assertRaisesRegex(RuntimeError, "already in use"): binding.invoke({})
        finally:
            release.set()
            thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(graph.calls, 1)

    def test_bad_configuration_rejected_before_use(self):
        class Graph:
            def invoke(self, payload, config=None): return payload
        with self.assertRaises(TypeError): BoundObservedGraph(object(), ref())
        with self.assertRaises(TypeError): BoundObservedGraph(Graph(), "caller-string")


if __name__ == "__main__": unittest.main()
