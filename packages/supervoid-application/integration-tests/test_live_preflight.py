"""Disposable browser session, persistent draft, loopback TLS and installed CLI."""
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from ipaddress import ip_address
import json
from pathlib import Path
import socket
import subprocess
import sys
from threading import Thread
import time
from unittest.mock import patch
from uuid import uuid4

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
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


def temporary_certificate(folder):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = datetime.now(timezone.utc)
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "synthetic-loopback")])
    leaf = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(minutes=1))
            .not_valid_after(now+timedelta(minutes=10))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ip_address("127.0.0.1"))]), False)
            .sign(key, hashes.SHA256()))
    cert, secret = folder/"portal.pem", folder/"temporary-key.pem"
    cert.write_bytes(leaf.public_bytes(serialization.Encoding.PEM))
    secret.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                         serialization.NoEncryption()))
    return cert, secret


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
