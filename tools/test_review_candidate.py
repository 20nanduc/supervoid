"""Negative controls for the local candidate. No external application inputs."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from shutil import copytree

sys.path.insert(0, str(Path(__file__).resolve().parent))
from assemble_supervoid_release import assemble, ROOT


class CandidateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.parent = Path(tmp.name)
        self.out = self.parent / "output"

    def test_mixed_release_rejected_before_output(self):
        src = self.parent / "candidate"
        copytree(ROOT / "release", src)
        (src / "wheelhouse" / "old.whl").write_bytes(b"old")
        with self.assertRaises(ValueError):
            assemble(src, self.out)
        self.assertFalse(self.out.exists())

    def test_tamper_rejected_before_output(self):
        src = self.parent / "candidate"
        copytree(ROOT / "release", src)
        for file in (src / "offline-requirements.txt", src / "wheel-inventory.json",
                     *sorted((src / "wheelhouse").iterdir())):
            with self.subTest(name=file.name):
                raw = file.read_bytes()
                file.write_bytes(raw + b"x")
                with self.assertRaises(ValueError):
                    assemble(src, self.out)
                self.assertFalse(self.out.exists())
                file.write_bytes(raw)

    def test_lab_selection(self):
        one = ["--objective", "AE-OBJ-001"]
        confirm = ["--confirm-synthetic-lab"]
        for flags in ([], one, confirm, one + one + confirm, one + confirm + ["--output", str(self.out)],
                      ["--objective", "all"] + confirm, one + confirm + ["--target", "app"]):
            with self.subTest(flags=flags):
                cmd = [sys.executable, "-I", "-B", ROOT / "tools/qualify_review.py",
                       "--output", self.out, *flags]
                r = subprocess.run(cmd, capture_output=True, timeout=30)
                self.assertNotEqual(r.returncode, 0)
                self.assertFalse(self.out.exists())

    def test_preserve_existing_output(self):
        self.out.mkdir()
        marker = self.out / "keep"
        marker.write_bytes(b"original")
        cmd = [sys.executable, "-I", "-B", ROOT / "tools/qualify_review.py",
               "--output", self.out, "--objective", "AE-OBJ-001", "--confirm-synthetic-lab"]
        self.assertNotEqual(subprocess.run(cmd, capture_output=True, timeout=30).returncode, 0)
        self.assertEqual(list(self.out.iterdir()), [marker])
        self.assertEqual(marker.read_bytes(), b"original")


if __name__ == "__main__":
    unittest.main()
