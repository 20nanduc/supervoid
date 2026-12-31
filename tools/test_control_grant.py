"""Independent synthetic approval, installed CLI and transactional portal. No target."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
from threading import Barrier
import unittest
from unittest.mock import patch
from uuid import uuid4

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from supervoid import application_cli as cli, application_review as review, control_grant
from supervoid_application.evidence import canonical
from supervoid_application.portal_preflight import _digest

sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_live_capture import CaptureFixture
import review_evidence
import test_application_profile


class ControlTests(CaptureFixture):
    with_authority = True

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        test_application_profile.Profile.setUpClass()

    def setUp(self):
        self.authority = Ed25519PrivateKey.generate()
        super().setUp()
        self.args = a = self.bridge.args
        for attr,name in (("plan","application-plan"),("policy","application-policy"),
                          ("registration","registration"),("owner","owner"),("lease","lease"),
                          ("binding","binding")):
            setattr(a,attr,self.folder/(name+".json"))
        vars(a).update(self.opts,role="reporter",action="control-message",out=self.folder/"message")
        out = cli.execute(a)
        self.claims = cli.load(a.out)
        self.assertEqual(_digest(self.claims),out["message_sha256"])
        self.assertFalse(out["execution_authorized"])
        self.active = Path(str(self.file)+".reporter.grant.json")
        self.packet = self.install(self.claims)
        a.action = "reserve-control"
        a.grant = self.active

    def install(self,claims,key=None):
        grant = dict(statement=claims,signature=(key or self.authority).sign(canonical(claims)).hex())
        self.active.write_bytes(canonical(grant))
        return dict(self.start,action="reserve-control",role=claims["role"],digest=_digest(grant))

    def inspect(self):
        return cli.registration_status(self.plan,self.receipt,self.policy,cli.live(self.args))

    def test_installed_claim_and_recovery(self):
        result = cli.execute(self.args)
        self.assertFalse(result["execution_authorized"])
        self.assertIsNone(result["security_verdict"])
        self.assertEqual(self.inspect()["claims"],{"reporter":result})
        self.assertEqual(self.inspect()["reservation"]["captures"],{})
        self.post(self.packet,409)
        self.post(self.install(dict(self.claims,nonce=str(uuid4()))),409)

    def test_independently_resigned_substitutions(self):
        c = self.claims
        changes = dict(role="editor",run_id=str(uuid4()),issued=c["expires"],expires=c["issued"]-1,
                       nonce="invalid",attempt=str(uuid4()),domain="passive-observation-only",
                       execution_authorized=True,limits=None)
        for name,value in c.items():
            if name.endswith("_sha256"):
                changes[name] = ("1" if value[0]=="0" else "0")+value[1:]
        cases = list(changes.items())+[("issued",float(c["issued"])),("expires",True),("nonce",123)]
        for name,value in (("iterations",2),("workflow_invocations",3),("model_calls",1),
                           ("iterations",True),("editor_controls",0)):
            cases.append(("limits",c["limits"]|{name:value}))
        for name,value in cases:
            with self.subTest(field=name,value=value),self.assertRaises(ValueError):
                self.install(c|{name:value})
                control_grant.verify(cli.load(self.active),self.plan,self.receipt,self.policy,
                                     self.owner,self.lease,self.bound,"reporter")
        self.assertFalse(self.inspect()["claims"])

    def test_concurrent_claims_lost_reply_and_replay(self):
        barrier = Barrier(2)
        def attempt(_):
            barrier.wait(timeout=5)
            headers = self.portal.h(scope="projects:read projects:write")
            return self.client.post(self.path,content=canonical(self.packet),headers=headers|
                {"x-supervoid-challenge":"b"*64,"content-type":"application/json"}).status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(attempt,range(2))),[200,409])
        self.post(self.packet,409)
        claims = self.inspect()["claims"]
        self.assertEqual(list(claims),["reporter"])
        self.assertEqual(claims["reporter"]["grant_sha256"],self.packet["digest"])

    def test_cancel_is_terminal(self):
        self.post(dict(self.query,action="cancel"))
        self.post(self.packet,400)
        self.assertEqual(self.inspect()["claims"],{})

    def test_untrusted_authority_or_record_substitution(self):
        for key in [*self.keys.values(),Ed25519PrivateKey.generate()]:
            self.post(self.install(self.claims,key),400)
        for envelope in (self.owner,self.receipt,self.bound,self.lease):
            self.active.write_bytes(canonical(envelope))
            self.post(dict(self.packet,digest=_digest(envelope)),400)
        for key in [*self.policy["keys"].values(),"0"*64]:
            with self.assertRaises(ValueError):
                review.validate_policy(dict(self.policy,authority_key=key))
        self.assertFalse(self.inspect()["claims"])

    def test_expired_or_future_or_changed_context(self):
        for now in (self.claims["expires"],self.claims["issued"]-1):
            with patch.object(control_grant,"time") as clock:
                clock.time.return_value = now
                self.post(self.packet,400)
        self.post(self.packet,403,scope="projects:read")
        self.post(dict(self.packet,digest="0"*64),400)
        self.post(dict(self.packet,request=dict(self.plan,principal_sha256="0"*64)),400)
        self.args.configuration_file.write_text('{"changed":true}')
        before = len(self.submitted)
        with self.assertRaises(ValueError):
            cli.execute(self.args)
        self.assertEqual(len(self.submitted),before)
        self.assertFalse(self.inspect()["claims"])

    def test_actor_membership_and_policy_rechecked(self):
        self.post(self.packet,404,path=self.path.replace(self.portal.pid,self.portal.foreign_pid))
        self.file.write_bytes(canonical(self.policy|{"authority_key":"0"*64}))
        self.post(self.packet,400)
        self.file.write_bytes(canonical(self.policy))
        with self.portal.db.connection() as db:
            db.execute("DELETE FROM project_member WHERE project_id=?",(self.portal.pid,))
        self.post(self.packet,404)
        with self.portal.db.connection() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM control_claim").fetchone(),(0,))

    def test_no_activation_on_old_schema_or_replay_after_key_rotation(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from supervoid_engine_backend.projects import Invalid
        def attach(installation):
            app = FastAPI()
            with patch.object(review_evidence,"installation",return_value=installation):
                review_evidence.attach_reviews(app,self.portal.db,self.portal.human,self.catalog,b"",self.file,
                    application_pin=_digest(self.policy),registration_key=self.key)
            return self.enterContext(TestClient(app,base_url="https://testserver"))
        with self.portal.db.connection() as db:
            db.execute("UPDATE synthetic_installation SET transport=?",("b"*64,))
        self.client = attach("b"*64)
        self.post(self.packet,400)
        with self.portal.db.connection() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM control_claim").fetchone(),(0,))
            db.executescript("DROP TABLE control_claim; PRAGMA user_version=5;")
        with self.assertRaises(Invalid):
            attach("b"*64)

    def test_withdrawal_during_commit_rolls_back(self):
        read = review_evidence.read_local
        seen = 0
        def withdraw(path):
            nonlocal seen
            if path==self.active:
                seen += 1
                if seen==2:
                    self.active.unlink()
            return read(path)
        with patch.object(review_evidence,"read_local",side_effect=withdraw):
            self.post(self.packet,503)
        self.assertEqual(seen,2)
        self.assertEqual(self.inspect()["reservation"]["captures"],{})
        self.assertFalse(self.inspect()["claims"])
        self.post(self.packet,503)
        self.post(self.install(self.claims))
        self.assertEqual(set(self.inspect()["claims"]),{"reporter"})

    def test_editor_requires_prior_control_and_distinct_nonce(self):
        reporter = self.packet
        self.active = Path(str(self.file)+".editor.grant.json")
        def editor():
            return control_grant.statement(self.plan,self.receipt,self.policy,self.owner,
                                           self.lease,self.bound,"editor")
        self.post(self.install(editor()),400)
        self.post(reporter)
        self.post(self.install(editor()),400)
        self.post(self.start)
        self.post(dict(self.start,action="close-capture",digest="a"*64))
        self.post(self.install(dict(editor(),nonce=self.claims["nonce"])),409)
        self.post(self.install(editor()))
        self.assertEqual(set(self.inspect()["claims"]),set(review.ROLES))
        self.assertIsNone(self.inspect()["security_verdict"])

    def test_no_retroactive_claim(self):
        self.post(self.start)
        self.post(self.packet,409)
        self.assertFalse(self.inspect()["claims"])


if __name__=="__main__":
    unittest.main()
