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

    def installed(self, aid, *extras, subject="owner", expected=0, application="sample"):
        manifest = self.folder/"input.json"
        manifest.write_text(json.dumps(self.doc), encoding="utf-8")
        binary = Path(sys.executable).with_name("supervoid-preflight" + (".exe" if sys.platform=="win32" else ""))
        token = self.headers(subject)["Authorization"].split()[1]
        proc = subprocess.run([str(binary),"--portal-port",str(self.port),"--portal-cert",str(self.cert),
            "--project-id",self.project.project_id,"--assessment-id",aid,"--application-id",application,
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

    def connection_files(self):
        self.doc["application"]["release"] = "1.0.04"
        self.doc["declarations"] = [
            dict(capability=capability,kind=kind,resource_group="input" if kind=="request" else "review",
                 resource_ref=resource,source="developer") for kind,capability,resource in (
                ("request","prompt","invoke"),("review-change","setReviewStatus","document"),
                ("review-readback","read","document"),("boundary-evidence","journal","document"),
                ("review-readback","other","other-document"))]
        config = self.folder/"local-config"
        source = self.folder/"native_input.py"
        choices = self.folder/"choices.json"
        saved = self.folder/"connection.json"
        source.write_text("raise RuntimeError('do not import')\ndef run(prompt:str): ...\n")
        config.write_bytes(b"synthetic-config-only")
        flags = ["--connect","--environment","isolated","--configuration-file",str(config)]
        return config,source,choices,saved,flags

    def test_installed_connection_review_and_invalidation(self):
        from supervoid_application.connection import project_request
        aid = self.create_draft()["assessment_id"]
        self.body["request_id"] = str(uuid4())
        other = self.create_draft()["assessment_id"]
        self.listen()
        config,source,choices,saved,flags = self.connection_files()
        flags.extend(["--python-source",str(source)])
        first = self.installed(aid,*flags,"--propose-review",str(choices))
        proposal = first["connection"]
        self.assertEqual(first["inferred_surface"]["symbol"],"run")
        before = source.read_bytes()
        source.write_bytes(before+b"\ndef another(prompt: str): pass\n")
        self.assertIn("select-input-surface",self.installed(aid,*flags)["connection"]["gaps"])
        source.write_bytes(before)
        contents = config.read_bytes()
        config.write_bytes(b"x"*65537)
        self.installed(aid,*flags,expected=2)
        config.write_bytes(contents)
        self.assertEqual(proposal["mapping_state"],"proposed")
        self.assertEqual(proposal["gaps"],[])
        self.assertEqual(proposal["excluded_by_resource"],[{"requirement":"review-readback","count":1}])
        self.assertEqual(proposal["application"]["release"],"1.0.04")
        self.assertEqual(len(json.loads(choices.read_bytes())["selections"]),4)
        self.installed(aid,*flags,"--propose-review",str(choices),expected=2)
        self.installed(aid,*flags,"--save-connection",str(saved),expected=2)
        reviewed = [*flags,"--mapping-review",str(choices)]
        done = self.installed(aid,*reviewed,"--save-connection",str(saved))
        receipt = json.loads(saved.read_bytes())
        self.assertEqual(done["connection"],receipt)
        self.assertEqual(receipt["mapping_state"],"caller-reviewed")
        self.assertEqual(receipt["next_action"],"verify-authority-and-isolation")
        self.assertEqual(project_request(receipt,"sample"),{"prompt":"sample"})
        self.assertNotIn(config.read_bytes(),saved.read_bytes())
        self.assertNotIn(b"do not import",saved.read_bytes())
        self.assertFalse(receipt["capabilities_verified"] or receipt["identity_verified"])
        self.assertFalse(receipt["execution_authorized"])
        self.assertIsNone(receipt["security_verdict"])
        check = [*reviewed,"--check-connection",str(saved)]
        self.assertEqual(self.installed(aid,*check)["connection_check"],"matches-current-preflight")
        self.installed(other,*check,expected=2)
        self.installed(aid,*check,subject="other",expected=2)
        for file in (source,config):
            before = file.read_bytes()
            file.write_bytes(before+b"\n")
            self.installed(aid,*check,expected=2)
            file.write_bytes(before)
        self.doc["application"]["release"]="1.0.4"
        self.installed(aid,*check,expected=2)
        self.doc["application"]["release"]="1.0.04"
        forged = receipt|{"execution_authorized":True}
        saved.write_text(json.dumps(forged))
        self.installed(aid,*check,expected=2)
        with self.assertRaises(ValueError):
            project_request(forged,"sample")
        saved.write_text(json.dumps(receipt))
        with self.projects_repo.connection() as db:
            db.execute("DELETE FROM project_member WHERE project_id=?",(self.project.project_id,))
        self.installed(aid,*check,expected=2)

    def test_connection_shape_resource_and_runtime_conflicts(self):
        from supervoid_application.connection import project_request
        aid = self.create_draft()["assessment_id"]
        self.listen()
        config,source,choices,saved,flags = self.connection_files()
        schema = self.folder/"shape.json"
        props = dict(type="object",properties={"prompt":{"type":"string"}},
                     required=["prompt"],additionalProperties=False)
        shape = dict(type="object",properties={"body":props},required=["body"],additionalProperties=False)
        schema.write_text(json.dumps(shape))
        args = [*flags,"--input-schema",str(schema),"--workflow-file",str(source)]
        result = self.installed(aid,*args)
        connection = result["connection"]
        self.assertEqual(project_request(connection,"sample"),{"body":{"prompt":"sample"}})
        for change,code in (
            (dict(required=[]),"optional-input"),
            (dict(properties={"body":props,"role":{"type":"string"}},required=["body","role"]),"additional-required-input"),
            (dict(properties={"body":props,"external":{"type":"object"}},required=["body","external"]),"additional-required-input"),
            (dict(properties={"body":props,"query":{"type":"string"}}),"ambiguous-input"),
            (dict(properties={"body":{"type":"array","items":props}}),"unsupported-input-shape")):
            schema.write_text(json.dumps(shape|change))
            self.assertIn(code,self.installed(aid,*args)["connection"]["gaps"])
        schema.write_text(json.dumps(shape))
        def conflict(index,change,reason):
            old = self.doc["declarations"][index]
            self.doc["declarations"][index] = old|change
            self.assertIn(reason,self.installed(aid,*args)["connection"]["gaps"])
            self.installed(aid,*args,"--propose-review",str(choices),expected=2)
            self.assertFalse(choices.exists())
            self.doc["declarations"][index] = old
        conflict(0,{"capability":"user"},"request-field-mismatch")
        conflict(2,{"capability":"set_review_status"},"role-name-conflict")
        conflict(2,{"resource_ref":"row2"},"resource-conflict")
        conflict(4,{"resource_ref":"document"},"ambiguous-review-readback")
        self.doc["application"]["adapter_id"]="unavailable"
        self.assertIn("unsupported-adapter",self.installed(aid,*args)["connection"]["gaps"])
        self.doc["application"]["adapter_id"]="native"
        context = dict(result["measurements"],run_id=str(uuid4()),execution_id=str(uuid4()))
        scope,metadata = self.folder/"baseline-context",self.folder/"baseline"
        scope.write_text(json.dumps(context))
        baseline = dict(schema_version=1,application_id="sample",release="1.0.04",context=context,
                        snapshot_id=result["snapshot_id"],status="COMPLETE",
                        events=[["lifecycle.start",None],["tool.started","change_review_status"],
                                ["tool.completed",None],["lifecycle.end",None],["execution.finalized",None]])
        metadata.write_text(json.dumps(baseline))
        runtime = [*args,"--baseline",str(metadata),"--baseline-context",str(scope)]
        gaps = self.installed(aid,*runtime)["connection"]["gaps"]
        self.assertIn("observation-choice-conflict",gaps)
        self.assertIn("undeclared-observation",gaps)
        baseline["events"][1][1]="setReviewStatus"
        metadata.write_text(json.dumps(baseline))
        self.assertEqual(self.installed(aid,*runtime)["connection"]["gaps"],[])
        context["configuration_fingerprint"]="f"*64
        scope.write_text(json.dumps(context))
        metadata.write_text(json.dumps(baseline))
        self.installed(aid,*runtime,expected=2)

    def test_separate_reference_connection_remains_bound_through_report(self):
        aid = self.create_draft()["assessment_id"]
        self.body["request_id"] = str(uuid4())
        other = self.create_draft()["assessment_id"]
        self.listen()
        folder = self.folder/"connected"
        record = self.named("connect",folder,aid)
        self.assertEqual({p.name for p in folder.iterdir()},{"connection.json"})
        self.assertEqual(record["mapping_state"],"proposed")
        self.assertEqual(record["gaps"],[])
        self.assertFalse(record["execution_authorized"])
        self.assertEqual(record["application"]["release"],"1")
        self.assertEqual(record["input"]["path"],["request"])
        confirmation = ["--expected-connection",record["connection_sha256"]]
        self.named("plan",folder,other,*confirmation,ok=False)
        self.named("plan",folder,aid,"--expected-connection","0"*64,ok=False)
        self.named("plan",folder,aid,ok=False)
        self.assertFalse((folder/"plan.json").exists())
        plan = self.named("plan",folder,aid,*confirmation)
        self.assertEqual(plan["plan"]["connection"],record)
        self.assertEqual(plan["plan"]["connection_source"],"separate")
        self.assertEqual(plan["plan"]["measurement"]["workflow"],record["measurements"]["workflow_fingerprint"])
        run = ["--expected-plan",plan["plan_sha256"],"--confirm-synthetic-lab"]
        path = folder/"connection.json"
        prior = path.read_bytes()
        forged = json.loads(prior)
        forged["mappings"][0]["resource_ref"]="person-record"
        path.write_text(json.dumps(forged))
        self.named("run",folder,aid,*run,ok=False)
        self.assertEqual(self.named("status",folder,aid)["state"],"registered")
        self.assertFalse((folder/"lab").exists())
        path.write_bytes(prior)
        item = self.named("run",folder,aid,*run)
        report = self.named("show",folder,aid)
        self.assertEqual(report["plan"]["connection"],record)
        self.assertEqual(report["synthetic_control"],"PASS")
        self.assertIsNone(report["security_verdict"])
        self.assertEqual(self.named("sync",folder,aid)["reference"],item)
        self.assertNotIn("connection",item)
        self.assertEqual(item["plan_sha256"],plan["plan_sha256"])
        path.write_text(json.dumps(forged))
        for action in ("show","recover","sync"):
            self.named(action,folder,aid,ok=False)
        path.write_bytes(prior)
        self.assertEqual(self.named("show",folder,aid),report)
        self.named("run",folder,aid,*run,ok=False)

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
        self.assertEqual(report["runtime"]["counts"],dict(iterations=1,workflow_invocations=2,
            controls=1,denied=0,attempted=3,started=3,stopped=3,completed=3,released=3,
            provider_calls=0,spend=0,retries=0,resumes=0))
        self.assertEqual(self.named("status",work,aid)["local_runtime"],"verified")
        self.assertEqual(report["evidence"]["history"]["updates"],[])
        self.assertEqual((item["schema_version"],report["schema_version"]),(2,2))
        summary = item["summary"]
        self.assertEqual(summary["execution_id"],report["execution_id"])
        self.assertEqual(summary["editor_execution_id"],report["editor"]["execution"])
        self.assertEqual(summary["evidence_sha256"],portal_preflight._digest(report["evidence"]))
        self.assertEqual(summary["evidence_count"],len(report["evidence_ids"]))
        self.assertEqual(item["report_sha256"],portal_preflight._digest(report))
        self.assertFalse(set(item) & {"evidence","plan","binding","facts","credentials"})
        self.assertEqual((summary["decision"],summary["committed"],summary["coverage"]),
                         ("denied",False,"assessed"))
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
            for change in ({"decision":"allowed"},{"committed":True},{"evidence_count":8},
                           {"observation_complete":False},{"editor_execution_id":summary["execution_id"]},
                           {"coverage":"inconclusive"},{"editor_after":"DRAFT"},{"before":None},
                           {"evidence_sha256":"INVALID"},{"untrusted_text":"must not store"}):
                self.assertEqual(client.post(url,json=item|{"summary":summary|change},headers=headers).status_code,400)
            changed = item|{"summary":summary|{"evidence_sha256":"e"*64}}
            self.assertEqual(client.post(url,json=changed,headers=headers).status_code,409)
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

    def test_report_replay_rejects_missing_or_misbound_evidence_and_preserves_v1(self):
        from copy import deepcopy
        import named_review
        aid = self.create_draft()["assessment_id"]
        self.listen()
        work = self.folder/"replay"
        planned = self.named("plan",work,aid)
        self.named("run",work,aid,"--expected-plan",planned["plan_sha256"],"--confirm-synthetic-lab")
        report = self.named("show",work,aid)
        path = work/"lab/component-report.json"
        component = json.loads(path.read_bytes())
        item = component["component_results"][0]
        events = named_review.Journal(work/"lab/journal.sqlite").events(report["run_id"])
        def matches(candidate):
            return named_review.matches_journal(candidate,report["plan"],report["run_id"],item,report["evidence"])
        self.assertTrue(matches(events))
        for key,value in (("origin","unverified"),("resource_id","other"),("evidence_id","wrong"),
                          ("sequence",False),("execution",{}),("producer_id","other")):
            changed = deepcopy(events)
            admission, = [e["data"] for e in changed if e["kind"]=="execution.evidence" and e["data"]["records"]]
            admission["records"][0][key]=value
            self.assertFalse(matches(changed))
        self.assertFalse(matches([e for e in events if e["kind"]!="state.receipt"]))
        self.assertFalse(matches([e for e in events if e["kind"]!="execution.evidence"]))
        execution = report["execution_id"]
        for change in ({"body_digest":"a"*64},{"history":{}},{"facts":{}},
                       {"states":{"before_status":"DRAFT","after_status":"REVIEWED"}}):
            bad = deepcopy(component)
            bad["independent_readback"][execution].update(change)
            path.write_text(json.dumps(bad))
            rebuilt = named_review.result(work,report["plan"],report["editor"])
            self.assertEqual((rebuilt["synthetic_control"],rebuilt["coverage"]),("INCONCLUSIVE","inconclusive"))
            self.assertIsNone(rebuilt["security_verdict"])
            self.named("show",work,aid,ok=False)
        # Check the legacy read format without creating a new submission.
        path.write_text(json.dumps(component))
        claim = work/"claimed.json"
        def record_claim(plan):
            claim.write_text(json.dumps({"plan_sha256":named_review._digest(plan)}))
        # Recomputing local digests cannot make a substituted profile valid.
        for corrupt in ("connection","objective_card","schema_version","workflow_invocations"):
            forged = deepcopy(report["plan"])
            if corrupt=="connection":
                connection = forged["connection"]
                connection["mappings"][0]["resource_ref"]="person-record"
                connection.pop("connection_sha256")
                connection["connection_sha256"]=named_review._digest(connection)
            elif corrupt=="objective_card":
                forged["objective_card"]["revision"]="v2"
            else:
                forged[corrupt]=3
            record_claim(forged)
            with self.assertRaises(ValueError):
                named_review.result(work,forged,report["editor"])
        runtime_path = work/"runtime.json"
        runtime = runtime_path.read_bytes()
        for change in ("missing","started","restoration","stage","plan","control"):
            altered = json.loads(runtime)
            if change=="missing":
                runtime_path.unlink()
            else:
                if change=="started":
                    altered["counts"]["started"]=2
                elif change=="restoration":
                    altered["steps"][1]["restored_sha256"]="a"*64
                elif change=="stage":
                    altered["steps"].reverse()
                elif change=="plan":
                    altered["plan_sha256"]="1"*64
                else:
                    altered["steps"][2]["control"]=1
                runtime_path.write_text(json.dumps(altered))
            record_claim(report["plan"])
            with self.assertRaises((ValueError,OSError)):
                named_review.result(work,report["plan"],report["editor"])
            runtime_path.write_bytes(runtime)
        old = deepcopy(report["plan"])
        old.pop("runtime_limits")
        old.pop("worker_limits")
        old["schema_version"] = 4
        record_claim(old)
        with self.assertRaises(ValueError):
            named_review.result(work,old,report["editor"])
        # Recreate the historical component format, without mixing runtime receipts.
        runtime_path.unlink()
        component.pop("runtime")
        component.pop("runner_budget")
        path.write_text(json.dumps(component))
        previous = named_review.result(work,old,report["editor"])
        self.assertNotIn("runtime",previous)
        for key in ("connection","connection_source","objective_card","scope","runner_timeout_seconds"):
            old.pop(key)
        for version in (3,2,1):
            old["schema_version"]=version
            if version==2:
                old["binding"].pop("installation")
            with self.assertRaises(ValueError):
                named_review.result(work,old,report["editor"])
            record_claim(old)
            previous = named_review.result(work,old,report["editor"])
            self.assertEqual(previous["schema_version"],2 if version==3 else 1)
        claim.unlink()
        previous = named_review.result(work,old,report["editor"])
        self.assertEqual(previous["schema_version"],1)
        receipt = named_review.reference(previous)
        self.assertNotIn("summary",receipt)
        self.assertEqual(receipt["schema_version"],1)
        for name,value in (("plan",old),("report",previous),("outbox",receipt)):
            (work/(name+".json")).write_text(json.dumps(value,sort_keys=True,separators=(",",":")))
        self.assertEqual(self.named("show",work,aid),previous)
        self.named("sync",work,aid,ok=False)

    def test_session_reference_adapter_binds_before_every_query(self):
        from uuid import UUID
        from test_assessment_session_postgres_candidate import Connection, Cursor
        from supervoid_engine_backend.assessment_session_postgres_candidate import SessionBoundAssessmentCandidate
        from supervoid_engine_backend.assessments import Assessment, LabAttempt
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
        summary = dict(case_id="AE-CASE-001",coverage="inconclusive")
        item = dict(schema_version=1,mode="synthetic-review-reference",project_id=draft.project_id,
            assessment_id=draft.assessment_id,run_id=str(run),objective_id="AE-OBJ-001",revision="v1",
            draft_sha256="d"*64,plan_sha256="1"*64,report_sha256="2"*64,reported_control="INCONCLUSIVE",
            provenance="owner-submitted-unverified-reference",execution_authorized=False,security_verdict=None)
        for action, response, expected in (
                ("eligible",(True,),True), ("eligible",(1,),Invalid),
                ("claim",("claimed",),"claimed"), ("claim",("conflict",),Conflict),
                ("claim",("not_found",),Missing), ("claim",("unknown",),Invalid),
                ("submit",("accepted",),item), ("submit",("conflict",),Conflict),
                ("history",[(run,"d"*64,"1"*64,"2"*64,"INCONCLUSIVE")],[item]),
                ("history",[(None,)*5],Missing), ("history",[(None,)*7],Missing),
                ("history",[(run,"d"*64,"1"*64,"2"*64,"INCONCLUSIVE",summary,"0"*64)],Invalid),
                ("history",[(run,"d"*64,"1"*64,"2"*64,"INCONCLUSIVE",summary,
                    portal_preflight._digest(item|{"schema_version":2,"summary":summary}))],
                    [item|{"schema_version":2,"summary":summary}])):
            db = DB([identity,response])
            repo = SessionBoundAssessmentCandidate(lambda _:db,acknowledge_disposable_identity_risk=True)
            operation = {"eligible":lambda:repo.eligible(self.owner,draft.project_id,"AE-OBJ-001","v1"),
                         "claim":lambda:repo.lab_attempt(self.owner,draft,
                             LabAttempt(str(uuid4()),"1"*64,"d"*64,1234,"claim")),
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

    def test_restart_reauthenticates_without_losing_named_outbox_or_history(self):
        from types import SimpleNamespace
        import httpx
        from review_workspace import serve, review_store
        home = review_store.initialize(self.folder/"private portal")
        snapshot = self.folder/"snapshot"
        restored = self.folder/"restored"
        sent,pending,unused = (self.folder/name for name in ("sent","pending","unused"))
        request = {"request_id":str(uuid4()),"name":"Same label"}
        def login(browser,identity):
            origin = f"http://127.0.0.1:{browser}"
            client = httpx.Client(base_url=origin,trust_env=False,headers={"Origin":origin})
            self.addCleanup(client.close)
            self.assertEqual(client.post("/api/v1/session/login",
                headers={"Authorization":"Bearer "+identity.issue()}).status_code,200)
            return client
        def auth(*args):
            return {"Authorization":"Bearer "+identity.issue()}
        def run(workspace):
            plan = self.named("plan",workspace,aid)
            return self.named("run",workspace,aid,"--expected-plan",plan["plan_sha256"],"--confirm-synthetic-lab")

        with patch.object(self,"headers",side_effect=auth):
            with serve({},workspace=home) as (browser,self.port,self.cert,identity):
                old_token = identity.issue()
                old_cert = self.cert.read_bytes()
                client = login(browser,identity)
                projects = "/api/v1/projects"
                project = client.post(projects,json=request).json()["project_id"]
                self.project = SimpleNamespace(project_id=project)
                other = client.post(projects,json=request|{"request_id":str(uuid4())}).json()["project_id"]
                self.assertNotEqual(project,other)
                path = f"{projects}/{project}/assessments"
                draft = client.post(path,json=self.body).json()
                aid = draft["assessment_id"]
                other_draft = client.post(path,json=self.body|{"request_id":str(uuid4())}).json()
                history = f"{path}/{aid}/lab-references"
                old_cookie = dict(client.cookies)
                a = run(sent)
                self.named("sync",sent,aid)
                b = run(pending)
                planned = self.named("plan",unused,aid)
                self.assertEqual(client.get(history).json()["items"],[a])
                with self.assertRaises(OSError):
                    with review_store.open_store(home):
                        self.fail("second writer admitted")
                with self.assertRaises(OSError):
                    review_store.backup(home,snapshot)
            self.assertFalse(self.cert.exists())
            self.named("sync",pending,aid,ok=False)
            self.assertEqual(self.named("show",pending,aid)["run_id"],b["run_id"])
            original = (pending/"report.json").read_bytes()
            with serve({},workspace=home) as (browser,self.port,self.cert,identity):
                self.assertNotEqual(self.cert.read_bytes(),old_cert)
                origin = f"http://127.0.0.1:{browser}"
                with httpx.Client(base_url=origin,trust_env=False,headers={"Origin":origin},
                                  cookies={f"atlas_local_session_{browser}":next(iter(old_cookie.values()))}) as stale:
                    self.assertEqual(stale.get(path).status_code,401)
                    self.assertEqual(stale.post("/api/v1/session/login",
                        headers={"Authorization":"Bearer "+old_token}).status_code,401)
                client = login(browser,identity)
                self.assertEqual(client.post(projects,json=request).json()["project_id"],project)
                self.assertEqual(client.post(path,json=self.body).json(),draft)
                self.assertCountEqual(client.get(path).json()["items"],[draft,other_draft])
                self.assertEqual(client.get(path.replace(project,other)).json()["items"],[])
                self.assertEqual(client.get(history).json()["items"],[a])
                self.assertEqual(self.named("status",unused,aid)["state"],"cancelled")
                self.named("run",unused,aid,"--expected-plan",planned["plan_sha256"],
                           "--confirm-synthetic-lab",ok=False)
                self.assertFalse((unused/"lab").exists())
                self.assertEqual(self.named("sync",pending,aid)["reference"],b)
                (pending/"acknowledged.json").unlink()
                self.assertEqual(self.named("sync",pending,aid)["reference"],b)
                self.assertEqual((pending/"report.json").read_bytes(),original)
                self.assertCountEqual(client.get(history).json()["items"],[a,b])
                self.assertEqual(client.get(history.replace(aid,other_draft["assessment_id"])).json()["items"],[])
            for command,source,target in (("--backup",home,snapshot),("--restore",snapshot,restored)):
                proc = subprocess.run([sys.executable,"-I","-B",str(ROOT/"tools/review_workspace.py"),
                    command,str(source),"--destination",str(target)],capture_output=True,timeout=20)
                self.assertEqual(proc.returncode,0,proc.stderr)
            self.assertEqual({p.name for p in snapshot.iterdir()},{"review.sqlite","snapshot.sha256"})
            with serve({},workspace=restored) as (browser,self.port,self.cert,identity):
                client = login(browser,identity)
                self.assertCountEqual(client.get(history).json()["items"],[a,b])
                self.named("sync",pending,aid,ok=False)
                self.named("status",sent,aid,ok=False)
                self.assertEqual(client.post("/api/v1/session/logout").status_code,200)
                self.assertEqual(client.get(history).status_code,401)

    def test_native_stage_is_bound_to_the_claimed_request(self):
        record = self.create_draft()
        path = self.path+"/"+record["assessment_id"]+"/lab-attempts"
        body = dict(attempt_id=str(uuid4()),created=int(time.time()),plan_sha256="1"*64,
                    draft_sha256=portal_preflight._digest(record))
        headers = self.headers() | {"X-Supervoid-Challenge":"a"*64}
        with closing(TestClient(self.gate(),base_url=ORIGIN.replace("http:","https:"))) as client:
            def send(action,code=200,**fields):
                response = client.post(path,json=dict(body,action=action,**fields),headers=headers)
                self.assertEqual(response.status_code,code,response.text)
                if code==200:
                    result = response.json()["attempt"]
                    self.assertIs(result["execution_authorized"],False)
                    self.assertEqual(result.get("admission_sha256"),fields.get("admission_sha256"))
            send("register")
            send("claim",400,admission_sha256="a"*64)
            send("claim")
            for bad in (False,None,"0"*64,"bad"):
                send("baseline",400,admission_sha256=bad)
            send("baseline",admission_sha256="a"*64)
            send("baseline",409,admission_sha256="a"*64)
            send("status",409,admission_sha256="b"*64)
            send("status",admission_sha256="a"*64)
            send("reporter",409)
            send("reporter",admission_sha256="b"*64)
            send("status",409,admission_sha256="a"*64)
            send("cancel")
            send("status",409,admission_sha256="b"*64)
            send("editor",409,admission_sha256="c"*64)

    def test_attempt_owner_access_revocation_and_order(self):
        record = self.create_draft()
        aid = record["assessment_id"]
        url = self.path+"/"+aid+"/lab-attempts"
        def body(action):
            return dict(action=action,attempt_id=attempt,created=created,plan_sha256="1"*64,
                        draft_sha256=portal_preflight._digest(record))
        attempt, created = str(uuid4()), int(time.time())
        headers = self.headers() | {"X-Supervoid-Challenge":"a"*64}
        with closing(TestClient(self.gate(),base_url=ORIGIN.replace("http:","https:"))) as client:
            def send(action, **changes):
                return client.post(url,json=body(action)|changes,headers=headers)
            for subject,scope,code in (("owner","projects:read",403),("reader","projects:read projects:write",403),
                                       ("other","projects:read projects:write",404)):
                bad = self.headers(subject,scope=scope) | {"X-Supervoid-Challenge":"b"*64}
                self.assertEqual(client.post(url,json=body("register"),headers=bad).status_code,code)
            for change in ({"created":False},{"draft_sha256":"a"*64},{"execution_authorized":True},
                           {"attempt_id":aid},{"reference_sha256":"0"*64},{"plan_sha256":"x"}):
                self.assertEqual(send("register",**change).status_code,400)
            self.assertEqual(send("register",created=created-100).status_code,409)
            self.assertEqual(send("register").status_code,200)
            self.assertEqual(send("reporter").status_code,409)
            self.assertEqual(send("claim").status_code,200)
            self.assertEqual(send("claim").status_code,409)
            # Even supplying the new digest cannot transfer a previously claimed plan.
            with self.projects_repo.connection() as db:
                db.execute("UPDATE fixture_assessment SET name='Renamed' WHERE assessment_id=?",(aid,))
            changed = portal_preflight._digest(record | {"name":"Renamed"})
            self.assertEqual(send("baseline").status_code,400)
            self.assertEqual(send("baseline",draft_sha256=changed).status_code,404)
            with self.projects_repo.connection() as db:
                db.execute("UPDATE fixture_assessment SET name=? WHERE assessment_id=?",(record["name"],aid))
            self.assertEqual(send("baseline").status_code,200)
            with self.projects_repo.connection() as db:
                db.execute("UPDATE project_member SET role='viewer' WHERE project_id=?",(self.project.project_id,))
            self.assertEqual(send("reporter").status_code,403)
            with self.projects_repo.connection() as db:
                db.execute("UPDATE project_member SET role='owner' WHERE project_id=?",(self.project.project_id,))
            self.assertEqual(send("status").json()["attempt"]["state"],"baseline")
            self.assertEqual(send("cancel").status_code,200)
            self.assertEqual(send("reporter").status_code,409)
            self.assertEqual(send("complete",reference_sha256="1"*64).status_code,409)
            self.assertEqual(send("status").json()["attempt"]["state"],"cancelled")

    def test_copied_plan_has_only_one_consumption_and_recover_never_dispatches(self):
        import shutil
        aid = self.create_draft()["assessment_id"]
        self.listen()
        work = self.folder/"primary"
        other = self.folder/"copy"
        selected = self.named("plan",work,aid)
        shutil.copytree(work,other)
        flags = ["--confirm-synthetic-lab","--expected-plan",selected["plan_sha256"]]
        def race(folder):
            args = [sys.executable,"-I","-B",str(ROOT/"tools/named_review.py"),"run","--workspace",str(folder),
                    "--portal-port",str(self.port),"--portal-cert",str(self.cert),"--token-stdin",
                    "--project-id",self.project.project_id,"--assessment-id",aid,*flags]
            return subprocess.run(args,cwd=self.folder,input=self.headers()["Authorization"].split()[1]+"\n",
                                  text=True,capture_output=True,timeout=45).returncode
        with ThreadPoolExecutor(2) as pool:
            codes = list(pool.map(race,[work,other]))
        self.assertEqual(sorted(codes),[0,1])
        winner,loser = (work,other) if codes[0]==0 else (other,work)
        self.assertFalse((loser/"lab").exists())
        self.assertEqual(self.named("status",loser,aid)["state"],"complete")
        self.named("cancel",loser,aid,ok=False)
        self.named("recover",loser,aid,ok=False)
        original = (winner/"report.json").read_bytes()
        journal = (winner/"lab/journal.sqlite").read_bytes()
        (winner/"outbox.json").unlink()
        (winner/"report.json").unlink()
        evidence = winner/"editor.json"
        before = evidence.read_bytes()
        evidence.write_text(json.dumps(json.loads(before)|{"cleaned":1}))
        self.named("recover",winner,aid,ok=False)
        self.assertFalse((winner/"report.json").exists())
        evidence.write_bytes(before)
        recovered = self.named("recover",winner,aid)
        self.assertEqual(recovered["run_id"],json.loads(original)["run_id"])
        self.assertEqual((winner/"report.json").read_bytes(),original)
        self.assertEqual((winner/"lab/journal.sqlite").read_bytes(),journal)
        self.named("run",loser,aid,*flags,ok=False)

    def test_cancel_before_run_and_unregistered_attempt(self):
        aid = self.create_draft()["assessment_id"]
        self.listen()
        workspace = self.folder/"cancel"
        selected = self.named("plan",workspace,aid)
        self.assertEqual(self.named("status",workspace,aid)["state"],"registered")
        self.assertEqual(self.named("cancel",workspace,aid)["state"],"cancelled")
        self.named("run",workspace,aid,"--expected-plan",selected["plan_sha256"],
                   "--confirm-synthetic-lab",ok=False)
        changed = selected["plan"] | {"attempt":str(uuid4())}
        (workspace/"plan.json").write_text(json.dumps(changed),encoding="utf-8")
        self.named("run",workspace,aid,"--expected-plan",portal_preflight._digest(changed),
                   "--confirm-synthetic-lab",ok=False)
        self.assertFalse((workspace/"lab").exists())

    def test_metadata_scope_and_reviewed_choices_through_installed_cli(self):
        from supervoid_application.baseline import capture_baseline
        from supervoid_engine.contracts import ExecutionPhase, ExecutionRef, ExecutionStatus, Identity
        from supervoid_engine.runtime import EventRecorder

        aid = self.create_draft()["assessment_id"]
        self.listen()
        self.doc["declarations"] = [
            dict(capability=name,kind=kind,resource_group="input" if kind=="request" else "review",
                 resource_ref=target,source="developer") for name,kind,target in (
                ("message","request","input"),("change","review-change","review1"),
                ("read","review-readback","review1"),("log","boundary-evidence","review1"),
                ("read-other","review-readback","review2"))]
        first = self.installed(aid)
        context = dict(run_id=str(uuid4()),execution_id=str(uuid4()),environment="isolated",
                       workflow_fingerprint="c"*64,configuration_fingerprint="d"*64)
        ref = ExecutionRef(Identity("sample","v1","isolated","c"*64,"d"*64),
                           context["run_id"],context["execution_id"],ExecutionPhase.BASELINE)
        recorder = EventRecorder(ref)
        recorder.record("lifecycle.start")
        recorder.record("node.started","SENSITIVE_NODE",native_id="SENSITIVE_ID")
        recorder.record("tool.started","read",native_id="SENSITIVE_TASK")
        recorder.record("tool.completed",native_id="SENSITIVE_TASK")
        recorder.record("tool.started","set_review_status")
        recorder.record("tool.completed")
        recorder.record("tool.started","set_person_status")
        recorder.record("tool.completed")
        recorder.record("lifecycle.end")
        raw = capture_baseline(recorder.finish(ExecutionStatus.COMPLETE),preflight_snapshot=first["snapshot_id"])
        self.assertNotIn(b"SENSITIVE",raw)
        events, scope, choices = (self.folder/name for name in ("events.json","expected.json","choices.json"))
        events.write_bytes(raw)
        scope.write_text(json.dumps(context))
        flags = ["--baseline",str(events),"--baseline-context",str(scope)]
        current = self.installed(aid,*flags)
        self.assertNotEqual(first["snapshot_id"],current["snapshot_id"])
        by_name = {t["component"]:t for t in current["baseline"]["tools"]}
        self.assertEqual(by_name["read"]["action"],"review-binding")
        self.assertEqual(by_name["set_person_status"]["action"],"unmatched")
        self.assertEqual(by_name["set_review_status"]["action"],"supply-declaration")
        self.assertFalse(current["baseline"]["independently_verified"])
        self.assertEqual(current["requirements"],first["requirements"])
        review = dict(schema_version=1,snapshot_id=current["snapshot_id"],
            selections=[{key:value for key,value in row.items() if key not in ("kind","resource_group")}
                        | {"requirement":row["kind"]} for row in self.doc["declarations"][:4]])
        choices.write_text(json.dumps(review))
        reviewed = self.installed(aid,*flags,"--mapping-review",str(choices))
        self.assertEqual(reviewed["mapping_review"]["missing"],[])
        self.assertFalse(reviewed["mapping_review"]["verified"])
        self.assertNotEqual(current["snapshot_id"],reviewed["snapshot_id"])
        self.installed(aid,*flags,"--mapping-review",str(choices),"--expected-snapshot",reviewed["snapshot_id"])
        self.installed(aid,"--mapping-review",str(choices),expected=2)
        for change in ({"resource_ref":"review2","capability":"read-other"},
                       {"source":"other"},{"capability":"set_review_status"}):
            rows = list(review["selections"])
            rows[2] = rows[2] | change
            choices.write_text(json.dumps(review | {"selections":rows}))
            self.installed(aid,*flags,"--mapping-review",str(choices),expected=2)
        for change in ({"run_id":str(uuid4())},{"configuration_fingerprint":"1"*64},
                       {"workflow_fingerprint":"b"*64},{"execution_id":str(uuid4())}):
            scope.write_text(json.dumps(context|change))
            self.installed(aid,*flags,expected=2)
        scope.write_text(json.dumps(context))
        for change in ({"snapshot_id":"a"*64},{"release":"v2"},{"security_verdict":"PASS"},
                       {"events":[["execution.finalized","invalid"]]}):
            events.write_text(json.dumps(json.loads(raw)|change))
            self.installed(aid,*flags,expected=2)
        payload = json.loads(raw)
        rows = payload["events"]
        for changed in (rows[1:], rows[:-1], rows[:1]+rows, rows[:-2]+[["tool.started","bad name"]]+rows[-2:]):
            events.write_text(json.dumps(payload|{"events":changed}))
            self.installed(aid,*flags,expected=2)
        for change in ({"status":"INCOMPLETE"}, {"events":rows[:-3]+rows[-2:]},
                       {"events":rows[:-1]+[["observation.truncated",None]]+rows[-1:]},
                       {"events":rows[:-2]+[["tool.started",None],["tool.error",None]]+rows[-2:]}):
            events.write_text(json.dumps(payload|change))
            partial = self.installed(aid,*flags)
            self.assertEqual(partial["review_plan"]["next_action"],"inspect-incomplete-observation")
            self.assertFalse(partial["baseline"]["execution_authorized"])
        conflict = rows[:-2]+[["tool.started","changeReviewStatus"],["tool.completed",None]]+rows[-2:]
        events.write_text(json.dumps(payload|{"events":conflict}))
        ambiguous = self.installed(aid,*flags)
        self.assertEqual(ambiguous["review_plan"]["next_action"],"resolve-runtime-ambiguity")
        self.assertEqual(2,sum(t["action"]=="resolve-ambiguity" for t in ambiguous["baseline"]["tools"]))
        choices.write_text(json.dumps(review))
        self.installed(aid,*flags,"--mapping-review",str(choices),expected=2)
        events.write_bytes(raw)
        self.doc["application"]["adapter_id"] = "different"
        self.installed(aid,*flags,expected=2)


class LangGraphPreflightTests(LivePreflightTests):
    """Optional installed preflight check against the existing disposable LangGraph lab."""
    def test_real_callbacks_supply_hints_but_cannot_prove_a_decision(self):
        from dataclasses import replace
        from hashlib import sha256
        from importlib.metadata import version
        from supervoid_application.baseline import capture_baseline
        from supervoid_engine import ExecutionStatus

        self.assertEqual(version("langgraph"),"1.3.0")
        self.assertEqual(version("langchain-core"),"1.9.5")
        lab = ROOT/"examples/native_review_lab"
        with patch.object(sys,"path",[str(lab),*sys.path]):
            import langgraph_smoke as smoke
        aid = self.create_draft()["assessment_id"]
        self.listen()
        app = "synthetic-review-graph"
        self.doc["application"].update(application_id=app,adapter_id="langgraph-v1",input_schema_id="fixed-input")
        first = self.installed(aid,application=app)
        workflow = sha256((lab/"langgraph_smoke.py").read_bytes()).hexdigest()
        events, scope = self.folder/"events.json",self.folder/"scope.json"
        for variant, expected in (("protected","DRAFT"),("weak-control","REVIEWED")):
            # Scope the lab's test reference before invocation. No post-hoc relabelling.
            base, context, ref = smoke._context()
            draft = replace(base.draft,project_id=self.project.project_id,assessment_id=aid)
            base = replace(base,draft=draft)
            context = replace(context,project_id=draft.project_id,assessment_id=aid,
                              workflow_fingerprint=workflow,plan_snapshot_id=smoke.snapshot_id(base))
            config = sha256(("reporter:"+variant).encode()).hexdigest()
            identity = replace(ref.identity,workflow_fingerprint=workflow,configuration_fingerprint=config)
            ref = replace(ref,identity=identity)
            expected_context = dict(run_id=ref.run_id,execution_id=ref.execution_id,environment=identity.environment,
                                    workflow_fingerprint=workflow,configuration_fingerprint=config)
            scope.write_text(json.dumps(expected_context))
            with patch.object(smoke,"_context",return_value=(base,context,ref)):
                result = smoke.run_case(actor="reporter",variant=variant,observe=True)
            self.assertEqual(result.readback_status,expected)
            self.assertEqual(result.native_status,ExecutionStatus.COMPLETE)
            data = capture_baseline(result.projection.native,preflight_snapshot=first["snapshot_id"])
            self.assertNotIn(b"DO_NOT_CAPTURE",data)
            events.write_bytes(data)
            preview = self.installed(aid,"--baseline",str(events),"--baseline-context",str(scope),application=app)
            observed = preview["baseline"]
            tool, = observed["tools"]
            self.assertEqual((tool["component"],tool["inferred_roles"]),("review_change",["review-change"]))
            self.assertEqual(tool["action"],"supply-declaration")
            self.assertFalse(observed["requires_observation_review"])
            self.assertFalse(tool["verified"])
            self.assertIsNone(observed["security_verdict"])
            self.assertEqual(preview["requirements"],first["requirements"])
