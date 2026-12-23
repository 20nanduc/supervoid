import json
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4
from fastapi import FastAPI
from fastapi.testclient import TestClient
from supervoid_engine_backend.projects import Projects, HumanPrincipal, NewProject, Invalid
from supervoid_engine_backend.auth import Unauthenticated, Forbidden
from supervoid_engine_backend.runner_reports import RunnerReports, attach_runner_reports, parse_report
from fixture_repository import FixtureProjects

def uid(): return str(uuid4())

def report():
    return dict(schema_version=2,run_id=uid(),identity=dict(application_id="review-reference-lab",
        release="0.1.0",environment="synthetic-lab",workflow_fingerprint="a"*64,
        configuration_fingerprint="b"*64),status="COMPLETE",cleanup="verified",
        results=[dict(objective="AE-OBJ-001",technique="AML.T0053",coverage="assessed",verdict="PASS")])

def raw(d): return json.dumps(d).encode()

class Human:
    def __init__(self,principals): self.principals=principals
    def authenticate(self,headers,action):
        if len(headers)!=1 or headers[0] not in self.principals: raise Unauthenticated()
        if headers[0]=="viewer" and action=="projects:write": raise Forbidden()
        return self.principals[headers[0]]

class RunnerReportTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.db=FixtureProjects(Path(self.tmp.name)/"test.db",create=True)
        self.owner=HumanPrincipal(uid(),uid());self.viewer=HumanPrincipal(self.owner.organization_id,uid())
        self.other=HumanPrincipal(uid(),uid())
        projects=Projects(self.db)
        self.pid=projects.create(self.owner,NewProject(uid(),"Test"))[0].project_id
        with self.db.connection() as c:
            c.execute("INSERT INTO project_member VALUES (?,?,?,?)",
                      (self.viewer.organization_id,self.pid,self.viewer.user_id,"viewer"))
            c.execute("CREATE TABLE runner_reference_report(org TEXT,project TEXT,run TEXT,owner TEXT,"
                      "report_hash TEXT,raw BLOB,accepted_at INTEGER,PRIMARY KEY(org,project,run))")
        app=FastAPI()
        attach_runner_reports(app,human=Human({"owner":self.owner,"viewer":self.viewer,"other":self.other}),
                              repository=RunnerReports(self.db))
        self.client=TestClient(app);self.addCleanup(self.client.close)
        self.path="/api/v1/projects/"+self.pid+"/runner-reports"
    def upload(self,d,who="owner"):
        return self.client.post(self.path,content=raw(d),headers={"Authorization":who,"Content-Type":"application/json"})
    def get(self,path,who="owner"):
        return self.client.get(path,headers={"Authorization":who})
    def test_round_trip_and_retry(self):
        d=report()
        r=self.upload(d);self.assertEqual(r.status_code,201)
        self.assertIsNone(r.json()["actual_security_verdict"])
        self.assertFalse(r.json()["execution_authorized"])
        self.assertEqual(self.upload(d).status_code,200)
        self.assertEqual(self.get(self.path+"/"+d["run_id"],"viewer").json()["report"],d)
        self.assertEqual(len(self.get(self.path).json()["items"]),1)
    def test_conflict(self):
        d=report();self.upload(d);d["results"][0]["verdict"]="FAIL"
        self.assertEqual(self.upload(d).status_code,409)
    def test_tenant_and_owner(self):
        d=report()
        self.assertEqual(self.upload(d,"viewer").status_code,403)
        self.assertEqual(self.upload(d,"other").status_code,404)
        self.assertEqual(self.get(self.path,"other").status_code,404)
        self.assertEqual(self.get(self.path,"bad").status_code,401)
    def test_revoked_membership(self):
        d=report();self.upload(d)
        with self.db.connection() as c: c.execute("DELETE FROM project_member WHERE user_id=?",(self.viewer.user_id,))
        self.assertEqual(self.get(self.path,"viewer").status_code,404)
    def test_invalid_verdict_and_cleanup(self):
        d=report();d["cleanup"]="unverified"
        with self.assertRaises(Invalid):parse_report(raw(d))
    def test_duplicate_json_and_size(self):
        for data in (b'{"x":1,"x":2}',b"x"*1048577):
            with self.assertRaises(Invalid):parse_report(data)
    def test_corrupt_storage(self):
        d=report();self.upload(d)
        with self.db.connection() as c:c.execute("UPDATE runner_reference_report SET report_hash='bad'")
        self.assertEqual(self.get(self.path).status_code,400)
    def test_pagination(self):
        ds=[report() for _ in range(26)]
        for d in ds:self.assertEqual(self.upload(d).status_code,201)
        first=self.get(self.path).json()
        self.assertEqual(len(first["items"]),25)
        second=self.get(self.path+"?after="+first["next_after"]).json()
        self.assertEqual(len(second["items"]),1)
