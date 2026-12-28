"""Exercise portal composition with disposable fixtures only."""
from fastapi.testclient import TestClient
from fixture_assessments import FixtureAssessments
from supervoid_engine_backend.assessments import Assessments
from supervoid_engine_backend.portal_api import build_portal_app
from test_portal import PortalTests, uid


class PortalAssessmentTests(PortalTests):
    def setUp(self):
        super().setUp()
        self.assessments = FixtureAssessments(self.db)
        self.assessments.install_fixture_schema()
        with self.db.connection() as db:
            db.execute("INSERT INTO fixture_objective VALUES (?,?,?)", ("AE-OBJ-001", "v1", 1))
        self.integrated = TestClient(build_portal_app(human=self.human, projects=self.projects,
            reports=self.reports, portal=self.portal, assessment_service=Assessments(self.assessments)))
        self.addCleanup(self.integrated.close)
        self.path = self.base + "/assessments"
        self.body = {"request_id": uid(), "name": "Review", "objective_id": "AE-OBJ-001", "objective_revision": "v1"}

    def test_scoped_creation_read_retry_and_revocation(self):
        headers = self.h(scope="projects:read projects:write")
        first = self.integrated.post(self.path, json=self.body, headers=headers)
        self.assertEqual(first.status_code, 201)
        self.assertFalse(first.json()["execution_authorized"])
        self.assertEqual(self.integrated.post(self.path, json=self.body, headers=headers).json(), first.json())
        path = self.path + "/" + first.json()["assessment_id"]
        self.assertEqual(self.integrated.get(path, headers=headers).json(), first.json())
        self.assertEqual(self.integrated.get(path, headers=self.h("foreign")).status_code, 404)
        with self.db.connection() as db:
            db.execute("DELETE FROM project_member WHERE project_id=? AND user_id=?", (self.pid, self.p.user_id))
        self.assertEqual(self.integrated.get(path, headers=headers).status_code, 404)

    def test_default_unwired_and_body_guards_remain_active(self):
        self.assertEqual(self.client.get(self.path + "/" + uid(), headers=self.h()).status_code, 404)
        headers = self.h(scope="projects:read projects:write") | {"content-type": "application/json"}
        response = self.integrated.post(self.path, content='{"name":"a","name":"b"}', headers=headers)
        self.assertEqual(response.status_code, 400)
        self.assertIn(self.integrated.post(self.path + "/run", headers=headers).status_code, (404, 405))

    def test_later_registered_service_remains_reachable(self):
        app = build_portal_app(human=self.human, projects=self.projects, reports=self.reports,
            portal=self.portal, assessment_service=Assessments(self.assessments))
        @app.get("/api/v1/late-service")
        def late():
            return {"ok": True}
        with TestClient(app) as client:
            self.assertEqual(client.get("/api/v1/late-service").json(), {"ok": True})

    def test_invalid_candidate_composition_rejected(self):
        with self.assertRaises(ValueError):
            build_portal_app(assessment_service=Assessments(self.assessments))
