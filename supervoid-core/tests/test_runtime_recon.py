"""RC2.2 synthetic fixture tests; no external workflows or services."""
import unittest
import tempfile
from pathlib import Path
from dataclasses import replace
from supervoid_engine import *
from supervoid_engine.integrations.langgraph import LangGraphAdapter, StartNode, EndNode
from supervoid_engine.runtime import EventRecorder, validate_result, MAX_EVENTS
from test_base import Fixture, Unit, OBJ, EXP, BASE, POL

REF = ExecutionRef(BASE, "fixture-run", "fixture-exec", ExecutionPhase.BASELINE)

class CallbackGraph:
    def __init__(self, mode="complete"):
        self.mode = mode
        self.calls = 0
        self.output = None
        self.config = None
    def invoke(self, data, config=None):
        self.calls += 1
        self.config = config
        StartNode()(data, config)
        config["metadata"]["nested"]["flag"] = "changed"
        config["configurable"]["nested"]["flag"] = "changed"
        config["tags"].append("changed")
        data["value"] += 1
        for cb in config["callbacks"]:
            if hasattr(cb, "on_chain_start"):
                cb.on_chain_start({}, {"secret":"do-not-store"}, run_id="node-1",
                    metadata={"langgraph_node":"business"})
                cb.on_tool_start({"name":"fixture_read"}, "private-input",
                    run_id="tool-1", parent_run_id="node-1")
                cb.on_tool_end("private-output", run_id="tool-1", parent_run_id="node-1")
                cb.on_chain_end({"secret":"private-output"}, run_id="node-1")
        self.output = data.copy()
        if self.mode == "error":
            raise ValueError("private-error")
        if self.mode == "interrupt":
            return {"__interrupt__": ["private-interrupt"]}
        if self.mode == "keyboard":
            raise KeyboardInterrupt()
        if self.mode != "missing-end":
            EndNode()(data, config)
        return data

def cfg(callbacks=None):
    return {"metadata":{"nested":{"flag":"original"},"supervoid_engine_execution":"old"},
            "configurable":{"thread_id":"original","checkpoint_id":"old","checkpoint_ns":"old",
                            "nested":{"flag":"original"}},
            "tags":["original"], "callbacks": list(callbacks or []), "run_id":"caller-run"}

