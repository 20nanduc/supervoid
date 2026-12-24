"""Offline build-profile inventory checks; no service or build is started."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_local as build


class BuildProfileTests(unittest.TestCase):
    def setUp(self):
        self.front = build.tree(build.ROOT / "supervoid-frontend", build.FRONT)
        self.back = build.tree(build.ROOT / "supervoid-backend", build.BACK)

    def test_current_snapshot_matches_frozen_profile(self):
        build.check_profile_sources(self.front, self.back)
        self.assertEqual(len(self.back), 61)
        self.assertEqual(len(build.TESTS), 6)
        self.assertEqual(build.profile.BACKEND_TEST_COUNT, 187)
        self.assertEqual(build.profile.FRONTEND_TEST_COUNT, 58)

    def test_missing_or_substituted_backend_file_refused(self):
        altered = dict(self.back)
        value = altered.pop(next(iter(altered)))
        with self.assertRaises(RuntimeError):
            build.check_profile_sources(self.front, altered)
        altered['tests/substituted.py'] = value
        self.assertEqual(len(altered), len(self.back))
        with self.assertRaises(RuntimeError):
            build.check_profile_sources(self.front, altered)

    def test_unregistered_or_missing_frontend_test_refused(self):
        with self.assertRaises(RuntimeError):
            build.check_profile_sources(self.front | {'tests/unregistered.test.mjs': '0' * 64}, self.back)
        changed = dict(self.front)
        changed.pop('tests/' + build.TESTS[0])
        with self.assertRaises(RuntimeError):
            build.check_profile_sources(changed, self.back)


if __name__ == '__main__': unittest.main(verbosity=2)
