"""Offline regression cases for the original signed review request format."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

from supervoid import application_review as review

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_application_records as fixtures


class ReviewRequestInvariantTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.f = fixtures.ApplicationRecordTests()
        cls.addClassCleanup(cls.f.doCleanups)
        cls.f.setUp()

    def test_control_and_reordered_keys_accepted(self):
        request, policy, scope = self.f.request, self.f.policy, self.f.scope
        got, ids = review.validate_request(request, policy, scope=scope)
        self.assertEqual(got, scope)
        self.assertEqual(ids, {request[k] for k in ("project_id","assessment_id","run_id")})
        reordered = json.loads(json.dumps(request), object_pairs_hook=lambda pairs: dict(reversed(pairs)))
        self.assertEqual(review.validate_request(reordered, policy, scope=scope), (got, ids))

    def test_rejected_invariants(self):
        def flip(s):
            return ("1" if s[0]=="0" else "0") + s[1:]
        f = self.f
        cases = [
            ("roles", list(reversed(f.request["roles"]))),
            ("required_issuers", list(reversed(f.request["required_issuers"]))),
            ("scope.principal_sha256", flip(f.scope["principal_sha256"])),
            ("scope.project_id", flip(f.scope["project_id"])),
            ("keys.owner", flip(f.policy["keys"]["owner"])),
            ("extra", 1), ("limits.iterations", True), ("limits.iterations", 2),
            ("created", True), ("created", "2026-01-01T00:00:00Z"), ("created", f.policy["expires"]),
            ("execution_authorized", 0), ("execution_authorized", True),
            ("limits.workflow_invocations", 0), ("limits.workflow_invocations", 3),
            ("limits.model_calls", 1), ("objective", "AE-RISK-001"),
            ("case", "AE-CASE-999"), ("unit", "AE-SAU-999"), ("revision","v2"),
        ]
        for path, value in cases:
            with self.subTest(path=path,value=value):
                req, policy, scope = deepcopy((f.request, f.policy, f.scope))
                group, _, field = path.rpartition(".")
                target = {"":req, "scope":scope, "limits":req["limits"], "keys":policy["keys"]}[group]
                target[field] = value
                with self.assertRaises(ValueError):
                    review.validate_request(req, policy, scope=scope)


if __name__=="__main__":
    unittest.main()
