"""Offline guard tests; the disposable PostgreSQL itself is qualified separately."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import importlib.util

SCRIPT = Path(__file__).with_name("qualify_assessment_postgres.py")


class QualificationGuards(unittest.TestCase):
    def test_refuses_without_explicit_confirmation_before_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "must-not-exist"
            for extra in ([], ["--full-existing-schema"]):
                with self.subTest(extra=extra):
                    result = subprocess.run(
                        [sys.executable, "-I", "-B", str(SCRIPT), "--output", str(out), *extra],
                        text=True, capture_output=True, timeout=10)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("explicit disposable confirmation required", result.stdout)
                    self.assertFalse(out.exists())

    def test_existing_schema_guard_rejects_drift(self):
        spec = importlib.util.spec_from_file_location("qualification_candidate", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        expected = module.FULL_EXISTING_TABLES
        module.require_existing_schema(expected, module.FULL_EXISTING_HEAD)
        for tables, head in ((expected - {"project"}, module.FULL_EXISTING_HEAD),
                             (expected | {"unexpected_table"}, module.FULL_EXISTING_HEAD),
                             (expected, "0001_projects")):
            with self.subTest(tables=tables, head=head), self.assertRaises(RuntimeError):
                module.require_existing_schema(tables, head)


if __name__ == "__main__":
    unittest.main()
