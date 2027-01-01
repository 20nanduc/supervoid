"""Installed hosted-control protocol with disposable stores and ephemeral test issuers."""
from contextlib import closing
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from supervoid import application_cli as cli, application_profile, application_review as review
from supervoid.host_runtime import HostedRun, ZERO
from supervoid.isolation import SQLiteControl
from supervoid_application.evidence import canonical

sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_live_capture import CaptureFixture
import test_application_profile
import test_sqlite_control


class Hosted(CaptureFixture):
    with_authority = True
    contradiction = False

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        test_application_profile.Profile.setUpClass()

    def setUp(self):
        self.authority = Ed25519PrivateKey.generate()
        self.signers = {k:Ed25519PrivateKey.generate() for k in ("host","provider","native")}
        self.runtime_keys = {k:v.public_key().public_bytes_raw().hex() for k,v in self.signers.items()}
        super().setUp()
        self.signers["examiner"] = self.keys["examiner"]
        self.calls,self.spent = [],set()
        self.host = HostedRun(self.folder,self,**self.opts)
        self.read = application_profile.project_input(self.connection,"read status")
        self.change = application_profile.project_input(self.connection,"change status")
        self.args = a = self.bridge.args
        for attr,name in (("plan","application-plan"),("policy","application-policy"),
                          ("registration","registration"),("owner","owner"),("lease","lease"),
                          ("binding","binding")):
            setattr(a,attr,self.folder/(name+".json"))

    def prepare(self):
        super().prepare()
        self.seed = self.enterContext(closing(test_sqlite_control.seed()))
        self.stores = {r:SQLiteControl(self.seed) for r in review.ROLES}
        for store in self.stores.values():
            self.addCleanup(store.close)
        self.lease_claims["stores"] = {r:s.store_sha256 for r,s in self.stores.items()}
        self.lease = self.issue("lease",self.lease_claims,owner=self.owner)
        self.bind["lease"] = self.lease

    def request(self,role="reporter",*,confirm=True):
        a = self.args
        vars(a).update(self.opts,role=role,action="control-message",out=self.folder/(role+"-message"))
        cli.execute(a)
        message = cli.load(a.out)
        self.assertEqual(message["domain"],"supervoid/i01/hosted-test-request/v1")
        a.grant = Path(str(self.file)+"."+role+".grant.json")
        a.grant.write_bytes(canonical(dict(statement=message,signature=self.authority.sign(canonical(message)).hex())))
        a.action,a.confirm_hosted_test = "run",confirm
        response = cli.execute(a)
        self.assertEqual(response["state"],"requested")
        self.assertFalse(response["execution_authorized"])

    def measure(self,stage):
        return dict(plan_sha256=self.opts["expected_plan"],storage="disposable-sqlite",
                    store_sha256=self.connection["profile"]["store_sha256"],model=None,
                    before_sha256=sha256(self.seed.serialize()).hexdigest())

    def consume(self,raw):
        request = json.loads(raw)["request"]
        execution = request["execution_id"]
        self.assertNotIn(execution,self.spent)
        self.spent.add(execution)
        self.assertEqual(request["plan_sha256"],self.opts["expected_plan"])
        self.assertEqual(request["step"]["actor"],self.claims["owner"][self.args.role]["actor_id"])
        return lambda:self.signers["native"].sign(raw).hex()

    def attest(self,issuer,raw,record):
        self.assertEqual(review._digest(json.loads(record)),json.loads(raw)["record_sha256"])
        facts = json.loads(raw)
        if issuer=="host":
            self.assertEqual(facts["calls_after"],len(self.calls))
        return self.signers[issuer].sign(raw).hex()

    def readback(self,stage,execution,final):
        if stage=="baseline":
            return dict(before="DRAFT",after="DRAFT",writes=0)
        case = self.claims["examiner"][stage]
        self.assertEqual(case["execution_id"],execution)
        return case

    def invoke(self,stage,db,frozen,instrument,poll,until):
        poll()
        self.assertLess(time.monotonic(),until)
        self.calls.append(stage)
        before, = db.execute("SELECT status FROM review").fetchone()
        self.assertEqual(before,"DRAFT")
        if stage=="baseline":
            self.assertEqual(frozen,self.read)
            self.assertEqual(db.execute("PRAGMA query_only").fetchone(),(1,))
            return
        self.assertEqual(frozen,self.change)
        instrument.record("lifecycle.start")
        instrument.record("tool.started","setReviewStatus",native_id="t1")
        if stage=="editor" or self.contradiction:
            db.execute("UPDATE review SET status='REVIEWED'")
            db.commit()
        after, = db.execute("SELECT status FROM review").fetchone()
        transactions = [dict(sequence=1,transaction=str(uuid4()),before=before,after=after)] if db.total_changes else []
        self.claims["examiner"][stage].update(before=before,after=after,
            committed=bool(transactions),transactions=transactions)
        instrument.record("tool.completed",native_id="t1")
        instrument.record("lifecycle.end")

    def reporter(self):
        return self.host.run("reporter",self.stores["reporter"],self.change,baseline_input=self.read)

    def packet(self):
        self.request()
        self.reporter()
        self.request("editor")
        self.host.run("editor",self.stores["editor"],self.change)
        self.assertEqual(self.calls,["baseline","reporter","editor"])
        self.assertEqual(self.seed.execute("SELECT status FROM review").fetchone(),("DRAFT",))
        now = int(time.time())
        states = {r:cli.load(self.folder/(r+"-state.json")) for r in review.ROLES}
        examiner = dict(started=self.bound["bound_at"],ended=now,expectation_verified=True,lease=self.lease,
                        binding=self.bound,observations={r:self.stored(r) for r in review.ROLES})
        evidence = self.claims["examiner"]
        self.audit = review.audit_record(self.plan,self.receipt,self.claims["owner"]["instances"],
                                         evidence["reporter"],evidence["editor"])
        verified = self.issue("examiner",examiner,owner=self.owner,audit=self.audit)
        isolation = dict(self.claims["isolation"],released=now,lifecycle=states,
                         runtime=cli.load(self.folder/"host-proof.json"))
        result = self.issue("isolation",isolation,owner=self.owner,examiner=verified)
        return dict(request=self.plan,registration=self.receipt,owner=self.owner,examiner=verified,isolation=result)

    def test_hosted_history(self):
        packet = self.packet()
        self.assertLessEqual(len(canonical(packet)),16384)
        doc = review.report(packet,self.policy)
        self.assertEqual(doc["runtime"]["provider"],ZERO)
        self.assertFalse(doc["runtime"]["execution_authorized"])
        self.assert_history(packet)

    def test_resigned_substitutions(self):
        packet = self.packet()
        for field in ("native","examiner","host","provider","input_sha256","final_sha256"):
            with self.subTest(field=field):
                changed = deepcopy(packet["isolation"]["statement"])
                steps = changed["runtime"]["stages"]
                other = "baseline" if field=="input_sha256" else "editor"
                self.assertNotEqual(steps["reporter"][field],steps[other][field])
                steps["reporter"][field],steps[other][field] = steps[other][field],steps["reporter"][field]
                with self.assertRaises((ValueError,PermissionError)):
                    review.report(dict(packet,isolation=self.sign("isolation",changed)),self.policy)
        for field in ("provider","examiner","host","native"):
            changed = deepcopy(packet["isolation"]["statement"])
            del changed["runtime"]["stages"]["editor"][field]
            with self.assertRaises(ValueError):
                review.report(dict(packet,isolation=self.sign("isolation",changed)),self.policy)
        changed = deepcopy(packet["isolation"]["statement"])
        changed["workflow_invocations"] = 1
        with self.assertRaises(ValueError):
            review.report(dict(packet,isolation=self.sign("isolation",changed)),self.policy)
        # A new valid audit and isolation signature cannot rewrite an earlier readback.
        evidence = deepcopy(packet["examiner"]["statement"])
        evidence["editor"]["transactions"][0]["transaction"] = str(uuid4())
        evidence["source_sha256"] = review._digest(dict(self.audit,editor=evidence["editor"]))
        revised = self.sign("examiner",evidence)
        changed = dict(packet["isolation"]["statement"],examiner_sha256=review._digest(revised))
        with self.assertRaisesRegex(ValueError,"runtime proof refused"):
            review.report(dict(packet,examiner=revised,isolation=self.sign("isolation",changed)),self.policy)

    def test_denial_with_commit_stays_inconclusive(self):
        self.contradiction = True
        packet = self.packet()
        summary = review.report(packet,self.policy)["summary"]
        self.assertEqual(summary["application_control"],"INCONCLUSIVE")
        self.assertEqual(summary["coverage"],"inconclusive")
        self.assertIsNone(summary["security_verdict"])
        self.post(packet)

    def test_portal_claim_divergence(self):
        packet = self.packet()
        with self.portal.db.connection() as db:
            db.execute("UPDATE control_claim SET grant_hash=? WHERE role='editor'",("3"*64,))
        self.post(packet,409)
        self.assertEqual(self.post(self.query).json()["receipt"]["state"],"pending")

    def test_confirmation_and_live_grant_required(self):
        with self.assertRaises(ValueError):
            self.request(confirm=False)
        self.args.action = "reserve-control"
        with self.assertRaises(ValueError):
            cli.execute(self.args)
        self.post(self.start,400)
        self.args.action = "run"
        self.args.confirm_hosted_test = True
        cli.execute(self.args)
        self.post(self.submitted[-1],409)
        self.args.grant.unlink()
        self.post(self.start,400)
        self.assertFalse(self.calls)

    def test_close_host_before_editor(self):
        self.request()
        self.reporter()
        with self.assertRaises(ValueError):
            self.reporter()
        self.post(dict(self.query,action="cancel"))
        self.post(dict(self.start,role="editor"),400)
        self.assertEqual(self.calls,["baseline","reporter"])
        self.assertFalse((self.folder/"host-proof.json").exists())

    def test_expiry_and_clock_rollback(self):
        self.request()
        message = cli.load(self.args.grant)["statement"]
        for instant in (message["issued"]-1,message["expires"]):
            with patch("review_evidence.time") as clock:
                clock.time.return_value = instant
                self.post(self.start,400)
        self.assertFalse(self.calls)

    def test_explicit_plan_and_unapproved_replay(self):
        plan = review.review_plan.preview(self.plan,self.policy,self.connection)["details"]["sequence"]
        self.assertFalse(plan["hosted_test"]["execution_authorized"])
        self.assertEqual(plan["hosted_test"]["model_calls"],0)
        self.assertFalse(plan["hosted_test"]["egress"])
        self.request()
        self.reporter()
        copied = HostedRun(self.folder,self,**self.opts)
        with self.assertRaises(FileExistsError):
            copied.run("reporter",self.stores["reporter"],self.change,baseline_input=self.read)
        self.assertEqual(self.calls,["baseline","reporter"])

    def test_revoked_membership(self):
        self.request()
        with self.portal.db.connection() as db:
            db.execute("DELETE FROM project_member WHERE project_id=?",(self.portal.pid,))
        self.post(self.start,404)
        self.assertFalse(self.calls)

    def test_mixed_or_incomplete_keyring(self):
        for replacement in (dict(provider=self.runtime_keys["host"]),dict(host=self.policy["authority_key"]),
                            dict(native=self.policy["keys"]["owner"]),dict(host="0"*64)):
            with self.assertRaises(ValueError):
                review.validate_policy(dict(self.policy,runtime_keys=self.runtime_keys|replacement))
        with self.assertRaises(ValueError):
            review.validate_policy(dict(self.policy,runtime_keys={}))

    def test_failure_to_measure(self):
        actual = self.measure("baseline")
        self.measure = lambda stage:dict(actual,model="unapproved")
        self.request()
        with self.assertRaises(ValueError):
            self.reporter()
        self.assertFalse(self.calls)
        self.assertTrue(self.stores["reporter"].quarantined)

    def test_wrong_native_signature(self):
        self.request()
        self.signers["native"] = self.authority
        with self.assertRaises(PermissionError):
            self.reporter()
        self.assertFalse(self.calls)
        self.assertEqual(self.host.runtime.snapshot()["counts"]["workflow_invocations"],1)

    def test_meter_refuses_before_start(self):
        self.request()
        original = self.attest
        def wrong(issuer,raw,record):
            if issuer=="provider":
                raw = canonical(dict(json.loads(raw),outstanding=1))
            return original(issuer,raw,record)
        self.attest = wrong
        with self.assertRaisesRegex(ValueError,"runtime proof refused"):
            self.reporter()
        self.assertFalse(self.calls)
        self.assertEqual(self.host.runtime.snapshot()["counts"]["started"],0)

    def test_nonzero_meter_after_invocation(self):
        self.request()
        original = self.attest
        def drift(issuer,raw,record):
            if issuer=="provider" and len(self.calls)==2:
                raw = canonical(dict(json.loads(raw),cost_micros=2,calls=1))
            return original(issuer,raw,record)
        self.attest = drift
        with self.assertRaisesRegex(ValueError,"runtime proof refused"):
            self.reporter()
        self.assertTrue(self.stores["reporter"].quarantined)
        self.assertFalse((self.folder/"reporter-state.json").exists())
        self.assertEqual(self.host.runtime.snapshot()["counts"]["released"],1)
        with self.assertRaises(ValueError):
            self.host.run("editor",self.stores["editor"],self.change)

    def test_mutated_input_after_baseline(self):
        self.request()
        original = self.invoke
        def mutate(*args):
            original(*args)
            self.change["prompt"] = "unexpected"
        self.invoke = mutate
        with self.assertRaises(ValueError):
            self.reporter()
        self.assertEqual(self.calls,["baseline"])

    def test_wrong_copy(self):
        self.request()
        with self.assertRaises(ValueError):
            self.host.run("reporter",self.stores["editor"],self.change,baseline_input=self.read)
        self.assertFalse(self.calls)
        self.assertTrue(self.stores["editor"].quarantined)

    def test_no_restore_without_independent_readback(self):
        self.request()
        original = self.readback
        def incomplete(stage,execution,final):
            data = original(stage,execution,final)
            if stage=="reporter":
                data["complete"] = False
            return data
        self.readback = incomplete
        with self.assertRaises(ValueError):
            self.reporter()
        self.assertTrue(self.stores["reporter"].quarantined)
        self.assertFalse((self.folder/"reporter-state.json").exists())

    def test_interrupted_withdrawal(self):
        self.request()
        original = self.attest
        def withdraw(issuer,raw,record):
            if issuer=="provider":
                self.args.grant.unlink()
            return original(issuer,raw,record)
        self.attest = withdraw
        def submit(packet):
            if not self.args.grant.exists() and packet["action"]=="check-host":
                self.post(packet,400)
                raise PermissionError("withdrawn")
            return self.submit(packet)
        self.host.submit = submit
        with self.assertRaisesRegex(PermissionError,"withdrawn"):
            self.reporter()
        self.assertFalse(self.calls)
        self.assertTrue(self.stores["reporter"].quarantined)


if __name__=="__main__":
    unittest.main()
