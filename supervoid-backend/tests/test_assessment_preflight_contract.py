"""Synthetic HTTP-to-preflight contract; no product runtime is enabled."""
import json
from uuid import uuid4

from supervoid_application.preflight import draft_from_assessment, preview_assessment_record, preview_assessment_objective
from supervoid_application._mapping.declaration_intake import read_manifest
from test_assessment_api_candidate import AssessmentApiTests


class AssessmentPreflightContractTests(AssessmentApiTests):
    def test_scoped_descriptor_to_installed_preview(self):
        from fastapi.testclient import TestClient
        from fixture_reports import FixtureReports
        from fixture_portal import FixturePortal
        from supervoid_engine_backend.projects import Projects
        from supervoid_engine_backend.assessments import Assessments
        from supervoid_engine_backend.portal import Portal
        from supervoid_engine_backend.reports import Reports
        from supervoid_engine_backend.portal_api import build_portal_app
        from supervoid_engine_backend.objective_catalog_candidate import ObjectiveCard,ObjectiveCatalog,Property,Maturity
        with self.projects_repo.connection() as db:
            db.execute("INSERT INTO fixture_objective VALUES (?,?,?)", ("AE-OBJ-001", "v1", 1))
        card=ObjectiveCard("AE-OBJ-001","v1",Property.INTEGRITY,"Review status?",
                           "Synthetic",("Isolated state",),(),"a"*64,Maturity.SYNTHETIC)
        app=build_portal_app(human=self.access,projects=Projects(self.projects_repo),
            reports=Reports(FixtureReports(self.projects_repo,create=True)),
            portal=Portal(FixturePortal(self.projects_repo)),assessment_service=Assessments(self.repository),
            objective_preview=ObjectiveCatalog((card,)))
        with TestClient(app) as client:
            created=client.post(self.path,json=self.body|{"objective_id":"AE-OBJ-001"},headers=self.headers())
            self.assertEqual(created.status_code,201)
            record=created.json();aid=record["assessment_id"]
            objective=client.get(self.path+"/"+aid+"/objective",headers=self.headers())
            self.assertEqual(objective.status_code,200)
            document={"schema_version":1,"application":{"application_id":"app","release":"v1",
                "input_schema_id":"inputs-v1","adapter_id":"native-v1"},"declarations":[]}
            result=preview_assessment_objective(record,objective.json(),read_manifest(json.dumps(document).encode()),
                expected_application="app",expected_project=self.project.project_id,
                expected_assessment=aid,expected_objective_digest="a"*64)
            self.assertTrue(all(item["availability"]=="missing" for item in result["requirements"]))
            self.assertFalse(result["execution_authorized"])
            self.assertEqual(result["objective_assurance"],"caller-supplied-unverified")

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
