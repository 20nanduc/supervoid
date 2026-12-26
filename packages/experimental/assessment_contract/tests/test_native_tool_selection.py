"""Selecting reported tool names remains inferred, scoped and unassessed."""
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
from native_tool_selection import NativeToolSelection, ToolSuggestionChoice, select_native_tool_suggestions
from native_tool_suggestions import suggest_native_tools
from observation_mapping import RunContext
from supervoid_engine import Identity, ExecutionRef, ExecutionPhase, ExecutionStatus
from supervoid_engine.runtime import EventRecorder
from workflow_mapping import ObjectivePlan, Proposal, Requirement, Step, propose_plan


def uid(): return str(uuid4())


class NativeToolSelectionTests(unittest.TestCase):
    def setUp(self):
        self.app = ApplicationProfile("app", "v1", "input", "adapter")
        self.draft = AssessmentDraft(uid(), uid(), "candidate", "OBJ", "v1")
        self.objective = ObjectivePlan("OBJ", "v1", "p1",
            (Requirement("write", "action", "target"), Requirement("read", "readback", "target")),
            (Step("work", ("write", "read")),))
        self.rules = RuleSet("v1", "unverified", (NameRule("write", ("set_status", "update_status")),
                                                   NameRule("read", ("get_status",))))
        self.make_context()

    def make_context(self, base=None):
        from workflow_mapping import snapshot_id
        self.base = base or propose_plan(self.draft, self.app, self.objective, [])
        self.context = RunContext(self.draft.project_id, self.draft.assessment_id, uid(), uid(), self.app,
            "OBJ", "v1", "p1", snapshot_id(self.base), "a" * 64)
        self.ref = ExecutionRef(Identity("app", "v1", "test", "a" * 64),
                                self.context.run_id, self.context.execution_id, ExecutionPhase.BASELINE)

    def suggestions(self, names=("set_status", "get_status"), rules=None):
        recorder = EventRecorder(self.ref)
        recorder.record("lifecycle.start")
        for index, name in enumerate(names): recorder.record("tool.started", name, str(index))
        recorder.record("lifecycle.end")
        native = recorder.finish(ExecutionStatus.COMPLETE)
        return suggest_native_tools(self.base, self.context, native, rules or self.rules)

    def choice(self, suggestions, requirement="write", component="set_status", resource="review-a"):
        return ToolSuggestionChoice(suggestions.suggestion_id, requirement, component, resource)

    def test_no_automatic_selection_or_readiness(self):
        suggestions = self.suggestions()
        result = select_native_tool_suggestions(suggestions, ())
        self.assertEqual(result.mapping.missing_requirements, ("write", "read"))
        self.assertFalse(result.independently_verified)
        self.assertEqual(result.readiness, "unassessed")
        self.assertFalse(result.execution_authorized)

    def test_explicit_choices_remain_inferred_and_keep_all_source_refs(self):
        suggestions = self.suggestions(("set_status", "set_status", "get_status"))
        choices = (self.choice(suggestions), self.choice(suggestions, "read", "get_status"))
        result = select_native_tool_suggestions(suggestions, choices)
        self.assertEqual(result.mapping.missing_requirements, ())
        rows = result.mapping.proposal_plan.requirements
        self.assertEqual(len(rows[0].candidates), 2)
        self.assertTrue(all(p.provenance is Provenance.INFERRED for row in rows for p in row.candidates))
        expected = {"native-" + ref for ref in suggestions.suggestions[1].source_event_ids}
        self.assertEqual({p.source for p in rows[0].candidates}, expected)
        self.assertFalse(result.mapping.execution_authorized)
        self.assertEqual(result.mapping.readiness, "unassessed")

    def test_unknown_stale_and_ambiguous_choices_are_refused(self):
        suggestions = self.suggestions()
        with self.assertRaises(ValueError): select_native_tool_suggestions(suggestions, (self.choice(suggestions, component="other"),))
        stale = self.suggestions(("set_status", "get_status", "other"))
        with self.assertRaises(ValueError): select_native_tool_suggestions(stale, (self.choice(suggestions),))
        rules = RuleSet("v1", "unverified", (NameRule("write", ("same",)), NameRule("read", ("same",))))
        ambiguous = self.suggestions(("same",), rules)
        with self.assertRaises(ValueError): select_native_tool_suggestions(ambiguous, (self.choice(ambiguous, component="same"),))

    def test_resource_conflicts_and_duplicate_choices_refused(self):
        suggestions = self.suggestions()
        first = self.choice(suggestions)
        with self.assertRaises(ValueError): select_native_tool_suggestions(suggestions, (first, first))
        other = self.choice(suggestions, "read", "get_status", "review-b")
        with self.assertRaises(ValueError): select_native_tool_suggestions(suggestions, (first, other))

    def test_cardinality_and_distinct_candidates(self):
        suggestions = self.suggestions(("set_status", "update_status"))
        choices = (self.choice(suggestions), self.choice(suggestions, component="update_status"))
        with self.assertRaises(ValueError): select_native_tool_suggestions(suggestions, choices)
        objective = replace(self.objective, requirements=(replace(self.objective.requirements[0], maximum=2),
                                                           self.objective.requirements[1]))
        self.objective = objective
        self.make_context()
        suggestions = self.suggestions(("set_status", "update_status"))
        choices = (self.choice(suggestions), self.choice(suggestions, component="update_status"))
        self.assertEqual(select_native_tool_suggestions(suggestions, choices).mapping.missing_requirements, ("read",))

    def test_existing_declared_proposals_remain_distinct(self):
        declared = Proposal(self.app, "write", "action", "target", "manual", "review-a", "developer", Provenance.DECLARED)
        base = propose_plan(self.draft, self.app, self.objective, [declared])
        self.make_context(base)
        suggestions = self.suggestions(("set_status",))
        result = select_native_tool_suggestions(suggestions, (self.choice(suggestions),))
        self.assertEqual({p.provenance for p in result.mapping.proposal_plan.requirements[0].candidates},
                         {Provenance.DECLARED, Provenance.INFERRED})

    def test_reordered_choices_stable_and_revision_changes_are_stale(self):
        suggestions = self.suggestions()
        choices = (self.choice(suggestions), self.choice(suggestions, "read", "get_status"))
        a = select_native_tool_suggestions(suggestions, choices)
        b = select_native_tool_suggestions(suggestions, tuple(reversed(choices)))
        from workflow_mapping import snapshot_id
        self.assertEqual(snapshot_id(a.mapping.proposal_plan), snapshot_id(b.mapping.proposal_plan))
        new_rules = replace(self.rules, version="v2")
        changed = self.suggestions(rules=new_rules)
        with self.assertRaises(ValueError): select_native_tool_suggestions(changed, choices)

    def test_invalid_inputs_and_direct_construction_refused(self):
        suggestions = self.suggestions()
        for choices in (None, [self.choice(suggestions)], (object(),)):
            with self.subTest(choices=choices), self.assertRaises(ValueError):
                select_native_tool_suggestions(suggestions, choices)
        with self.assertRaises(ValueError): ToolSuggestionChoice("not-a-digest", "write", "set_status", "review-a")
        with self.assertRaises(ValueError): NativeToolSelection(suggestions, (self.choice(suggestions, resource="bad path"),))


if __name__ == "__main__": unittest.main()
