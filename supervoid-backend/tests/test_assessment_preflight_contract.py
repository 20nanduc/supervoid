"""Synthetic HTTP-to-preflight contract; no product runtime is enabled."""
import json
from uuid import uuid4

from supervoid_application.preflight import draft_from_assessment, preview_assessment_record
from supervoid_application._mapping.declaration_intake import read_manifest
from test_assessment_api_candidate import AssessmentApiTests


class AssessmentPreflightContractTests(AssessmentApiTests):
    def test_authenticated_record_maps_without_authorizing_execution(self):
        with self.projects_repo.connection() as db:
            db.execute("INSERT INTO fixture_objective VALUES (?,?,?)", ("AE-OBJ-001", "v1", 1))
        payload = self.body | {"objective_id": "AE-OBJ-001"}
        created = self.client.post(self.path, json=payload, headers=self.headers())
        self.assertEqual(created.status_code, 201)
        assessment_id = created.json()["assessment_id"]
        url = self.path + "/" + assessment_id
        record = self.client.get(url, headers=self.headers()).json()
        for app, names in (("flat", ("message", "set-review", "read", "audit")),
                           ("nested", ("payload", "change", "inspect", "receipt"))):
            document = {"schema_version": 1, "application": {"application_id": app,
                "release": "v1", "input_schema_id": "inputs-v1", "adapter_id": "native-v1"},
                "declarations": [dict(capability=name, kind=kind, resource_group=group,
                    resource_ref="input" if group == "input" else "review-record", source="developer")
                    for name, kind, group in zip(names,
                        ("request", "review-change", "review-readback", "boundary-evidence"),
                        ("input", "review", "review", "review"))]}
            result = preview_assessment_record(record, read_manifest(json.dumps(document).encode()),
                expected_application=app, expected_project=self.project.project_id,
                expected_assessment=assessment_id)
            self.assertEqual([row["availability"] for row in result["requirements"]], ["one-candidate"]*4)
            self.assertEqual(result["identity_assurance"], "caller-asserted")
            self.assertFalse(result["execution_authorized"])
            self.assertIsNone(result["security_verdict"])
        with self.assertRaises(ValueError):
            draft_from_assessment(record, expected_project=str(uuid4()), expected_assessment=assessment_id)
        with self.projects_repo.connection() as db:
            db.execute("DELETE FROM project_member WHERE project_id=? AND user_id=?",
                       (self.project.project_id, self.owner.user_id))
        self.assertEqual(self.client.get(url, headers=self.headers()).status_code, 404)
