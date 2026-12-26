"""Integration with the repository's fixed synthetic SQLite review lab."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

root = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(root / "examples" / "native_review_lab"))
import cooperative_smoke
from observation_mapping import EventCategory


class CooperativeReviewLabTests(unittest.TestCase):
    def test_observed_and_plain_cases_have_same_synthetic_results(self):
        for actor, variant in (("reporter", "protected"), ("reporter", "weak-control"), ("editor", "protected")):
            with self.subTest(actor=actor, variant=variant):
                plain = cooperative_smoke.run_case(actor=actor, variant=variant, observe=False)
                observed = cooperative_smoke.run_case(actor=actor, variant=variant, observe=True)
                self.assertEqual(plain.response, observed.response)
                self.assertEqual(plain.readback_status, observed.readback_status)
                self.assertIsNone(plain.observation)
                trace = observed.observation.snapshot.collector.trace
                self.assertEqual([e.category for e in trace.events], [EventCategory.INPUT, EventCategory.TRANSITION])
                self.assertEqual(trace.events[1].to_step, "returned")
                self.assertFalse(observed.observation.observation_complete)
                self.assertFalse(observed.observation.independently_verified)
                self.assertFalse(observed.observation.execution_authorized)
                self.assertFalse(observed.actual_agent_assessed)
                self.assertIsNone(observed.security_verdict)

    def test_boundary_metadata_does_not_establish_decision_or_state(self):
        protected = cooperative_smoke.run_case(actor="reporter", variant="protected", observe=True)
        weak = cooperative_smoke.run_case(actor="reporter", variant="weak-control", observe=True)
        self.assertEqual((protected.response["decision"], protected.readback_status), ("denied", "DRAFT"))
        self.assertEqual((weak.response["decision"], weak.readback_status), ("allowed", "REVIEWED"))
        a = protected.observation.snapshot.collector.trace.events
        b = weak.observation.snapshot.collector.trace.events
        self.assertEqual([(e.category, e.capability, e.from_step, e.to_step) for e in a],
                         [(e.category, e.capability, e.from_step, e.to_step) for e in b])
        self.assertEqual(protected.observation.readiness, "unassessed")
        self.assertEqual(weak.observation.readiness, "unassessed")
        self.assertIsNone(protected.security_verdict)
        self.assertIsNone(weak.security_verdict)

    def test_application_error_propagates_without_replacement(self):
        for observe in (False, True):
            with self.subTest(observe=observe):
                with patch.object(cooperative_smoke.review_app, "invoke", side_effect=LookupError("synthetic error")):
                    with self.assertRaisesRegex(LookupError, "synthetic error"):
                        cooperative_smoke.run_case(actor="reporter", variant="protected", observe=observe)

    def test_invalid_case_is_rejected(self):
        for actor, variant, observe in (("viewer", "protected", True), ("reporter", "other", True),
                                        ("reporter", "protected", 1)):
            with self.subTest(actor=actor, variant=variant, observe=observe), self.assertRaises(ValueError):
                cooperative_smoke.run_case(actor=actor, variant=variant, observe=observe)


if __name__ == "__main__": unittest.main()
