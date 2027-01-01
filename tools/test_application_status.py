"""In-process registration API checks. No listener or application execution."""
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from supervoid import application_review as api
from supervoid_application.evidence import binding, canonical

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/"tools"))
import test_application_integration  # test-only module search paths
import test_application_records as controls
import test_portal
from catalog_manifest import load_runtime_catalog
from fixture_assessments import FixtureAssessments
import review_evidence
import review_store
from supervoid_engine_backend.assessments import Assessment


class RegistrationFixture(unittest.TestCase):
    strict = False
    with_authority = False
    @classmethod
    def setUpClass(cls):
        test_portal.PortalTests.setUpClass()
        cls.catalog = load_runtime_catalog(ROOT/"supervoid-platform/objective_catalog.json", ROOT/"release/wheelhouse")

    def setUp(self):
        self.portal = portal = test_portal.PortalTests()
        self.addCleanup(portal.doCleanups)
        portal.setUp()
        draft = Assessment(str(uuid4()),portal.pid,"Review","AE-OBJ-001","v1","2026-01-01T00:00:00Z")
        FixtureAssessments(portal.db).install_fixture_schema()
        who = portal.p
        setup = controls.ApplicationRecordTests()
        setup.setUp()
        self.key = setup.installation
        public = setup.scope["installation_sha256"]
        with portal.db.connection() as db:
            db.executescript(review_store.SCHEMA[review_store.SCHEMA.index("CREATE TABLE synthetic_installation"):]
                             +review_store.EVIDENCE+review_store.APPLICATION+(review_store.LIFECYCLE + review_store.CAPTURE if self.strict else ""))
            if self.with_authority:
                db.executescript(review_store.CONTROL)
            db.execute("INSERT INTO synthetic_installation VALUES (1,?,?,?,?)",
                       (who.organization_id,who.user_id,public,"test"))
            db.execute("INSERT INTO fixture_objective VALUES (?,?,1)",(draft.objective_id,draft.objective_revision))
            db.execute("INSERT INTO fixture_assessment VALUES (?,?,?,?,?,?,?,?,?)",
                       (draft.assessment_id,who.organization_id,portal.pid,who.user_id,str(uuid4()),
                        draft.name,draft.objective_id,draft.objective_revision,draft.created_at))
        principal = api._digest([who.organization_id,who.user_id,portal.pid])
        self.policy = setup.policy | binding(draft.public(),principal,public)
        connection_hash = api._digest("connection")
        if self.strict:
            import test_auto_connect
            if self.with_authority:
                import test_application_profile
                profile = test_application_profile.Profile()
                self.addCleanup(profile.doCleanups)
                profile.setUp()
                bridge = profile.c
            else:
                bridge = test_auto_connect.Contracts()
                bridge.card = self.catalog.get("AE-OBJ-001","v1")
                bridge.setUp()
            self.bridge = bridge
            self.addCleanup(bridge.doCleanups)
            bridge.data.update(assessment=draft.public(),access_binding=principal)
            bridge.args.project_id,bridge.args.assessment_id = portal.pid,draft.assessment_id
            if getattr(self,"schema_mode",False):
                bridge.as_schema()
                bridge.args.adapter_id = "langgraph-v1"
            if self.with_authority:
                profile.sign()
                setup.keys["owner"] = profile.key
                self.policy["keys"]["owner"] = bridge.args.owner_key
                self.policy["authority_key"] = self.authority.public_key().public_bytes_raw().hex()
                if hasattr(self,"runtime_keys"):
                    self.policy["runtime_keys"] = self.runtime_keys
            self.connection = bridge.accept()
            self.policy.update(api.requirements(self.connection,binding(draft.public(),principal,public)))
            self.assertEqual(self.policy["profile"],api.lifecycle.PROFILE)
            connection_hash = self.connection["connection_sha256"]
        self.keys = setup.keys
        self.file = Path(portal.tmp.name)/"public-policy"
        self.file.write_bytes(canonical(self.policy))
        app = FastAPI()
        with patch.object(review_evidence,"installation",return_value=public):
            review_evidence.attach_reviews(app,portal.db,portal.human,self.catalog,b"",self.file,
                application_pin=api._digest(self.policy),registration_key=setup.installation)
        self.client = TestClient(app,base_url="https://testserver")
        self.addCleanup(self.client.close)
        self.path = portal.base+"/assessments/"+draft.assessment_id+"/application-reviews"
        self.plan = api.template(self.policy,connection_hash,str(uuid4()),int(time.time()))
        self.receipt = self.post(dict(registration=self.plan)).json()["receipt"]
        self.query = dict(action="status",request=self.plan,registration=self.receipt)

    def post(self,document,code=200,scope="projects:read projects:write",user="owner",path=None):
        response = self.client.post(path or self.path,content=canonical(document),
            headers=self.portal.h(user,scope=scope)|{"x-supervoid-challenge":"a"*64,"content-type":"application/json"})
        self.assertEqual(response.status_code,code,response.text)
        return response


