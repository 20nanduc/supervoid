"""Projection of existing runtime records; never executes an external target."""
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "supervoid-core" / "src"))
sys.path.insert(0, str(ROOT / "packages" / "experimental" / "assessment_contract"))
from contracts import ApplicationProfile, AssessmentDraft
from native_event_mapping import NativeProjection, ToolRule, project_native_events
from observation_mapping import RunContext
from supervoid_engine import Identity, ExecutionRef, ExecutionPhase, ExecutionStatus
from supervoid_engine.runtime import EventRecorder, MAX_EVENTS
from workflow_mapping import Choice, ObjectivePlan, Requirement, Step, propose_plan, select_mappings, snapshot_id


def uid(): return str(uuid4())


class NativeEventMappingTests(unittest.TestCase):
    def setUp(self):
        self.app = ApplicationProfile("example-app", "v1", "input", "adapter")
        self.draft = AssessmentDraft(uid(), uid(), "candidate", "OBJ", "v1")
        self.objective = ObjectivePlan("OBJ", "v1", "p1", (Requirement("write", "action", "target"),),
                                       (Step("attempt", ("write",)),))
        self.base = propose_plan(self.draft, self.app, self.objective, [])
        self.context = RunContext(self.draft.project_id, self.draft.assessment_id, uid(), uid(), self.app,
                                  "OBJ", "v1", "p1", snapshot_id(self.base), "a" * 64)
        self.ref = ExecutionRef(Identity("example-app", "v1", "test", "a" * 64),
                                self.context.run_id, self.context.execution_id, ExecutionPhase.BASELINE)
        self.rule = ToolRule("write_tool", "write-record", "action", "target", "record")

    def record(self, status=ExecutionStatus.COMPLETE, tool="write_tool"):
        recorder = EventRecorder(self.ref)
        recorder.record("lifecycle.start")
        recorder.record("tool.started", tool, "tool-1")
        recorder.record("tool.completed", native_id="tool-1")
        recorder.record("lifecycle.end")
        return recorder.finish(status)

    def test_tool_report_projects_as_unverified_candidate_with_source_ref(self):
        native = self.record()
        result = project_native_events(self.base, self.context, native, (self.rule,))
        projected = result.reported
        self.assertEqual(projected.proposal_plan.requirements[0].candidates[0].capability, "write-record")
        source = next(e for e in native.events if e.kind == "tool.started")
        self.assertEqual(result.source_refs, ((source.event_id, projected.trace.events[0].event_id),))
        self.assertEqual(result.reported, projected)
        self.assertFalse(result.observation_complete)
        self.assertFalse(result.independently_verified)
        self.assertEqual(result.readiness, "unassessed")
        self.assertFalse(result.execution_authorized)

    def test_unmatched_and_completion_only_do_not_invent_capabilities(self):
        native = self.record(tool="different_tool")
        result = project_native_events(self.base, self.context, native, (self.rule,))
        self.assertEqual(result.reported.trace.events, ())
        self.assertEqual(result.source_refs, ())
        self.assertEqual(result.reported.proposal_plan.requirements[0].candidates, ())

    def test_foreign_context_or_invalid_rules_rejected(self):
        native = self.record()
        contexts = (replace(self.context, run_id=uid()), replace(self.context, execution_id=uid()),
                    replace(self.context, application=replace(self.app, release="v2")),
                    replace(self.context, workflow_fingerprint="b" * 64))
        for context in contexts:
            with self.subTest(context=context), self.assertRaises(ValueError):
                project_native_events(self.base, context, native, (self.rule,))
        for rules in ((), [self.rule], (self.rule, self.rule)):
            with self.subTest(rules=rules), self.assertRaises(ValueError):
                project_native_events(self.base, self.context, native, rules)

    def test_project_and_assessment_are_caller_assertions_not_in_native_reference(self):
        native = self.record()
        other_draft = replace(self.draft, project_id=uid(), assessment_id=uid())
        other_base = propose_plan(other_draft, self.app, self.objective, [])
        other_context = replace(self.context, project_id=other_draft.project_id,
                                assessment_id=other_draft.assessment_id, plan_snapshot_id=snapshot_id(other_base))
        result = project_native_events(other_base, other_context, native, (self.rule,))
        self.assertFalse(result.independently_verified)
        self.assertFalse(result.execution_authorized)

    def test_rule_and_native_status_changes_stale_prior_choices(self):
        native = self.record()
        first = project_native_events(self.base, self.context, native, (self.rule,))
        choice = Choice(snapshot_id(first.reported.proposal_plan), "write", "write-record", "record")
        changed_native = replace(native, status=ExecutionStatus.ERROR)
        changed = NativeProjection(self.base, self.context, changed_native, (self.rule,), first.event_ids)
        with self.assertRaises(ValueError): select_mappings(changed.reported.proposal_plan, [choice])
        changed_rule = replace(self.rule, resource_ref="other-record")
        changed = NativeProjection(self.base, self.context, native, (changed_rule,), first.event_ids)
        with self.assertRaises(ValueError): select_mappings(changed.reported.proposal_plan, [choice])
        self.assertFalse(changed.execution_authorized)

    def test_truncation_and_gaps_are_visible_and_never_verified(self):
        recorder = EventRecorder(self.ref)
        recorder.record("lifecycle.start")
        for i in range(MAX_EVENTS + 1):
            recorder.record("tool.started", "unmapped", str(i))
        native = recorder.finish(ExecutionStatus.COMPLETE)
        result = project_native_events(self.base, self.context, native, (self.rule,))
        self.assertTrue(result.source_truncated)
        self.assertFalse(result.independently_verified)
        normal = self.record()
        gaps = replace(normal, events=tuple(e for e in normal.events if e.sequence != 2))
        result = project_native_events(self.base, self.context, gaps, (self.rule,))
        self.assertTrue(result.native_sequence_gaps)
        self.assertFalse(result.observation_complete)

    def test_overflow_and_invalid_event_ids_fail_closed(self):
        recorder = EventRecorder(self.ref)
        recorder.record("lifecycle.start")
        for i in range(513): recorder.record("tool.started", "write_tool", str(i))
        recorder.record("lifecycle.end")
        native = recorder.finish(ExecutionStatus.COMPLETE)
        with self.assertRaises(ValueError): project_native_events(self.base, self.context, native, (self.rule,))
        ordinary = self.record()
        for ids in ((), ("bad-id",), (uid(), uid())):
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                NativeProjection(self.base, self.context, ordinary, (self.rule,), ids)


if __name__ == "__main__": unittest.main()
