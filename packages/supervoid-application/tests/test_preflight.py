import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from uuid import uuid4

from supervoid_application.preflight import OBJECTIVE, preview, draft_from_assessment, preview_assessment_objective
from supervoid_application._mapping.contracts import AssessmentDraft
from supervoid_application._mapping.declaration_intake import read_manifest


def draft():
    return AssessmentDraft(str(uuid4()), str(uuid4()), "Review", "AE-OBJ-001", "v1")


def manifest(app, names, resource="review-record"):
    return {"schema_version": 1, "application": {
        "application_id": app, "release": "v1", "input_schema_id": "inputs-v1",
        "adapter_id": "native-v1"}, "declarations": [
        {"capability": name, "kind": req.kind, "resource_group": req.resource_group,
         "resource_ref": "input" if req.resource_group == "input" else resource,
         "source": "developer"}
        for req, name in zip(OBJECTIVE.requirements, names)]}


def parse(value):
    return read_manifest(json.dumps(value).encode())


def check(d, m, **kwargs):
    kwargs.setdefault("expected_project", d.project_id)
    kwargs.setdefault("expected_assessment", d.assessment_id)
    return preview(d, m, **kwargs)


class PreflightTests(unittest.TestCase):
    def test_objective_snapshot_binds_exact_revision_and_metadata(self):
        d = draft()
        record = {"assessment_id": d.assessment_id, "project_id": d.project_id, "name": d.name,
                  "objective_id": d.objective_id, "objective_revision": "v1",
                  "created_at": "2026-12-28T05:00:00+00:00", "state": "draft", "execution_authorized": False}
        card = {"objective_id":"AE-OBJ-001", "revision":"v1", "property":"integrity",
                "question":"Can a reporter change review status?", "scope":"Synthetic review",
                "prerequisites":["Isolated review"], "techniques":[], "source_digest":"a"*64,
                "maturity":"synthetic-only", "applicability":"undetermined",
                "execution_authorized":False, "assessment_creation_authorized":False}
        m = parse(manifest("app", ("input", "write", "read", "audit")))
        args = dict(expected_application="app", expected_project=d.project_id,
                    expected_assessment=d.assessment_id, expected_objective_digest="a"*64)
        result = preview_assessment_objective(record, card, m, **args)
        self.assertEqual(result["objective_assurance"], "caller-supplied-unverified")
        self.assertFalse(result["execution_authorized"])
        self.assertEqual(preview_assessment_objective(record, card, m, expected_snapshot=result["snapshot_id"], **args), result)
        for change in ({"revision":"candidate-v0.1.1"}, {"source_digest":"b"*64},
                       {"property":"confidentiality"}, {"execution_authorized":0},
                       {"maturity":"planned"}, {"extra":"unexpected"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                preview_assessment_objective(record,card|change,m,**args)
        with self.assertRaises(ValueError):
            preview_assessment_objective(record,card|{"question":"Changed"},m,
                expected_snapshot=result["snapshot_id"],**args)

    def test_projected_assessment_rejects_foreign_stale_and_untrusted_metadata(self):
        d = draft()
        record = {"assessment_id": d.assessment_id, "project_id": d.project_id,
                  "name": d.name, "objective_id": d.objective_id, "objective_revision": "v1",
                  "created_at": "2026-12-28T05:00:00+00:00", "state": "draft",
                  "execution_authorized": False}
        convert = lambda r: draft_from_assessment(r, expected_project=d.project_id,
                                                  expected_assessment=d.assessment_id)
        self.assertEqual(convert(record), d)
        for change in ({"project_id": str(uuid4())}, {"assessment_id": str(uuid4())},
                       {"objective_revision": "v2"}, {"objective_id": "OTHER"},
                       {"execution_authorized": 0}, {"state": "archived"},
                       {"created_at": "2026-12-28"}, {"extra": True}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                convert(record | change)
        for app, names in [("alpha", ("message", "change", "read", "audit")),
                           ("beta", ("payload", "modify", "inspect", "receipt"))]:
            result = check(convert(record), parse(manifest(app, names)), expected_application=app)
            self.assertFalse(result["execution_authorized"])
            self.assertIsNone(result["security_verdict"])

    def test_two_profiles_and_non_review(self):
        d = draft()
        for app, names in [("a", ("message", "set-review", "fetch", "audit")),
                           ("b", ("payload", "change", "inspect", "receipt"))]:
            result = check(d, parse(manifest(app, names)), expected_application=app)
            self.assertEqual([x["candidates"][0]["capability"] for x in result["requirements"]], list(names))
            self.assertTrue(all(x["availability"] == "one-candidate" for x in result["requirements"]))
            self.assertFalse(result["execution_authorized"])
            self.assertEqual(result["readiness"], "unassessed")
            self.assertTrue(all(x["candidates"][0]["provenance"] == "declared" for x in result["requirements"]))
        people = manifest("people", ("message", "update-person", "read-person", "audit"))
        for item in people["declarations"][1:]:
            item["kind"] = "person-" + item["kind"]
            item["resource_group"] = "person"
        result = check(d, parse(people), expected_application="people")
        self.assertEqual([x["availability"] for x in result["requirements"]][1:], ["missing"] * 3)

    def test_scope_staleness_and_ambiguity(self):
        d = draft()
        value = manifest("a", ("m", "write", "read", "audit"))
        original = check(d, parse(value), expected_application="a")
        with self.assertRaises(ValueError):
            check(d, parse(value), expected_application="foreign")
        with self.assertRaises(ValueError):
            check(d, parse(value), expected_application="a", expected_project=str(uuid4()))
        with self.assertRaises(ValueError):
            check(d, parse(value), expected_application="a", expected_assessment=str(uuid4()))
        value["application"]["release"] = "v2"
        with self.assertRaises(ValueError):
            check(d, parse(value), expected_application="a", expected_snapshot=original["snapshot_id"])
        with self.assertRaises(ValueError):
            check(AssessmentDraft(d.project_id, d.assessment_id, "Review", "OTHER", "v1"),
                    parse(value), expected_application="a")
        value["declarations"].append(value["declarations"][1] | {"capability": "alternative"})
        result = check(d, parse(value), expected_application="a")
        self.assertEqual(result["requirements"][1]["availability"], "multiple-candidates")
        self.assertFalse(result["execution_authorized"])

    def test_resource_conflict_and_common_ambiguous_choice(self):
        d = draft()
        value = manifest("a", ("message", "write", "read", "audit"))
        value["declarations"][2]["resource_ref"] = "different-review"
        result = check(d, parse(value), expected_application="a")
        self.assertEqual(result["resource_conflicts"], [{
            "resource_group": "review",
            "requirements": ["review-change", "review-readback", "boundary-evidence"]}])
        self.assertFalse(result["execution_authorized"])
        # An alternative shared resource makes selection possible but does not
        # make the ambiguous declaration verified or ready.
        value["declarations"].append(value["declarations"][2] | {
            "capability": "second-read", "resource_ref": "review-record"})
        result = check(d, parse(value), expected_application="a")
        self.assertEqual(result["resource_conflicts"], [])
        self.assertEqual(result["requirements"][2]["availability"], "multiple-candidates")
        self.assertEqual(result["readiness"], "unassessed")

    def test_missing_resource_is_missing_not_conflict(self):
        d = draft()
        value = manifest("a", ("message", "write", "read", "audit"))
        del value["declarations"][2]
        result = check(d, parse(value), expected_application="a")
        self.assertEqual(result["requirements"][2]["availability"], "missing")
        self.assertEqual(result["resource_conflicts"], [])

    def test_installed_cli_does_not_import_target_and_refuses_duplicate_keys(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            marker = base / "called"
            (base / "target.py").write_text("open(" + repr(str(marker)) + ", 'w').write('called')")
            d = draft()
            draft_file = base / "draft.json"
            draft_file.write_text(json.dumps({k: getattr(d, k) for k in
                ("project_id", "assessment_id", "name", "objective_id", "objective_revision")}))
            mf = base / "manifest.json"
            mf.write_text(json.dumps(manifest("a", ("target", "write", "read", "audit"))))
            executable = Path(sys.executable).parent / ("supervoid-preflight.exe" if os.name == "nt" else "supervoid-preflight")
            command = [str(executable), "--draft", str(draft_file), "--manifest", str(mf),
                       "--application-id", "a", "--project-id", d.project_id, "--assessment-id", d.assessment_id]
            env = dict(os.environ, PYTHONPATH=str(base))
            run = subprocess.run(command, capture_output=True, text=True, env=env, cwd=base)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertFalse(json.loads(run.stdout)["execution_authorized"])
            self.assertFalse(marker.exists())
            mf.write_text('{"schema_version":1,"schema_version":1}')
            run = subprocess.run(command, capture_output=True, text=True, env=env, cwd=base)
            self.assertEqual(run.returncode, 2)
            self.assertEqual(run.stdout, "")
            self.assertFalse(marker.exists())


if __name__ == "__main__":
    unittest.main()
