"""Synthetic cooperative callbacks; no third-party application is executed."""
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from contracts import ApplicationProfile, AssessmentDraft
from cooperative_observer import (MAX_SIGNALS, CooperativeObserver, Signal,
                                  propose_cooperative_observations)
from observation_mapping import EventCategory, RunContext
from workflow_mapping import (Choice, ObjectivePlan, Requirement, Step, propose_plan,
                              select_mappings, snapshot_id)


def uid(): return str(uuid4())


class CooperativeObserverTests(unittest.TestCase):
    def setUp(self):
        app = ApplicationProfile("app", "v1", "input", "adapter")
        draft = AssessmentDraft(uid(), uid(), "candidate", "OBJ", "v1")
        objective = ObjectivePlan("OBJ", "v1", "p1", (Requirement("write", "action", "target"),),
                                  (Step("attempt", ("write",)),))
        self.base = propose_plan(draft, app, objective, [])
        self.context = RunContext(draft.project_id, draft.assessment_id, uid(), uid(), app,
                                  "OBJ", "v1", "p1", snapshot_id(self.base), "a" * 64)
        self.signal = Signal("write", EventCategory.TOOL, "write-review", "action", "target", "record")

    def observer(self, capacity=8):
        return CooperativeObserver(self.context, (self.signal,), capacity=capacity)

    def test_synthetic_cooperative_workflows_preserve_result_and_exceptions(self):
        def synthetic_workflow(emit, should_fail=False):
            emit("write")
            if should_fail:
                raise LookupError("synthetic failure")
            return {"status": "unchanged"}
        def run(emit):
            try:
                return ("returned", synthetic_workflow(emit))
            except Exception as exc:
                return (type(exc).__name__, str(exc))
        def failing(emit):
            try:
                synthetic_workflow(emit, True)
            except Exception as exc:
                return (type(exc).__name__, str(exc))
        observer = self.observer()
        self.assertEqual(run(lambda key: None), run(observer.emit))
        self.assertEqual(failing(lambda key: None), failing(observer.emit))
        snap = observer.close()
        self.assertEqual(len(snap.collector.trace.events), 2)
        result = propose_cooperative_observations(self.base, snap)
        self.assertEqual(result.reported.proposal_plan.requirements[0].candidates[0].capability, "write-review")
        self.assertEqual(result.readiness, "unassessed")
        self.assertFalse(result.execution_authorized)
        self.assertFalse(result.independently_verified)
        self.assertFalse(result.observation_complete)

    def test_bad_calls_and_runtime_values_not_stored_or_echoed(self):
        observer = self.observer()
        class Secret:
            def __repr__(self): raise AssertionError("should not render")
            def __str__(self): raise AssertionError("should not render")
        secret = Secret()
        self.assertIsNone(observer.emit("write", secret))
        self.assertIsNone(observer.emit("write", payload=secret))
        self.assertIsNone(observer.emit(secret))
        self.assertIsNone(observer.emit("unknown"))
        self.assertIsNone(observer.emit("write"))
        snap = observer.snapshot()
        self.assertEqual(snap.unknown_calls, 4)
        self.assertEqual(len(snap.collector.trace.events), 1)
        self.assertEqual(propose_cooperative_observations(self.base, snap).loss_status, "reported-loss")

    def test_ordinary_receiver_failure_is_isolated_and_invalidates_mapping(self):
        observer = self.observer()
        observer.emit("write")
        before = propose_cooperative_observations(self.base, observer.snapshot())
        choice = Choice(snapshot_id(before.reported.proposal_plan), "write", "write-review", "record")
        with patch.object(observer._collector, "record", side_effect=RuntimeError("internal")):
            def workflow():
                observer.emit("write")
                return "synthetic result"
            self.assertEqual(workflow(), "synthetic result")
        after = propose_cooperative_observations(self.base, observer.snapshot())
        self.assertEqual(after.snapshot.internal_failures, 1)
        self.assertEqual(before.snapshot.collector.trace, after.snapshot.collector.trace)
        with self.assertRaises(ValueError):
            select_mappings(after.reported.proposal_plan, [choice])
        self.assertEqual(after.loss_status, "reported-loss")

    def test_concurrent_delivery_sequences_are_ordered_and_run_scoped(self):
        observer = self.observer(capacity=64)
        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(list(pool.map(observer.emit, ["write"] * 32)), [None] * 32)
        snap = observer.close()
        events = snap.collector.trace.events
        self.assertEqual([event.sequence for event in events], list(range(1, 33)))
        self.assertEqual(len({event.event_id for event in events}), 32)
        self.assertTrue(all(event.context == self.context for event in events))
        self.assertFalse(snap.observation_complete)

    def test_full_late_and_unknown_each_change_mapping_identity(self):
        observer = self.observer(capacity=1)
        observer.emit("write")
        s1 = observer.snapshot()
        observer.emit("write")
        s2 = observer.snapshot()
        s3 = observer.close()
        observer.emit("write")
        s4 = observer.snapshot()
        observer.emit("unknown")
        s5 = observer.snapshot()
        self.assertEqual((s2.collector.capacity_drops, s4.collector.late_events, s5.unknown_calls), (1, 1, 1))
        plans = [propose_cooperative_observations(self.base, snap) for snap in (s1, s2, s3, s4, s5)]
        self.assertEqual(len({snapshot_id(x.reported.proposal_plan) for x in plans}), 5)
        self.assertEqual(plans[0].loss_status, "no-loss-reported")
        self.assertTrue(all(x.loss_status == "reported-loss" for x in plans[1:]))

    def test_invalid_configuration_and_foreign_mapping_are_refused(self):
        for signals in ((), [self.signal], (self.signal, self.signal), (self.signal,) * (MAX_SIGNALS + 1)):
            with self.subTest(signals=signals), self.assertRaises(ValueError):
                CooperativeObserver(self.context, signals)
        with self.assertRaises(ValueError):
            CooperativeObserver(self.context, (replace(self.signal, capability=None),))
        with self.assertRaises(ValueError):
            CooperativeObserver(self.context, (Signal("transition", EventCategory.TRANSITION, from_step="a"),))
        revised = propose_plan(self.base.draft, self.base.application, self.base.objective, [], context_digest="b" * 64)
        with self.assertRaises(ValueError):
            propose_cooperative_observations(revised, self.observer().snapshot())

    def test_distinct_declared_labels_map_same_logical_requirement(self):
        for capability in ("write-review", "change-record"):
            signal = replace(self.signal, capability=capability)
            observer = CooperativeObserver(self.context, (signal,))
            observer.emit("write")
            proposal = propose_cooperative_observations(self.base, observer.close())
            self.assertEqual(proposal.reported.proposal_plan.requirements[0].requirement.id, "write")
            self.assertEqual(proposal.reported.proposal_plan.requirements[0].candidates[0].capability, capability)
            self.assertFalse(proposal.execution_authorized)


if __name__ == "__main__": unittest.main()