class InSessionPolicy(RegistrationFixture):
    strict = True

    def setUp(self):
        super().setUp()
        app = FastAPI()
        self.activate = review_evidence.attach_reviews(app,self.portal.db,self.portal.human,self.catalog,
            b"",None,registration_key=self.key,current_owner=self.portal.p)
        self.client = TestClient(app,base_url="https://testserver")
        self.addCleanup(self.client.close)
        self.enterContext(patch.object(review_evidence,"installation",return_value=self.policy["installation_sha256"]))

    def test_terminal_only_and_one_active_policy(self):
        self.post(self.query,404)
        self.post({"policy":self.policy},404)
        self.assertEqual(self.activate(self.file,api._digest(self.policy)),
                         (self.portal.pid,self.plan["assessment_id"]))
        self.assertEqual(self.post(self.query).json()["receipt"]["state"],"pending")
        with self.assertRaises(review_evidence.Invalid):
            self.activate(self.file,api._digest(self.policy))
        self.file.write_bytes(canonical(dict(self.policy,expires=self.policy["expires"]+1)))
        self.post(self.query,400)

    def test_reject_wrong_scope_and_expired_policy_before_activation(self):
        with self.assertRaises(ValueError):
            self.activate(self.file,"0"*64)
        for changes in [dict(installation_sha256="f"*64),dict(principal_sha256="a"*64),
                        dict(draft_sha256="c"*64),dict(assessment_id=str(uuid4())),
                        dict(not_before=1,expires=2),dict(assessment_id=self.portal.pid)]:
            packet = dict(self.policy,**changes)
            self.file.write_bytes(canonical(packet))
            with self.assertRaises((review_evidence.Invalid,review_evidence.Missing,ValueError)):
                self.activate(self.file,api._digest(packet))
            self.post(self.query,404)
        self.file.write_bytes(canonical(self.policy))
        self.activate(self.file,api._digest(self.policy))
        self.post(self.query)

    def test_membership_and_objective_rechecked(self):
        with self.portal.db.connection() as db:
            db.execute("UPDATE fixture_objective SET selectable=0")
        with self.assertRaises(review_evidence.Missing):
            self.activate(self.file,api._digest(self.policy))
        with self.portal.db.connection() as db:
            db.execute("UPDATE fixture_objective SET selectable=1")
        self.activate(self.file,api._digest(self.policy))
        self.post(self.query)
        with self.portal.db.connection() as db:
            db.execute("DELETE FROM project_member WHERE project_id=?",(self.portal.pid,))
        self.post(self.query,404)


class RegistrationTests(RegistrationFixture):
    def test_cancel_is_permanent_idempotent_and_preserves_the_request(self):
        status = self.post(self.query,scope="projects:read").json()["receipt"]
        self.assertEqual(status,api.review_status(self.plan,self.receipt,"pending",None))
        self.post(self.query|dict(action="cancel"),403,scope="projects:read")
        for action in ("cancel","cancel","status"):
            status = self.post(self.query|dict(action=action)).json()["receipt"]
            self.assertEqual(status,api.review_status(self.plan,self.receipt,"cancelled",None))
        self.post(dict(registration=self.plan),409)
        packet,_ = controls.records(self.keys,self.plan,self.receipt)
        self.post(packet,400)
        with self.portal.db.connection() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM evidence_request").fetchone(),(1,))
            self.assertEqual(db.execute("SELECT count(*) FROM signed_review").fetchone(),(0,))

    def test_cannot_cancel_completed_and_status_rechecks_receipts(self):
        packet,_ = controls.records(self.keys,self.plan,self.receipt)
        ack = self.post(packet).json()["receipt"]
        self.post(self.query|dict(action="cancel"),409)
        lookup = dict(action="recover-report",run_id=self.plan["run_id"],policy_sha256=api._digest(self.policy),
                      report_sha256=ack["report_sha256"])
        self.assertEqual(self.post(lookup).json()["receipt"]["packet"],packet)
        status = self.post(self.query).json()["receipt"]
        self.assertEqual(status,api.review_status(self.plan,self.receipt,"synchronized",ack["report_sha256"]))
        with self.portal.db.connection() as db:
            db.execute("UPDATE signed_review SET report_hash=?",("c"*64,))
        self.post(self.query,400)
        self.post(lookup,404)

    def test_missing_foreign_and_revoked(self):
        self.post(self.query,404,path=self.path.replace(self.portal.pid,self.portal.foreign_pid))
        self.post(self.query,404,user="same",scope="projects:read")
        self.post(self.query|dict(registration=self.receipt|dict(nonce="c"*64)),400)
        self.post(self.query|dict(request=self.plan|dict(run_id=str(uuid4()))),400)
        with self.portal.db.connection() as db:
            db.execute("DELETE FROM project_member WHERE project_id=?",(self.portal.pid,))
        self.post(self.query,404)
        self.post(self.query|dict(action="cancel"),404)

    def test_schema_and_policy_drift(self):
        self.post(self.query|dict(action="resume"),400)
        self.post(self.query|dict(unexpected=True),400)
        self.file.write_bytes(canonical(self.policy|dict(expires=self.policy["expires"]+1)))
        self.post(self.query,400)

    def test_expiration_never_reopens_the_window(self):
        with patch.object(review_evidence,"time") as clock:
            clock.time.return_value = self.plan["valid_until"]+1
            self.assertEqual(self.post(self.query).json()["receipt"]["state"],"window-closed")
            self.post(dict(registration=self.plan),400)


if __name__ == "__main__":
    unittest.main()
