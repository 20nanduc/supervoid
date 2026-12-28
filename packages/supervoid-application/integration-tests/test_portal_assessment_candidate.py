"""Exercise portal composition with disposable fixtures only."""
from fastapi.testclient import TestClient
from fixture_assessments import FixtureAssessments
from supervoid_engine_backend.assessments import Assessments
from supervoid_engine_backend.portal_api import build_portal_app
from test_portal import PortalTests, uid
from supervoid_engine_backend.objective_catalog_candidate import ObjectiveCard, ObjectiveCatalog, Property, Maturity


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
        second=self.integrated.post(self.path,json=self.body|{"request_id":uid()},headers=headers)
        self.assertEqual(second.status_code,201)
        first_page=self.integrated.get(self.path+"?limit=1",headers=headers)
        self.assertEqual(first_page.status_code,200)
        page=first_page.json();self.assertEqual(len(page["items"]),1)
        self.assertIsNotNone(page["next_after"])
        next_page=self.integrated.get(self.path+"?limit=1&after="+page["next_after"],headers=headers).json()
        self.assertEqual(len(next_page["items"]),1)
        self.assertNotEqual(page["items"][0]["assessment_id"],next_page["items"][0]["assessment_id"])
        self.assertIsNone(next_page["next_after"])
        self.assertEqual(self.integrated.get(self.path,headers=self.h("foreign")).status_code,404)
        self.assertEqual(self.integrated.get(self.path+"?limit=1&limit=2",headers=headers).status_code,400)
        self.assertEqual(self.integrated.get(self.path+"?after=bad",headers=headers).status_code,422)
        with self.db.connection() as db:
            db.execute("DELETE FROM project_member WHERE project_id=? AND user_id=?", (self.pid, self.p.user_id))
        self.assertEqual(self.integrated.get(path, headers=headers).status_code, 404)
        self.assertEqual(self.integrated.get(self.path, headers=headers).status_code, 404)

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

    def test_objective_is_project_scoped_and_revision_must_match_exactly(self):
        def catalog(revision):
            return ObjectiveCatalog((ObjectiveCard("AE-OBJ-001",revision,Property.INTEGRITY,
                "Can a reporter change review status?","Synthetic scope",("Isolated review",),(),
                "a"*64,Maturity.SYNTHETIC),))
        def app(revision):
            return build_portal_app(human=self.human,projects=self.projects,reports=self.reports,
                portal=self.portal,assessment_service=Assessments(self.assessments),
                objective_preview=catalog(revision))
        headers=self.h(scope="projects:read projects:write")
        with TestClient(app("v1")) as client:
            created=client.post(self.path,json=self.body,headers=headers)
            self.assertEqual(created.status_code,201)
            path=self.path+"/"+created.json()["assessment_id"]+"/objective"
            item=client.get(path,headers=headers)
            self.assertEqual(item.status_code,200,item.text)
            self.assertEqual(item.json()["source_digest"],"a"*64)
            self.assertFalse(item.json()["execution_authorized"])
            self.assertEqual(client.get(path,headers=self.h("foreign")).status_code,404)
            self.assertEqual(client.get(path+"?token=x",headers=headers).status_code,400)
            with TestClient(app("candidate-v0.1.1")) as stale:
                self.assertEqual(stale.get(path,headers=headers).status_code,404)
            with self.db.connection() as db:
                db.execute("DELETE FROM project_member WHERE project_id=? AND user_id=?",(self.pid,self.p.user_id))
            self.assertEqual(client.get(path,headers=headers).status_code,404)

    def test_invalid_candidate_composition_rejected(self):
        with self.assertRaises(ValueError):
            build_portal_app(assessment_service=Assessments(self.assessments))

    def test_listing_refuses_missing_or_malformed_repository_capability(self):
        class OldRepository:
            def create(self,*args): raise AssertionError("not used")
            def get(self,*args): raise AssertionError("not used")
        with self.assertRaises(RuntimeError):
            Assessments(OldRepository()).list(self.p,self.pid)
        class BadRepository(OldRepository):
            def list(self,*args): return [object()]
        from supervoid_engine_backend.projects import Invalid
        with self.assertRaises(Invalid):
            Assessments(BadRepository()).list(self.p,self.pid)
