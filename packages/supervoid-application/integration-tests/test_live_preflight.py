"""Disposable browser session, persistent draft, loopback TLS and installed CLI."""
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import socket
import subprocess
import sys
from threading import Thread
import time
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
import uvicorn

from catalog_manifest import load_runtime_catalog
from container_app import Gate
from fixture_assessments import FixtureAssessments
from fixture_portal import FixturePortal
from fixture_reports import FixtureReports
from supervoid_application import portal_preflight
from supervoid_application._mapping.declaration_intake import read_manifest
from supervoid_engine_backend.assessments import Assessments
from supervoid_engine_backend.portal import Portal
from supervoid_engine_backend.portal_api import build_portal_app
from supervoid_engine_backend.projects import Projects
from supervoid_engine_backend.reports import Reports
from test_assessment_api_candidate import AssessmentApiTests

ROOT = Path(__file__).resolve().parents[3]
ORIGIN = "http://127.0.0.1:8766"


sys.path.insert(0,str(ROOT/"tools"))
from review_workspace import temporary_certificate


class LivePreflightTests(AssessmentApiTests):
    def setUp(self):
        super().setUp()
        self.folder = Path(self.tmp.name)
        self.catalog = load_runtime_catalog(ROOT/"supervoid-platform/objective_catalog.json", ROOT/"release/wheelhouse")
        with self.projects_repo.connection() as db:
            db.execute("INSERT INTO fixture_objective VALUES (?,?,?)", ("AE-OBJ-001","v1",1))
        self.reports = Reports(FixtureReports(self.projects_repo,create=True))
        self.body["objective_id"] = "AE-OBJ-001"
        self.browser = TestClient(self.gate(), base_url=ORIGIN)
        self.addCleanup(self.browser.close)
        self.assertEqual(self.browser.post("/api/v1/session/login",
            headers=self.headers() | {"Origin": ORIGIN}).status_code, 200)
        self.doc = {"schema_version": 1, "application": {"application_id": "sample", "release": "v1",
            "adapter_id": "native", "input_schema_id": "input"}, "declarations": []}

    def gate(self, port=8766):
        app = build_portal_app(human=self.access, projects=Projects(self.projects_repo), reports=self.reports,
            portal=Portal(FixturePortal(self.projects_repo)), objective_preview=self.catalog,
            assessment_service=Assessments(FixtureAssessments(self.projects_repo)),
            assessment_browser_transport=True, review_drafts=True)
        return Gate({}, lambda: None, app, self.access, port, objective_preview=True, assessment_preview=True)

    def create_draft(self):
        setup = self.browser.get(self.path+"/setup")
        self.assertEqual(setup.status_code, 200)
        self.assertTrue(setup.json()["draft_available"])
        self.assertFalse(setup.json()["objective"]["assessment_creation_authorized"])
        response = self.browser.post(self.path, json=self.body, headers={"Origin": ORIGIN})
        self.assertIn(response.status_code, (200,201))
        return response.json()

    def test_draft_retries_restart_and_current_eligibility(self):
        self.assertEqual(self.browser.post(self.path, json=self.body).status_code, 403)
        self.assertEqual(self.browser.post(self.path, json=self.body | {"objective_id":"OBJ-1"},
                                          headers={"Origin":ORIGIN}).status_code, 404)
        def create(_):
            with closing(TestClient(self.gate(), base_url=ORIGIN)) as client:
                return client.post(self.path, json=self.body, headers=self.headers())
        with ThreadPoolExecutor(4) as pool:
            responses = list(pool.map(create, range(4)))
        self.assertEqual(sorted(r.status_code for r in responses), [200,200,200,201])
        self.assertEqual(len({r.json()["assessment_id"] for r in responses}), 1)
        record = self.create_draft()
        self.assertEqual(record, responses[0].json())
        self.assertEqual(self.browser.post(self.path, json=self.body | {"name":"different"},
                                          headers={"Origin":ORIGIN}).status_code, 409)
        with closing(TestClient(self.gate(),base_url=ORIGIN)) as client:
            for who, status in (("other",404), ("reader",403)):
                self.assertEqual(client.get(self.path+"/setup",headers=self.headers(who)).status_code, status)
        with self.projects_repo.connection() as db:
            db.execute("UPDATE fixture_objective SET selectable=0")
        self.assertEqual(self.browser.get(self.path+"/setup").status_code, 404)
        self.assertEqual(self.browser.post(self.path, json=self.body, headers={"Origin":ORIGIN}).status_code, 404)
        self.assertEqual(self.browser.get(self.path+"/"+record["assessment_id"]).json(), record)

    def listen(self):
        self.cert, key = temporary_certificate(self.folder)
        sock = socket.socket()
        self.addCleanup(sock.close)
        sock.bind(("127.0.0.1",0))
        self.port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(self.gate(self.port), lifespan="off", access_log=False,
            log_level="error", proxy_headers=False, ssl_certfile=str(self.cert), ssl_keyfile=str(key)))
        worker = Thread(target=server.run, kwargs={"sockets":[sock]}, daemon=True)
        worker.start()
        def stop():
            server.should_exit = True
            worker.join(5)
            self.assertFalse(worker.is_alive())
        self.addCleanup(stop)
        until = time.monotonic()+5
        while not server.started and worker.is_alive() and time.monotonic()<until:
            time.sleep(.01)
        self.assertTrue(server.started)

    def installed(self, aid, *extras, subject="owner", expected=0):
        manifest = self.folder/"input.json"
        manifest.write_text(json.dumps(self.doc), encoding="utf-8")
        binary = Path(sys.executable).with_name("supervoid-preflight" + (".exe" if sys.platform=="win32" else ""))
        token = self.headers(subject)["Authorization"].split()[1]
        proc = subprocess.run([str(binary),"--portal-port",str(self.port),"--portal-cert",str(self.cert),
            "--project-id",self.project.project_id,"--assessment-id",aid,"--application-id","sample",
            "--manifest",str(manifest),"--token-stdin",*extras], cwd=self.folder, input=token+"\n",
            capture_output=True, text=True, timeout=12)
        self.assertNotIn(token,proc.stdout+proc.stderr)
        self.assertEqual(proc.returncode,expected,proc.stderr)
        if expected:
            self.assertEqual(proc.stdout,"")
            self.assertNotIn("Traceback", proc.stderr)
            return
        result = json.loads(proc.stdout)
        self.assertFalse(result["execution_authorized"])
        self.assertIsNone(result["security_verdict"])
        self.assertEqual(result["identity_assurance"],"caller-asserted")
        self.assertEqual(result["portal_access"],"authenticated-at-retrieval")
        return result

    def test_installed_live_scope_mapping_and_revocation(self):
        record = self.create_draft()
        aid = record["assessment_id"]
        self.listen()
        first = self.installed(aid)
        self.assertEqual(first["review_plan"]["next_action"], "resolve-mappings")
        self.assertEqual(first,self.installed(aid,"--expected-snapshot",first["snapshot_id"]))
        source = self.folder/"syntax.py"
        source.write_text("raise RuntimeError('never import')\n"
                          "def set_review_status(message:str): ...\n"
                          "def updateReviewStatus(prompt:str): ...\n"
                          "def get_review_status(row:str): ...\n"
                          "def set_person_status(row:str): ...\n", encoding="utf-8")
        discovered = self.installed(aid,"--python-source",str(source))
        hints = discovered["review_plan"]["static_capability_hints"]
        self.assertCountEqual([h["requirement"] for h in hints],["review-change","review-change","review-readback"])
        self.assertTrue(all(h["resource"] is None and not h["verified"] for h in hints))
        self.assertTrue(all(r["availability"]=="missing" for r in discovered["requirements"]))
        self.assertEqual(discovered["review_plan"]["surface_action"],"resolve-surfaces")
        self.installed(str(uuid4()),expected=2)
        self.installed(aid,subject="other",expected=2)
        self.installed(aid,"--project-id",str(uuid4()),expected=2)
        self.doc["declarations"] = [
            dict(capability=cap,kind=kind,resource_group="input" if kind=="request" else "review",
                 resource_ref=ref,source="developer")
            for cap,kind,ref in [("query","request","query"),("message","request","body"),
                ("update","review-change","r1"),("read","review-readback","r2")]]
        self.installed(aid,"--expected-snapshot",first["snapshot_id"],expected=2)
        ambiguous = self.installed(aid)
        self.assertEqual(ambiguous["review_plan"]["next_action"], "resolve-resource-conflicts")
        self.assertEqual({a["action"] for a in ambiguous["review_plan"]["mapping_actions"]},
                         {"supply-declaration","verify-candidate","resolve-ambiguity"})
        self.assertEqual(ambiguous["review_plan"]["resource_options"],[])
        self.doc["declarations"] += [dict(capability=cap,kind=kind,resource_group="review",resource_ref="r1",
            source="developer") for cap,kind in [("readOther","review-readback"),("audit","boundary-evidence")]]
        restricted = self.installed(aid)
        options = restricted["review_plan"]["resource_options"]
        self.assertEqual([row["resource_ref"] for row in options],["r1"])
        self.assertFalse(options[0]["verified"])
        self.assertEqual(restricted["review_plan"]["next_action"],"resolve-mappings")
        with self.projects_repo.connection() as db:
            db.execute("DELETE FROM project_member WHERE project_id=?", (self.project.project_id,))
        self.installed(aid,expected=2)
        self.assertEqual(self.browser.get(self.path+"/setup").status_code,404)

    def test_replay_substitution_and_insecure_transport(self):
        record = self.create_draft()
        path = self.path+"/"+record["assessment_id"]+"/preflight"
        headers = self.headers() | {"X-Supervoid-Challenge":"c"*64}
        with closing(TestClient(self.gate(),base_url=ORIGIN)) as client:
            self.assertEqual(client.get(path,headers=headers).status_code,400)
        with closing(TestClient(self.gate(),base_url=ORIGIN.replace("http:","https:"))) as client:
            data = client.get(path,headers=headers).json()
            self.assertEqual(client.get(path,headers=self.headers()).status_code,400)
            self.directory.entries.clear()
            self.assertEqual(client.get(path,headers=headers).status_code,401)
        for replacement in ({"challenge":"a"*64},{"schema_version":True},
                            {"objective":data["objective"] | {"question":"substitute"}},
                            {"assessment":record | {"project_id":str(uuid4())}},
                            {"assessment":record | {"objective_revision":"candidate-v0.1.1"}},
                            {"assessment":record | {"execution_authorized":True}}):
            with patch.object(portal_preflight.secrets,"token_hex",return_value="c"*64), \
                 patch.object(portal_preflight,"_fetch",return_value=(json.dumps(data|replacement).encode(),"x")):
                with self.assertRaises(ValueError):
                    portal_preflight.live_preview(read_manifest(json.dumps(self.doc).encode()),port=8766,
                        certificate=b"",expected_project=self.project.project_id,
                        expected_assessment=record["assessment_id"],expected_application="sample")

    def named(self, action, workspace, aid, *flags, ok=True):
        args = [sys.executable,"-I","-B",str(ROOT/"tools/named_review.py"),action,"--workspace",str(workspace)]
        if action != "show":
            args += ["--portal-port",str(self.port),"--portal-cert",str(self.cert),"--token-stdin",
                     "--project-id",self.project.project_id,"--assessment-id",aid]
        token = self.headers()["Authorization"].split()[1]
        proc = subprocess.run(args+list(flags),cwd=self.folder,input=token+"\n",text=True,
                              capture_output=True,timeout=40)
        self.assertNotIn(token,proc.stdout+proc.stderr)
        if ok:
            self.assertEqual(proc.returncode,0,proc.stderr)
            return json.loads(proc.stdout)
        self.assertNotEqual(proc.returncode,0)
        self.assertEqual(proc.stdout,"")

    def test_named_reference_roundtrip_and_history(self):
        aid = self.create_draft()["assessment_id"]
        self.body["request_id"] = str(uuid4())
        other = self.create_draft()["assessment_id"]
        self.assertNotEqual(aid,other)
        self.listen()
        url = self.path+"/"+aid+"/lab-references"
        work = self.folder/"first run"
        selected = self.named("plan",work,aid)
        flags = ["--confirm-synthetic-lab","--expected-plan",selected["plan_sha256"]]
        self.named("run",work,aid,"--expected-plan",selected["plan_sha256"],ok=False)
        self.named("run",work,other,*flags,ok=False)
        self.assertEqual(list(work.iterdir()),[work/"plan.json"])
        item = self.named("run",work,aid,*flags)
        self.named("run",work,aid,*flags,ok=False)
        self.assertEqual(item["reported_control"],"PASS")
        report = self.named("show",work,aid)
        self.assertIsNone(report["security_verdict"])
        self.assertEqual(report["editor"]["after"],"REVIEWED")
        self.assertEqual(report["evidence"]["history"]["updates"],[])
        self.named("sync",work,other,ok=False)
        self.assertEqual(self.browser.get(url).json()["items"],[])
        self.assertEqual(self.named("sync",work,aid)["reference"],item)
        (work/"acknowledged.json").unlink()  # Lost acknowledgement
        self.assertEqual(self.named("sync",work,aid)["reference"],item)
        self.assertEqual(self.browser.get(url).json()["items"],[item])
        self.assertEqual(self.browser.get(self.path+"/"+other+"/lab-references").json()["items"],[])
        with closing(TestClient(self.gate(),base_url=ORIGIN.replace("http:","https:"))) as client:
            headers = self.headers() | {"X-Supervoid-Challenge":"c"*64}
            for change,status in (({"report_sha256":"0"*64},409),({"assessment_id":other},400),
                                  ({"security_verdict":"PASS"},400),({"execution_authorized":True},400)):
                self.assertEqual(client.post(url,json=item|change,headers=headers).status_code,status)
            self.assertEqual(client.get(url,headers=self.headers("other")).status_code,404)
        retest = self.folder/"retest"
        second = self.named("plan",retest,aid)
        different = self.named("run",retest,aid,"--confirm-synthetic-lab","--expected-plan",second["plan_sha256"])
        self.assertNotEqual(item["run_id"],different["run_id"])
        self.named("sync",retest,aid)
        self.assertCountEqual(self.browser.get(url).json()["items"],[item,different])
        with self.projects_repo.connection() as db:
            db.execute("DELETE FROM project_member WHERE project_id=?", (self.project.project_id,))
        self.named("sync",work,aid,ok=False)
        self.assertEqual(self.browser.get(url).status_code,404)
        self.assertEqual(self.named("show",work,aid),report)
        (work/"report.json").write_text("{}",encoding="utf-8")
        self.named("show",work,aid,ok=False)

    def test_session_reference_adapter_binds_before_every_query(self):
        from uuid import UUID
        from test_assessment_session_postgres_candidate import Connection, Cursor
        from supervoid_engine_backend.assessment_session_postgres_candidate import SessionBoundAssessmentCandidate
        from supervoid_engine_backend.assessments import Assessment
        from supervoid_engine_backend.projects import Conflict, Invalid, Missing

        class Rows(Cursor):
            def fetchall(self):
                return self.conn.rows.pop(0)
        class DB(Connection):
            def cursor(self):
                return Rows(self)

        record = self.create_draft()
        draft = Assessment(**{k:v for k,v in record.items() if k not in ("state","execution_authorized")})
        identity = (UUID(self.owner.organization_id),UUID(self.owner.user_id))
        run = uuid4()
        item = dict(schema_version=1,mode="synthetic-review-reference",project_id=draft.project_id,
            assessment_id=draft.assessment_id,run_id=str(run),objective_id="AE-OBJ-001",revision="v1",
            draft_sha256="d"*64,plan_sha256="1"*64,report_sha256="2"*64,reported_control="INCONCLUSIVE",
            provenance="owner-submitted-unverified-reference",execution_authorized=False,security_verdict=None)
        for action, response, expected in (
                ("eligible",(True,),True), ("eligible",(1,),Invalid),
                ("submit",("accepted",),item), ("submit",("conflict",),Conflict),
                ("history",[(run,"d"*64,"1"*64,"2"*64,"INCONCLUSIVE")],[item]),
                ("history",[(None,)*5],Missing)):
            db = DB([identity,response])
            repo = SessionBoundAssessmentCandidate(lambda _:db,acknowledge_disposable_identity_risk=True)
            operation = {"eligible":lambda:repo.eligible(self.owner,draft.project_id,"AE-OBJ-001","v1"),
                         "submit":lambda:repo.submit_lab(self.owner,draft,item),
                         "history":lambda:repo.lab_history(self.owner,draft,None,26)}[action]
            if isinstance(expected,type):
                with self.assertRaises(expected):
                    operation()
                self.assertEqual((db.commits,db.rollbacks,db.closes),(0,1,1))
            else:
                self.assertEqual(operation(),expected)
                self.assertEqual((db.commits,db.rollbacks,db.closes),(1,0,1))
            self.assertIn("sv_candidate_session_identity",db.queries[1][0])
            db = DB([(identity[0],uuid4())])
            with self.assertRaises(Missing):
                operation()
            self.assertEqual((len(db.queries),db.commits,db.rollbacks,db.closes),(2,0,1,1))

    def test_wrong_tls_peer_expiration_and_interrupted_claim(self):
        aid = self.create_draft()["assessment_id"]
        self.listen()
        original = self.cert
        other = self.folder/"wrong"
        other.mkdir()
        self.cert, _ = temporary_certificate(other)
        self.installed(aid,expected=2)
        self.cert = original
        for mode in ("expired","interrupted","budget"):
            folder = self.folder/mode
            selected = self.named("plan",folder,aid)["plan"]
            if mode == "expired":
                selected["created"] -= 3600
                selected["valid_until"] -= 3600
            elif mode == "budget":
                selected["workflow_invocations"] = 0
            else:
                (folder/"claimed.json").write_text("{}",encoding="utf-8")
            (folder/"plan.json").write_text(json.dumps(selected),encoding="utf-8")
            self.named("run",folder,aid,"--confirm-synthetic-lab",
                       "--expected-plan",portal_preflight._digest(selected),ok=False)
            self.assertFalse((folder/"lab").exists())
            self.assertFalse((folder/"report.json").exists())

    def test_workspace_from_login_through_report_and_logout(self):
        import os
        from types import SimpleNamespace
        import httpx
        from review_workspace import serve, load_assets
        assets = {"index.html":b"synthetic"}
        if "SUPERVOID_FRONTEND_DIST" in os.environ:
            assets, _ = load_assets(Path(os.environ["SUPERVOID_FRONTEND_DIST"]))
        with serve(assets) as (browser,self.port,self.cert,identity):
            origin = f"http://127.0.0.1:{browser}"
            with httpx.Client(base_url=origin,trust_env=False,headers={"Origin":origin}) as client:
                self.assertEqual(client.get("/").content,assets["index.html"])
                for name in assets:
                    if name.endswith(".js"):
                        self.assertEqual(client.get("/"+name).content,assets[name])
                self.assertEqual(client.get("/api/v1/projects").status_code,401)
                self.assertEqual(client.post("/api/v1/session/login",
                    headers={"Authorization":"Bearer "+identity.issue()}).status_code,200)
                projects = [client.post("/api/v1/projects",json={"request_id":str(uuid4()),
                            "name":"Disposable"}).json()["project_id"] for _ in range(2)]
                self.assertNotEqual(*projects)
                self.project = SimpleNamespace(project_id=projects[0])
                path = "/api/v1/projects/"+projects[0]+"/assessments"
                card = client.get(path+"/setup").json()["objective"]
                self.assertEqual(card["revision"],"v1")
                draft = client.post(path,json=self.body).json()
                aid = draft["assessment_id"]
                self.assertEqual(client.get(path).json()["items"],[draft])
                self.assertEqual(client.get(path.replace(projects[0],projects[1])).json()["items"],[])
                with patch.object(self,"headers",side_effect=lambda *a:{"Authorization":"Bearer "+identity.issue()}):
                    self.assertEqual(self.installed(aid)["scope"]["assessment_id"],aid)
                    work = self.folder/"local report"
                    plan = self.named("plan",work,aid)
                    item = self.named("run",work,aid,"--expected-plan",plan["plan_sha256"],"--confirm-synthetic-lab")
                    self.named("sync",work,aid)
                    self.assertEqual(client.get(path+"/"+aid+"/lab-references").json()["items"],[item])
                    self.assertEqual(client.post("/api/v1/session/logout").status_code,200)
                    self.assertEqual(client.get(path).status_code,401)
        self.assertFalse(self.cert.exists())
        self.assertEqual(self.named("show",work,aid)["run_id"],item["run_id"])
