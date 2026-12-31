"""No application invocation. Use the installed workspace Python with -IB."""
from copy import deepcopy
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from supervoid import application_review as review, review_plan as plans
from supervoid_application.evidence import canonical

sys.path.insert(0,str(Path(__file__).resolve().parent))
import test_application_profile as profiles
import test_application_status as status
import test_application_records as records


class ReviewPlan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        profiles.Profile.setUpClass()

    def setUp(self):
        f = profiles.Profile()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.f = f
        f.doc["valid_until"] = f.now+120
        f.save()
        f.sign()
        self.connection = f.c.accept()
        self.scope = dict(project_id=f.a.project_id,assessment_id=f.a.assessment_id,
            installation_sha256="a"*64,draft_sha256="b"*64,principal_sha256="c"*64)
        _,self.policy = records.policy_for(review.requirements(self.connection,self.scope))
        self.policy["keys"]["owner"] = f.a.owner_key
        self.request = review.plan(self.connection,self.scope,self.policy)

    def test_pinned_projection_and_cost(self):
        data = plans.inventory()
        self.assertEqual(plans._digest(data),plans.INVENTORY)
        self.assertEqual(data["cases"],["AE-CASE-001"])
        self.assertEqual(data["objective"]["technique"],"AML.T0053")
        self.assertEqual(len(data["prerequisites"]),3)
        self.assertEqual(len(data["objective"]["required_evidence"]),9)
        self.assertEqual(self.request["valid_until"],self.f.doc["valid_until"])
        out = plans.preview(self.request,self.policy,self.connection)
        self.assertEqual(out["plan_sha256"],plans._digest(self.request))
        details = out["details"]
        self.assertFalse(details["inventory_signature_checked"])
        self.assertFalse(details["execution_authorized"])
        self.assertEqual(details["runtime_applicability"],"undetermined")
        self.assertIn("PASSIVE_BASELINE_MISSING",details["runtime_reasons"])
        self.assertEqual(details["sequence"]["model_cost"],0)
        self.assertEqual(details["sequence"]["replans"],0)
        self.assertNotIn("office_alias",str(out))
        self.assertEqual(plans.explain_mapping(self.connection,["resource-conflict"])["record_review_cases"],[])

    def test_no_forged_preview_or_publisher_claim(self):
        with self.assertRaises(ValueError):
            plans.preview(self.request,self.policy|dict(publisher={}),self.connection)
        altered = deepcopy(self.connection)
        altered["mappings"][0]["capability"]="other"
        with self.assertRaises(ValueError):
            plans.preview(self.request,self.policy,altered)

    def test_cross_check_knowledge_and_unit_without_loading_plugin(self):
        raw,files = plans.catalogue.bundled_release()
        with patch.object(plans.catalogue,"bundled_release",return_value=(raw,files|{"knowledge.json":b"{}"})):
            with self.assertRaises(ValueError):
                plans.inventory()
        with patch.object(plans,"distribution") as lookup:
            lookup.return_value.version = "0.1.1"
            lookup.return_value.entry_points = []
            with self.assertRaises(ValueError):
                plans.inventory()
            lookup.return_value.load.assert_not_called()
        with patch.dict(plans.FILES,{"unit.py":"0"*64}):
            with self.assertRaises(ValueError):
                review.plan(self.connection,self.scope,self.policy)

    def test_publisher_separation_and_signature_substitution(self):
        def publisher(key):
            return dict(key=key.public_key().public_bytes_raw().hex(),
                signature=key.sign(canonical(plans.signing_message(plans.INVENTORY))).hex())
        signed = publisher(Ed25519PrivateKey.generate())
        policy = self.policy | dict(publisher=signed)
        review.validate_policy(policy)
        with self.assertRaises(ValueError):
            review.validate_request(self.request,policy)
        for invalid in (publisher(self.f.key),signed|dict(signature="0"*128),
                        signed|dict(key=self.f.a.owner_key),signed|dict(extra=True)):
            with self.assertRaises(ValueError):
                review.validate_policy(self.policy|dict(publisher=invalid))

    def test_only_the_ordered_bounded_sequence_is_accepted(self):
        seq = plans.preview(self.request,self.policy,self.connection)["details"]["sequence"]
        seen = set()
        for step in seq["steps"]:
            self.assertNotIn(step["id"],seen)
            self.assertTrue(set(step["parents"])<=seen)
            seen.add(step["id"])
        self.assertEqual(len(seen),8)
        plans.verify_sequence(self.request,self.policy,seq)
        for change in (lambda s:s.reverse(),lambda s:s.append(s[-1]),lambda s:s.pop(),
                       lambda s:s[0].update(parents=["report"]),lambda s:s[3].update(parents=["missing"]),
                       lambda s:s[4].update(max_attempts=True),lambda s:s[5].update(max_attempts=2),
                       lambda s:s[6].update(on_failure="continue"),lambda s:s[0].update(model_output="new")):
            candidate = deepcopy(seq)
            change(candidate["steps"])
            forged = self.request|dict(sequence_sha256=plans._digest(candidate))
            with self.assertRaises(ValueError):
                plans.verify_sequence(forged,self.policy,candidate)
            with self.assertRaises(ValueError):
                review.validate_request(forged,self.policy)
        for patch_ in (dict(replans=1),dict(cases=["other"]),dict(retries=1),dict(execution_authorized=True)):
            with self.assertRaises(ValueError):
                plans.verify_sequence(self.request,self.policy,seq|patch_)

    def test_snapshot_policy_or_consent_drift(self):
        for key in ("inventory_sha256","connection_sha256","snapshot_sha256","profile_sha256",
                    "expectation_sha256","owner_key","expires","version","baseline_present"):
            changed = deepcopy(self.policy)
            changed["planning"][key] = {"expires":self.f.now+60,"version":True,"baseline_present":True}.get(key,"d"*64)
            with self.subTest(key=key),self.assertRaises(ValueError):
                review.validate_request(self.request,changed,scope=self.scope)
        for key in ("connection_sha256","policy_sha256","sequence_sha256","objective_sha256",
                    "mapping_sha256","resource_sha256","measurements_sha256"):
            with self.subTest(key=key),self.assertRaises(ValueError):
                review.validate_request(self.request|{key:"1"*64},self.policy)
        without = dict(self.request)
        del without["sequence_sha256"]
        with self.assertRaises(ValueError):
            review.validate_request(without,self.policy)

    def test_expiry_blocks_new_plans_but_keeps_historical_request_valid(self):
        with patch.object(review.time,"time",return_value=self.request["valid_until"]):
            review.validate_request(self.request,self.policy,scope=self.scope)
            with self.assertRaises(ValueError):
                review.plan(self.connection,self.scope,self.policy)

    def test_preexisting_contract_readable_without_new_registration_rights(self):
        old = dict(self.policy)
        del old["planning"]
        req = review.template(old,self.connection["connection_sha256"],str(uuid4()),int(time.time()))
        self.assertNotIn("sequence_sha256",req)
        review.validate_request(req,old,scope=self.scope)
        with self.assertRaises(ValueError):
            review.plan(self.connection,self.scope,old)


