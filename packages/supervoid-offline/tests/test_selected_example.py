"""Exercise the installed command with a new workspace per selection."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from supervoid_engine_local.store import Workspace


class SelectionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.parent = Path(temp.name)

    def invoke(self, path, *args):
        return subprocess.run([sys.executable, "-I", "-B", "-m",
            "supervoid_engine_local.cli", "review-example", "--workspace", str(path),
            *args], capture_output=True, timeout=90)

    def test_exact_scope_and_readback(self):
        for name, expected in (("protected_fixture", "PASS"),
                               ("confirmed_fixture_violation", "FAIL"),
                               ("contradictory_fixture", "INCONCLUSIVE"),
                               ("violation_with_quarantine", "FAIL")):
            with self.subTest(example=name):
                path = self.parent / name
                result = self.invoke(path, "--objective", "AE-OBJ-001", "--example", name)
                self.assertEqual(result.returncode, 0, result.stderr)
                m = json.loads(result.stdout)
                self.assertIsNone(m["security_verdict"])
                self.assertFalse(m["native_execution_authorized"])
                self.assertEqual(m["example"], name)
                self.assertEqual(m["fixture_verdict"], expected)
                self.assertEqual(m["objective_id"], "AE-OBJ-001")
                w = Workspace(path)
                self.assertEqual(len(w.list_runs(m["project_id"])), 1)
                raw = w.report(m["project_id"], m["run_id"])
                self.assertEqual(sha256(raw).hexdigest(), m["report_sha256"])
                self.assertEqual(json.loads(raw)["fixture_verdict"], expected)

    def test_invalid_selection_has_no_side_effect(self):
        path = self.parent / "unused"
        one = ["--objective", "AE-OBJ-001"]
        example = ["--example", "protected_fixture"]
        cases = [[], example, one, one + one + example, one + example + example,
                 one + example + ["--workspace", str(self.parent / "other")],
                 one + ["--example", "../unknown"], ["--obj", "AE-OBJ-001"] + example]
        for value in ("*", "all", "AE-OBJ-002", "AML.T0053", "AE-OBJ-001,AE-OBJ-002"):
            cases.append(["--objective", value] + example)
        for args in cases:
            with self.subTest(args=args):
                self.assertNotEqual(self.invoke(path, *args).returncode, 0)
                self.assertEqual(list(self.parent.iterdir()), [])

    def test_existing_workspace_untouched(self):
        path = self.parent / "existing"
        path.mkdir()
        marker = path / "marker"
        marker.write_bytes(b"retain")
        result = self.invoke(path, "--objective", "AE-OBJ-001", "--example", "protected_fixture")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(list(path.iterdir()), [marker])
        self.assertEqual(marker.read_bytes(), b"retain")
