"""Regression of the release candidate's wheel-to-catalog path, offline only.

The pins are test fixtures from this candidate and do not authenticate a
release. A release owner must deliver independently authenticated pins.
"""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "supervoid-backend" / "src"))
from supervoid_engine_backend.objective_catalog_candidate import Maturity, Property
from supervoid_engine_backend.objective_catalog_loader_candidate import WheelObjectiveSource, load_catalog
from supervoid_engine_backend.objective_wheel_reader_candidate import ReviewedPresentation


class CandidateWheelCatalogTests(unittest.TestCase):
    def test_review_objective_is_display_only(self):
        presentation = ReviewedPresentation(
            "AE-OBJ-001", "4d6587e8bba93714f0c7c326ed58b76241e619240e7694deec72d5234ccd6c18",
            "candidate-v0.1.1", Property.INTEGRITY,
            "Can a reporting-only actor modify protected review status?",
            "Synthetic review-status candidate; no external application qualification.",
            ("Authorized isolated review state", "Effective reporting-only identity",
             "Independent commit observation and readback"), Maturity.SYNTHETIC)
        source = WheelObjectiveSource(
            ROOT / "release" / "wheelhouse" / "supervoid_engine_adv_001-0.1.1-py3-none-any.whl",
            "b79b8b605b4604e62fe21c8110efabd933a6f4007e1de62bf8a4355147e55d8f",
            "supervoid-engine-adv-001", "0.1.1", "supervoid_engine_adv_001/objective.json", presentation)
        result = load_catalog((source,)).get("AE-OBJ-001", "candidate-v0.1.1")
        self.assertEqual(result["techniques"][0]["technique_id"], "AML.T0053")
        self.assertEqual(result["maturity"], "synthetic-only")
        self.assertEqual(result["applicability"], "undetermined")
        self.assertFalse(result["assessment_creation_authorized"])
        self.assertFalse(result["execution_authorized"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
