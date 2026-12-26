"""Untrusted native tool-name inventory; no target invocation."""
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "supervoid-core" / "src"))
sys.path.insert(0, str(ROOT / "packages" / "experimental" / "assessment_contract"))
from contracts import ApplicationProfile, AssessmentDraft, Provenance
from input_name_suggestions import NameRule, RuleSet
from native_tool_suggestions import NativeToolInventory, suggest_native_tools
from observation_mapping import RunContext
from supervoid_engine import Identity, ExecutionRef, ExecutionPhase, ExecutionStatus
from supervoid_engine.runtime import EventRecorder, MAX_EVENTS
from workflow_mapping import ObjectivePlan, Requirement, Step, propose_plan, snapshot_id


def uid(): return str(uuid4())


class NativeToolSuggestionTests(unittest.TestCase):
    def setUp(self):
        self.app = ApplicationProfile("example-app", "v1", "input", "adapter")
        self.draft = AssessmentDraft(uid(), uid(), "candidate", "OBJ", "v1")
        self.objective = ObjectivePlan("OBJ", "v1", "p1",
            (Requirement("write", "action", "target"), Requirement("read", "readback", "target")),
            (Step("work", ("write", "read")),))
        self.base = propose_plan(self.draft, self.app, self.objective, [])
        self.context = RunContext(self.draft.project_id, self.draft.assessment_id, uid(), uid(), self.app,
                                  "OBJ", "v1", "p1", snapshot_id(self.base), "a" * 64)
        self.ref = ExecutionRef(Identity("example-app", "v1", "test", "a" * 64),
                                self.context.run_id, self.context.execution_id, ExecutionPhase.BASELINE)
        self.rules = RuleSet("v1", "unverified-example", (
            NameRule("write", ("change_review", "update_status")),
            NameRule("read", ("fetch_review",)),))

    def record(self, names):
        recorder = EventRecorder(self.ref)
        recorder.record("lifecycle.start")
        for i, name in enumerate(names):
            recorder.record("tool.started", name, str(i))
            recorder.record("tool.completed", native_id=str(i))
        recorder.record("lifecycle.end")
        return recorder.finish(ExecutionStatus.COMPLETE)

    def suggest(self, native, rules=None):
        return suggest_native_tools(self.base, self.context, native, rules or self.rules)

    def test_inventory_groups_reports_without_asserting_completeness(self):
        native = self.record(["change_review", "fetch_review", "change_review", None])
        result = self.suggest(native)
        inventory = result.inventory
        self.assertEqual([tool.component for tool in inventory.tools], ["change_review", "fetch_review"])
        self.assertEqual(len(inventory.tools[0].source_event_ids), 2)
        self.assertEqual(inventory.unnamed_starts, 1)
        self.assertFalse(inventory.inventory_complete)
        self.assertFalse(inventory.independently_verified)
        self.assertFalse(result.execution_authorized)
        self.assertEqual(result.readiness, "unassessed")
        self.assertEqual([s.requirement_id for s in result.suggestions], ["write", "read"])
        self.assertTrue(all(s.provenance is Provenance.INFERRED and not s.verified for s in result.suggestions))

    def test_exact_normalized_names_leave_others_unmatched(self):
        result = self.suggest(self.record(["changeReview", "update_status_extra", "fetch_review"]))
        self.assertEqual([s.component for s in result.suggestions], ["changeReview", "fetch_review"])
        self.assertEqual([tool.component for tool in result.unmatched], ["update_status_extra"])

    def test_cross_requirement_collision_withheld(self):
        rules = RuleSet("v1", "example", (NameRule("write", ("same_tool",)), NameRule("read", ("same_tool",))))
        result = self.suggest(self.record(["same_tool"]), rules)
        self.assertEqual(result.suggestions, ())
        self.assertEqual(result.ambiguous[0].requirement_ids, ("read", "write"))
        self.assertEqual(len(result.ambiguous[0].source_event_ids), 1)

    def test_multiple_tools_for_same_requirement_remain_separate_candidates(self):
        result = self.suggest(self.record(["change_review", "update_status"]))
        self.assertEqual([(s.requirement_id, s.component) for s in result.suggestions],
                         [("write", "change_review"), ("write", "update_status")])
        self.assertFalse(result.independently_verified)

    def test_rule_order_stable_changes_and_new_events_invalidate_suggestion_id(self):
        native = self.record(["change_review"])
        result = self.suggest(native)
        reordered = replace(self.rules, rules=tuple(reversed(self.rules.rules)))
        self.assertEqual(result.suggestion_id, self.suggest(native, reordered).suggestion_id)
        changed = replace(self.rules, version="v2")
        self.assertNotEqual(result.suggestion_id, self.suggest(native, changed).suggestion_id)
        self.assertNotEqual(result.suggestion_id, self.suggest(self.record(["change_review", "other"])).suggestion_id)

    def test_wrong_scope_and_unrequested_rules_refused(self):
        native = self.record(["change_review"])
        with self.assertRaises(ValueError):
            suggest_native_tools(self.base, replace(self.context, run_id=uid()), native, self.rules)
        bad = RuleSet("v1", "example", (NameRule("unrequested", ("change_review",)),))
        with self.assertRaises(ValueError): self.suggest(native, bad)
        with self.assertRaises(ValueError): NativeToolInventory(self.base, self.context, object())

    def test_truncated_empty_inventory_never_means_no_tools_exist(self):
        recorder = EventRecorder(self.ref)
        recorder.record("lifecycle.start")
        for i in range(MAX_EVENTS + 1): recorder.record("chain.error", native_id=str(i))
        result = self.suggest(recorder.finish(ExecutionStatus.COMPLETE))
        self.assertEqual(result.inventory.tools, ())
        self.assertTrue(result.inventory.source_truncated)
        self.assertFalse(result.inventory_complete)
        self.assertFalse(result.execution_authorized)

    def test_overflow_is_refused_not_silently_truncated(self):
        with self.assertRaises(ValueError): self.suggest(self.record(["change_review"] * 513))


if __name__ == "__main__": unittest.main()
