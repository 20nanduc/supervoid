import tempfile,time,unittest
from pathlib import Path
from uuid import uuid4
from fastapi.testclient import TestClient
from cryptography.hazmat.primitives.asymmetric import rsa
import jwt
from supervoid_engine_backend.auth import HumanAccess,TokenPolicy,Binding
from supervoid_engine_backend.projects import Projects,HumanPrincipal,NewProject,Project
from supervoid_engine_backend.reports import Reports,Accepted,MachineGrant,SDK_SHA,MODE,canonical,digest
from supervoid_engine_backend.portal import Portal,ProjectSnapshot
from supervoid_engine_backend.portal_api import build_portal_app
from fixture_repository import FixtureProjects
from fixture_reports import FixtureReports
from fixture_portal import FixturePortal
from test_auth import Directory,pem

def uid():return str(uuid4())
ISS="https://issuer.example"
class PortalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.db=FixtureProjects(Path(self.tmp.name)/"db.sqlite",create=True)
        self.projects=Projects(self.db)
        self.p=HumanPrincipal(uid(),uid());self.foreign=HumanPrincipal(uid(),self.p.user_id)
        self.same=HumanPrincipal(self.p.organization_id,uid())
        self.project=self.projects.create(self.p,NewProject(uid(),"Review fixture"))[0]
        self.pid=self.project.project_id
        self.foreign_pid=self.projects.create(self.foreign,NewProject(uid(),"Other"))[0].project_id
        self.store=FixtureReports(self.db,create=True)
        self.reports=Reports(self.store);self.portal=Portal(FixturePortal(self.db))
        self.directory=Directory()
        for who,p in (("owner",self.p),("foreign",self.foreign),("same",self.same)):
            self.directory.entries[(ISS,who)]=Binding(p,"developer" if who=="owner" else "reader")
        self.human=HumanAccess(TokenPolicy(ISS,"portal","browser",{"key":pem(self.key)}),self.directory)
        self.client=TestClient(build_portal_app(human=self.human,projects=self.projects,reports=self.reports,portal=self.portal))
        self.addCleanup(self.client.close)
        self.base=f"/api/v1/projects/{self.pid}"
        self.dash=self.base+"/dashboard";self.history=self.base+"/reports"
    def h(self,who="owner",**changes):
        now=int(time.time())
        claims={"iss":ISS,"aud":"portal","client_id":"browser","jti":uid(),"sub":who,
            "iat":now-1,"nbf":now-1,"exp":now+90,"scope":"projects:read"}|changes
        return {"Authorization":"Bearer "+jwt.encode(claims,self.key,algorithm="RS256",headers={"typ":"at+jwt","kid":"key"})}
    def get(self,path,who="owner",**kw):return self.client.get(path,headers=self.h(who),**kw)
    def record(self,verdict="PASS",execution="complete",recovery="verified",p=None,pid=None):
        p=p or self.p;pid=pid or self.pid;rid=uid()
        g=MachineGrant(uid(),p.organization_id,pid,uid(),1,"a"*64,"b"*64,"c"*64,SDK_SHA,1,99)
        d={"schema_version":1,"mode":MODE,"project_id":pid,"run_id":rid,"config_sha256":g.config_sha256,
            "scope_sha256":g.scope_sha256,"report_sha256":"d"*64,"lifecycle_sha256":"e"*64,"sdk_sha256":SDK_SHA,
            "execution":execution,"fixture_verdict":verdict,"recovery":recovery,"security_verdict":None,
            "execution_authorized":False,"publication":"not-published","sequence":1,"final":True}
        self.reports.accept(g,canonical(d))
        return rid
    def test_default_locked(self):
        with TestClient(build_portal_app()) as c:
            for path in (self.dash,self.history,"/api/v1/portal/docs","/api/v1/portal/packages","/api/v1/portal/status","/api/v1/portal/knowledge"):
                self.assertEqual(c.get(path,headers=self.h()).status_code,503)
        with self.assertRaises(ValueError):build_portal_app(human=self.human)
    def test_original_project_routes(self):
        self.assertEqual(self.get(self.base).status_code,200)
        self.assertEqual(self.get("/api/v1/projects").json()["items"][0]["project_id"],self.pid)
        r=self.client.post("/api/v1/projects",headers=self.h(scope="projects:read projects:write"),json={"request_id":uid(),"name":"New"})
        self.assertEqual(r.status_code,201)
    def test_empty_dashboard(self):
        r=self.get(self.dash);self.assertEqual(r.status_code,200)
        d=r.json();self.assertEqual(d["fixture_summary_count"],0)
        self.assertEqual(d["fixture_verdicts"],{"PASS":0,"FAIL":0,"INCONCLUSIVE":0})
        self.assertIsNone(d["actual_finding_count"]);self.assertIsNone(d["assessment_coverage"])
        self.assertEqual(d["coverage_status"],"not-assessed")
    def test_dashboard_counts_and_no_security_promotion(self):
        self.record();self.record("FAIL");self.record("FAIL","incomplete","quarantined");self.record("INCONCLUSIVE")
        self.record("FAIL",p=self.foreign,pid=self.foreign_pid)
        d=self.get(self.dash).json()
        self.assertEqual(d["fixture_summary_count"],4);self.assertEqual(d["fixture_verdicts"],{"PASS":1,"FAIL":2,"INCONCLUSIVE":1})
        self.assertEqual(d["execution"],{"complete":3,"incomplete":1})
        self.assertEqual(d["recovery"],{"verified":3,"quarantined":1})
        self.assertIsNone(d["actual_security_verdict"]);self.assertIsNone(d["actual_finding_count"])
    def test_history_pagination(self):
        ids=sorted(self.record() for _ in range(3))
        a=self.get(self.history+"?limit=2").json()
        self.assertEqual([x["run_id"] for x in a["items"]],ids[:2])
        self.assertEqual(a["next_after"],ids[1]);self.assertEqual(a["order"],"run-id-ascending")
        b=self.get(self.history+"?limit=2&after="+a["next_after"]).json()
        self.assertEqual([x["run_id"] for x in b["items"]],ids[2:]);self.assertIsNone(b["next_after"])
    def test_history_filter(self):
        self.record();failed=self.record("FAIL")
        d=self.get(self.history+"?fixture_verdict=FAIL").json()
        self.assertEqual([x["run_id"] for x in d["items"]],[failed]);self.assertIsNone(d["items"][0]["security_verdict"])
    def test_bad_query(self):
        for query in ("limit=0","limit=101","limit=abc","limit=1&limit=2","after=x","fixture_verdict=SECURE","token=secret"):
            self.assertEqual(self.get(self.history+"?"+query).status_code,400)
    def test_cross_org_nonmember_and_missing(self):
        self.record()
        for path in (self.dash,self.history):
            a=self.get(path,"foreign");b=self.get(path,"same");c=self.get(path.replace(self.pid,uid()))
            self.assertEqual((a.status_code,b.status_code,c.status_code),(404,404,404))
            self.assertEqual(a.content,b.content);self.assertEqual(b.content,c.content)
    def test_membership_and_revocation(self):
        self.record()
        with self.db.connection() as c:c.execute("INSERT INTO project_member VALUES (?,?,?,?)",(self.same.organization_id,self.pid,self.same.user_id,"viewer"))
        self.assertEqual(self.get(self.dash,"same").status_code,200)
        with self.db.connection() as c:c.execute("DELETE FROM project_member WHERE user_id=?",(self.same.user_id,))
        self.assertEqual(self.get(self.dash,"same").status_code,404)
        self.assertEqual(self.get(self.history,"same").status_code,404)
    def test_detail_matches_history(self):
        rid=self.record("FAIL");r=self.get(self.history+"/"+rid)
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()["summary"]["fixture_verdict"],"FAIL")
        self.assertIsNone(r.json()["receipt"]["security_verdict"])
        self.assertEqual(self.get(self.history+"/"+rid,"foreign").status_code,404)
    def test_no_credentials_and_wrong_scheme(self):
        for h in ({},{"Authorization":"Basic eA=="},{"Authorization":"AtlasMachine test"}):
            self.assertEqual(self.client.get("/api/v1/portal/docs",headers=h).status_code,401)
    def test_human_revocation(self):
        jti=uid();h=self.h(jti=jti)
        self.assertEqual(self.client.get(self.dash,headers=h).status_code,200)
        self.directory.revoked.add((ISS,jti))
        self.assertEqual(self.client.get(self.dash,headers=h).status_code,401)
    def test_directory_outage(self):
        self.directory.offline=True
        r=self.get(self.dash);self.assertEqual(r.status_code,503);self.assertNotIn("secret",r.text)
    def test_package_inventory_no_install_authority(self):
        d=self.get("/api/v1/portal/packages").json()
        self.assertEqual(len(d["items"]),5);self.assertFalse(d["registry_deployed"])
        for row in d["items"]:
            self.assertEqual(row["availability"],"not-published");self.assertIsNone(row["download_url"])
            self.assertFalse(row["installation_authorized"])
    def test_knowledge_explicit_limits(self):
        d=self.get("/api/v1/portal/knowledge").json()
        self.assertEqual(len(d["items"]),1);r=d["items"][0]
        self.assertEqual(r["objective_id"],"AE-OBJ-001");self.assertEqual(r["technique"],"AML.T0053")
        self.assertEqual(r["applicability"],"undetermined");self.assertFalse(r["official_support"])
        self.assertFalse(r["execution_authorized"])
    def test_docs_and_unknown(self):
        d=self.get("/api/v1/portal/docs").json();self.assertEqual(len(d["items"]),5)
        for item in d["items"]:
            r=self.get("/api/v1/portal/docs/"+item["slug"]);self.assertEqual(r.status_code,200)
            self.assertTrue(r.json()["paragraphs"])
        self.assertEqual(self.get("/api/v1/portal/docs/unknown").status_code,404)
    def test_docs_no_live_install_commands(self):
        r=self.get("/api/v1/portal/docs/installation").json()
        self.assertNotIn("https://",str(r));self.assertIn("not deployed",str(r))
    def test_corrupt_summary_refuses_whole_projection(self):
        self.record()
        with self.db.connection() as c:c.execute("UPDATE report_summary SET raw=?",(b"{}",))
        self.assertEqual(self.get(self.dash).status_code,503);self.assertEqual(self.get(self.history).status_code,503)
    def test_missing_audit_refuses_projection(self):
        self.record()
        with self.db.connection() as c:c.execute("DELETE FROM report_accept_audit")
        self.assertEqual(self.get(self.dash).status_code,503);self.assertEqual(self.get(self.history).status_code,503)
    def test_bad_repository_snapshot_and_bound(self):
        class Bad:
            def __init__(self,snap):self.snap=snap
            def snapshot(self,*_):return self.snap
        for snap in (ProjectSnapshot(self.project,tuple([("x",None)]*1001)),ProjectSnapshot(Project(uid(),"wrong","","","owner"),())):
            with TestClient(build_portal_app(human=self.human,projects=self.projects,reports=self.reports,portal=Portal(Bad(snap)))) as c:
                self.assertEqual(c.get(self.dash,headers=self.h()).status_code,503)
    def test_no_execution_or_ingest(self):
        for path in ("/api/v1/sync/reports","/simple/","/execute","/api/v1/enroll"):
            self.assertEqual(self.client.post(path,headers=self.h()).status_code,404)
        r=self.get("/api/v1/portal/status");self.assertFalse(r.json()["execution_authorized"])
        self.assertFalse(r.json()["registry_deployed"])
        self.assertEqual(r.headers["cache-control"],"no-store")
    def test_project_isolation_with_same_run(self):
        rid=self.record()
        with self.db.connection() as c:
            raw,pin=c.execute("SELECT raw,digest FROM report_summary WHERE run_id=?",(rid,)).fetchone()
        import json
        d=json.loads(raw);d["project_id"]=self.foreign_pid
        g=MachineGrant(uid(),self.foreign.organization_id,self.foreign_pid,uid(),1,"a"*64,"b"*64,"c"*64,SDK_SHA,1,99)
        self.reports.accept(g,canonical(d))
        self.assertEqual(len(self.get(self.history).json()["items"]),1)
        a=self.get(f"/api/v1/projects/{self.foreign_pid}/reports/{rid}","foreign")
        self.assertEqual(a.status_code,200);self.assertEqual(a.json()["summary"]["project_id"],self.foreign_pid)
    def test_openapi_matches_contract(self):
        import json
        contract=json.loads((Path(__file__).resolve().parents[1]/"contracts"/"portal-openapi-v1.json").read_text(encoding="utf-8"))
        schema=build_portal_app().openapi()
        self.assertEqual(schema,contract)
        self.assertEqual(schema["info"]["version"],"0.1.4")
        self.assertEqual(len(schema["paths"]),11)
        for path,operations in schema["paths"].items():
            if path.startswith("/api/v1/"):
                for operation in operations.values():
                    self.assertEqual(operation["security"],[{"HumanBearer":[]}])
        self.assertIn("Dashboard",schema["components"]["schemas"])
        self.assertIn("History",schema["components"]["schemas"])
    def test_snapshot_run_correlation(self):
        rid=self.record()
        with self.db.connection() as c:
            raw,pin=c.execute("SELECT raw,digest FROM report_summary WHERE run_id=?",(rid,)).fetchone()
        class Bad:
            def snapshot(_,p,project,limit):return ProjectSnapshot(self.project,((uid(),Accepted(raw,pin)),))
        with TestClient(build_portal_app(human=self.human,projects=self.projects,reports=self.reports,portal=Portal(Bad()))) as c:
            self.assertEqual(c.get(self.dash,headers=self.h()).status_code,503)
