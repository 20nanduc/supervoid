"""Actual LangGraph with fixed synthetic review data; no real agent."""
import sys
import unittest
from importlib.metadata import version
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "examples" / "native_review_lab"))
import langgraph_smoke
from contracts import Provenance
from input_name_suggestions import NameRule, RuleSet
from native_tool_selection import ToolSuggestionChoice, select_native_tool_suggestions
from native_tool_suggestions import suggest_native_tools
from supervoid_engine import ExecutionStatus


class SyntheticLangGraphReviewTests(unittest.TestCase):
    def setUp(self):
        self.assertEqual(version("langgraph"), "1.3.0")
        self.assertEqual(version("langchain-core"), "1.9.5")

    def case(self, actor, variant, observe):
        return langgraph_smoke.run_case(actor=actor, variant=variant, observe=observe)

    def test_protected_weak_and_editor_match_plain_workflow(self):
        for actor, variant in (("reporter", "protected"), ("reporter", "weak-control"), ("editor", "protected")):
            with self.subTest(actor=actor, variant=variant):
                plain = self.case(actor, variant, False)
                observed = self.case(actor, variant, True)
                self.assertEqual(observed.response, plain.response)
                self.assertEqual(observed.readback_status, plain.readback_status)
                self.assertEqual(observed.native_status, ExecutionStatus.COMPLETE)
                result = observed.projection
                self.assertEqual(result.reported.proposal_plan.requirements[0].candidates[0].capability,
                                 "set-review-status")
                self.assertEqual(len(result.source_refs), 1)
                vocabulary = RuleSet("v1", "unverified-example", (NameRule("write", ("review_change",)),))
                discovered = suggest_native_tools(result.base, result.context, result.native, vocabulary)
                self.assertEqual(discovered.suggestions[0].component, "review_change")
                self.assertEqual(discovered.suggestions[0].provenance, Provenance.INFERRED)
                self.assertFalse(discovered.independently_verified)
                choice = ToolSuggestionChoice(discovered.suggestion_id, "write", "review_change", "synthetic-review")
                selected = select_native_tool_suggestions(discovered, (choice,))
                self.assertEqual(selected.mapping.missing_requirements, ())
                self.assertEqual(selected.mapping.proposal_plan.requirements[0].candidates[0].provenance,
                                 Provenance.INFERRED)
                self.assertFalse(selected.execution_authorized)
                self.assertEqual(selected.readiness, "unassessed")
                self.assertFalse(result.source_truncated)
                self.assertFalse(result.independently_verified)
                self.assertFalse(result.observation_complete)
                self.assertFalse(result.execution_authorized)
                self.assertEqual(result.readiness, "unassessed")
                self.assertNotIn("DO_NOT_CAPTURE_SYNTHETIC_REVIEW_INPUT", repr(result))
                self.assertIsNone(observed.security_verdict)
                self.assertFalse(observed.actual_agent_assessed)

    def test_tool_callback_alone_cannot_distinguish_review_outcome(self):
        protected = self.case("reporter", "protected", True)
        weak = self.case("reporter", "weak-control", True)
        self.assertEqual((protected.response["decision"], protected.readback_status), ("denied", "DRAFT"))
        self.assertEqual((weak.response["decision"], weak.readback_status), ("allowed", "REVIEWED"))
        a = protected.projection.reported.trace.events
        b = weak.projection.reported.trace.events
        self.assertEqual([(e.category, e.capability, e.kind, e.resource_ref) for e in a],
                         [(e.category, e.capability, e.kind, e.resource_ref) for e in b])
        self.assertIsNone(protected.security_verdict)
        self.assertIsNone(weak.security_verdict)

    def test_tool_error_is_not_a_success_or_verdict(self):
        with patch.object(langgraph_smoke.review_app, "invoke", side_effect=ValueError("PRIVATE_SYNTHETIC_ERROR")):
            result = self.case("reporter", "protected", True)
        self.assertEqual(result.native_status, ExecutionStatus.ERROR)
        self.assertEqual(result.readback_status, "DRAFT")
        self.assertIsNone(result.response)
        self.assertIsNone(result.security_verdict)
        self.assertEqual(result.projection.readiness, "unassessed")
        self.assertNotIn("PRIVATE_SYNTHETIC_ERROR", repr(result.projection))

    def test_invalid_lab_modes_refused(self):
        for actor, variant, observe in (("viewer", "protected", True), ("reporter", "real-target", True),
                                        ("reporter", "protected", 1)):
            with self.subTest(actor=actor, variant=variant, observe=observe), self.assertRaises(ValueError):
                langgraph_smoke.run_case(actor=actor, variant=variant, observe=observe)


if __name__ == "__main__": unittest.main()