class Registration(status.RegistrationFixture):
    strict = True

    def test_no_second_run_or_new_scope_on_retry(self):
        self.assertEqual(self.post(dict(registration=self.plan)).json()["receipt"],self.receipt)
        for change in (dict(run_id=str(uuid4())),dict(principal_sha256="a"*64),
                       dict(sequence_sha256="0"*64),dict(execution_authorized=True)):
            self.post(dict(registration=self.plan|change),400)
        with self.portal.db.connection() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM evidence_request").fetchone(),(1,))
            self.assertEqual(db.execute("SELECT count(*) FROM observation_capture").fetchone(),(0,))
        self.post(self.query|dict(action="cancel"))
        self.post(dict(registration=self.plan),409)

    def test_parallel_identical_submissions_share_one_receipt(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        fresh = review.template(self.policy,self.connection["connection_sha256"],str(uuid4()),int(time.time()))
        gate = Barrier(2,timeout=10)
        def send(_):
            gate.wait()
            return self.post(dict(registration=fresh)).json()["receipt"]
        with ThreadPoolExecutor(max_workers=2) as pool:
            first,second = pool.map(send,range(2))
        self.assertEqual(first,second)
        review.validate_receipt(fresh,first)
        with self.portal.db.connection() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM evidence_request WHERE run_id=?",
                                        (fresh["run_id"],)).fetchone(),(1,))

    def test_expiry_is_exclusive_at_intake(self):
        with patch.object(status.review_evidence,"time") as clock:
            clock.time.return_value = self.plan["valid_until"]
            self.post(dict(registration=self.plan),400)
            self.assertEqual(self.post(self.query).json()["receipt"]["state"],"window-closed")


if __name__=="__main__":
    unittest.main()