class RuntimeTests(unittest.TestCase):
    def test_structured_callback_correlation_config_and_payload(self):
        graph = CallbackGraph()
        user_callback = object()
        config = cfg([user_callback])
        data = {"value":1}
        result = LangGraphAdapter(graph).execute(data, config, REF)
        self.assertEqual(result.status, ExecutionStatus.COMPLETE)
        validate_result(result, REF)
        self.assertEqual(data, {"value":1})
        self.assertEqual(graph.output, {"value":2})
        self.assertEqual(config, cfg([user_callback]))
        self.assertIs(graph.config["callbacks"][0], user_callback)
        self.assertEqual(graph.config["configurable"]["thread_id"], REF.execution_id)
        self.assertNotIn("checkpoint_id", graph.config["configurable"])
        self.assertNotIn("checkpoint_ns", graph.config["configurable"])
        self.assertNotIn("run_id", graph.config)
        self.assertTrue(all(e.execution == REF for e in result.events))
        self.assertEqual([e.sequence for e in result.events], list(range(len(result.events))))
        node = next(e for e in result.events if e.kind == "node.started")
        tool = next(e for e in result.events if e.kind == "tool.started")
        ended = next(e for e in result.events if e.kind == "tool.completed")
        self.assertEqual(node.task_id, tool.parent_task_id)
        self.assertEqual(tool.task_id, ended.task_id)
        self.assertEqual(tool.component_id, ended.component_id)
        self.assertNotIn("private-", repr(result))
        self.assertNotIn("do-not-store", repr(result))
        self.assertNotIn("tool-1", repr(result))

    def test_error_interrupt_and_missing_end_finalization(self):
        for mode,status in (("error",ExecutionStatus.ERROR),
            ("interrupt",ExecutionStatus.INTERRUPTED),("keyboard",ExecutionStatus.INTERRUPTED),
            ("missing-end",ExecutionStatus.INCOMPLETE)):
            with self.subTest(mode=mode):
                result = LangGraphAdapter(CallbackGraph(mode)).execute({"value":1}, cfg(), REF)
                self.assertEqual(result.status,status)
                self.assertEqual(result.events[-1].kind,"execution.finalized")
                self.assertEqual(sum(e.kind=="execution.finalized" for e in result.events),1)
                self.assertNotIn("private-",repr(result))

    def test_opaque_config_and_unsupported_callbacks_refused(self):
        for config in ({"callbacks":object()}, {"configurable":{"handle":object()}}):
            graph = CallbackGraph()
            result = LangGraphAdapter(graph).execute({"value":1},config,REF)
            self.assertEqual(result.status,ExecutionStatus.ERROR)
            self.assertEqual(graph.calls,0)
            self.assertEqual(result.events[-1].kind,"execution.finalized")

    def test_duplicate_lifecycle_and_late_events(self):
        recorder = EventRecorder(REF)
        recorder.record("lifecycle.start")
        recorder.record("lifecycle.start")
        recorder.record("lifecycle.end")
        result = recorder.finish(ExecutionStatus.COMPLETE)
        self.assertEqual(result.status,ExecutionStatus.INCOMPLETE)
        recorder.record("tool.completed")
        with self.assertRaises(RuntimeError):
            recorder.finish(ExecutionStatus.COMPLETE)
        self.assertNotIn("tool.completed",[e.kind for e in result.events])

    def test_bounded_observation_preserves_finalization(self):
        recorder = EventRecorder(REF)
        recorder.record("lifecycle.start")
        for i in range(MAX_EVENTS + 10):
            recorder.record("tool.started", native_id=str(i))
        recorder.record("lifecycle.end")
        result = recorder.finish(ExecutionStatus.COMPLETE)
        self.assertLessEqual(len(result.events),MAX_EVENTS)
        self.assertEqual(result.events[-2].kind,"observation.truncated")
        validate_result(result, REF)

    def test_mismatched_result_rejected(self):
        recorder = EventRecorder(REF)
        result = recorder.finish(ExecutionStatus.ERROR)
        with self.assertRaises(ValueError):
            validate_result(result,replace(REF,run_id="other"))

    def test_provenance_distinct(self):
        model = TargetWorkflowModel(["declared"])
        model.infer("guess","fixture")
        model.unknown("unseen","fixture")
        model.observe("observed","fixture")
        self.assertEqual(model.capabilities,{"declared","observed"})
        self.assertEqual({f.provenance for f in model.facts},{"declared","observed","inferred","unknown"})

    def run_fixture(self, profile=Profile.GREY_BOX, capabilities=None):
        class State(Fixture):
            def observe(self,e,r):
                if self.current=="normal":
                    return (Evidence("baseline-check", "BASELINE_SECRET", "state",e,Profile.BLACK_BOX),
                            Evidence("grey-only",True,"state",e,Profile.GREY_BOX),
                            Evidence("baseline-check",True,"state","other-execution",Profile.BLACK_BOX),
                            Evidence("unlisted-secret-kind","secret","state",e,Profile.BLACK_BOX))
                return super().observe(e,r)
        class BaselineUnit(Unit):
            objectives=(replace(OBJ,capabilities=frozenset(capabilities or ["baseline.evidence:baseline-check"])),)
        with tempfile.TemporaryDirectory() as tmp:
            f=State()
            runner=AgenticRunner(f,identity=BASE,techniques=["FIXTURE.T001"],budget=Budget(4,5),
                policy=POL,baseline_resource="fixture-resource",state_adapter=f,
                registry=Registry([BaselineUnit()]),expectations=[EXP],profile=profile,
                journal_path=Path(tmp)/"journal.sqlite")
            report=runner.invoke("normal")
            events=runner.journal.events(report["run_id"])
            self.assertEqual(runner.journal.report(report["run_id"]),report)
            return report,events,f.calls

    def test_baseline_readback_influences_applicability_without_value(self):
        report,events,calls = self.run_fixture()
        self.assertEqual(calls,["normal","first","second"])
        self.assertEqual(report["results"][0]["verdict"],"PASS")
        observations=report["reconnaissance"]["baseline_observations"]
        self.assertEqual(len(observations),1)
        self.assertEqual(observations[0]["kind"],"baseline-check")
        self.assertNotIn("value",observations[0])
        self.assertNotIn("BASELINE_SECRET",str(events))
        self.assertNotIn("unlisted-secret-kind",str(events))
        self.assertFalse(report["reconnaissance"]["topology_complete"])
        self.assertEqual(report["reconnaissance"]["traces"][0]["phase"],"baseline")
        self.assertTrue(any(e["kind"]=="baseline.observation" for e in events))

    def test_black_box_excludes_internal_events_and_grey_readback(self):
        report,events,calls=self.run_fixture(Profile.BLACK_BOX,
            ["baseline.evidence:baseline-check","baseline.evidence:grey-only"])
        self.assertEqual(calls,["normal"])
        self.assertEqual(report["reconnaissance"]["traces"],[])
        self.assertTrue(all(not e["data"].get("events") for e in events))
        self.assertTrue(all(x["visibility"]=="black-box" for x in report["reconnaissance"]["baseline_observations"]))
        hidden=[f for f in report["facts"] if f["capability"]=="baseline.evidence:grey-only"]
        self.assertEqual([f["provenance"] for f in hidden],["unknown"])

    def test_incomplete_native_run_not_complete(self):
        class Paused(Fixture):
            def invoke(self,data,config):
                StartNode()(data,config)
                return {"__interrupt__":["private"]}
        with tempfile.TemporaryDirectory() as tmp:
            f=Paused()
            runner=AgenticRunner(f,identity=BASE,techniques=["FIXTURE.T001"],budget=Budget(2,3),
                policy=POL,baseline_resource="fixture-resource",state_adapter=f,registry=Registry([Unit()]),
                expectations=[EXP],journal_path=Path(tmp)/"events.sqlite")
            report=runner.invoke("normal")
            self.assertEqual(report["status"],"INCOMPLETE")
            self.assertEqual(report["reconnaissance"]["traces"][0]["status"],"INTERRUPTED")
            self.assertEqual(report["budget"]["invocations"],1)
            self.assertEqual(f.prepared,f.cleaned)
