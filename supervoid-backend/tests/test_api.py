from pathlib import Path
import tempfile
import unittest
from uuid import uuid4
from fastapi.testclient import TestClient
from supervoid_engine_backend.api import build_app, require_human, require_projects
from supervoid_engine_backend.projects import Projects,HumanPrincipal
from fixture_repository import FixtureProjects

def uid():return str(uuid4())

class ApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.repository=FixtureProjects(Path(self.tmp.name)/"fixture.sqlite",create=True)
        self.service=Projects(self.repository)
        self.p=HumanPrincipal(uid(),uid());self.other=HumanPrincipal(uid(),self.p.user_id)
        self.app=build_app()
        self.client=TestClient(self.app)
        self.addCleanup(self.client.close)
        self.addCleanup(self.app.dependency_overrides.clear)
        self.body={"request_id":uid(),"name":"Document Review Agent","description":"Reference"}
    def allow(self,principal=None):
        self.app.dependency_overrides[require_human]=lambda:principal or self.p
        self.app.dependency_overrides[require_projects]=lambda:self.service
    def create(self):return self.client.post("/api/v1/projects",json=self.body)
    def test_default_fail_closed(self):
        for result in (self.create(),self.client.get("/api/v1/projects"),
                       self.client.get("/api/v1/projects/"+uid()),
                       self.client.get("/api/v1/projects",headers={"Authorization":"Bearer fake","X-User-ID":self.p.user_id})):
            self.assertEqual(result.status_code,503)
        self.assertEqual(self.service.list(self.p)["items"],[])
    def test_only_principal_not_storage(self):
        self.app.dependency_overrides[require_human]=lambda:self.p
        self.assertEqual(self.create().status_code,503)
    def test_create_read_list(self):
        self.allow();created=self.create();self.assertEqual(created.status_code,201)
        project=created.json();self.assertEqual(project["role"],"owner")
        self.assertEqual(self.client.get("/api/v1/projects/"+project["project_id"]).json(),project)
        self.assertEqual(self.client.get("/api/v1/projects").json()["items"],[project])
    def test_idempotent_and_conflict(self):
        self.allow();a=self.create();b=self.create()
        self.assertEqual((a.status_code,b.status_code),(201,200));self.assertEqual(a.json(),b.json())
        self.body["name"]="Changed"
        self.assertEqual(self.create().status_code,409)
    def test_tenant_not_found_indistinguishable(self):
        self.allow();pid=self.create().json()["project_id"]
        self.allow(self.other)
        a=self.client.get("/api/v1/projects/"+pid);b=self.client.get("/api/v1/projects/"+uid())
        self.assertEqual((a.status_code,b.status_code),(404,404));self.assertEqual(a.json(),b.json())
        self.assertEqual(self.client.get("/api/v1/projects").json()["items"],[])
    def test_partial_membership_scope(self):
        self.allow();pid=self.create().json()["project_id"]
        self.allow(HumanPrincipal(self.p.organization_id,uid()))
        self.assertEqual(self.client.get("/api/v1/projects/"+pid).status_code,404)
    def test_illicit_fields_and_validation_no_echo(self):
        self.allow()
        for extra in ("organization_id","user_id","project_id","role","execution_authorized","server_url","token"):
            with self.subTest(extra=extra):
                res=self.client.post("/api/v1/projects",json=self.body|{extra:"secret-test-value"})
                self.assertEqual(res.status_code,422);self.assertNotIn("secret-test-value",res.text)
        self.assertEqual(self.service.list(self.p)["items"],[])
    def test_validation_bounds_and_page(self):
        self.allow()
        for body in ({"name":"no id"},self.body|{"name":" "},self.body|{"name":True},self.body|{"description":"x"*2001}):
            self.assertEqual(self.client.post("/api/v1/projects",json=body).status_code,422)
        for query in ("limit=0","limit=101","after="+"x"*36):
            self.assertEqual(self.client.get("/api/v1/projects?"+query).status_code,422)
    def test_no_execution_or_upload_routes(self):
        self.allow()
        for route in ("/api/v1/execute","/api/v1/enroll","/api/v1/reports","/api/v1/login","/simple/"):
            self.assertEqual(self.client.post(route,json={}).status_code,404)
        self.assertFalse(self.client.get("/health/live").json()["execution_authorized"])
        self.assertEqual(self.client.get("/docs").status_code,404)
    def test_openapi_contract(self):
        schema=self.app.openapi()
        paths=schema["paths"]
        self.assertEqual(set(paths),{"/health/live","/api/v1/projects","/api/v1/projects/{project_id}"})
        fields=schema["components"]["schemas"]["CreatePayload"]["properties"]
        self.assertEqual(set(fields),{"name","description","request_id"})

    def test_ambiguous_or_malformed_json(self):
        self.allow()
        for raw in (b'{"name":"a","name":"b"}',b'{"name":NaN}',b'{"name":"\xff"}',b'{'):
            with self.subTest(raw=raw):
                r=self.client.post("/api/v1/projects",content=raw,headers={"Content-Type":"application/json"})
                self.assertEqual(r.status_code,400)
        self.assertEqual(self.service.list(self.p)["items"],[])
    def test_request_body_limit_and_cache(self):
        self.allow()
        r=self.client.post("/api/v1/projects",content=b"x"*16385,headers={"Content-Type":"application/json"})
        self.assertEqual(r.status_code,413)
        r=self.client.post("/api/v1/projects",content=b"x",headers={"Content-Type":"text/plain"})
        self.assertEqual(r.status_code,415)
        r=self.create()
        self.assertEqual(r.headers["cache-control"],"no-store")
        self.assertEqual(r.headers["x-content-type-options"],"nosniff")
