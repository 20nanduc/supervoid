import copy
import unittest
from supervoid_engine_ske import ValidationError, decode, canonical, resolve, digest
from supervoid_engine_ske.catalogue import KNOWLEDGE_KINDS
from supervoid_engine_ske.schema import record_pin
from fixtures import Fixture, get, ref, pack, sha

class Hardening(unittest.TestCase):
    def run_fixture(self,f):
        e,p=resolve(**f.inputs())
        self.assertFalse(e["execution_authorized"]); self.assertFalse(e["official_support"])
        return e["objectives"][0],p

    def test_revoked_fact_and_future_observation(self):
        for change in ("revoked","future"):
            f=Fixture()
            if change=="revoked": f.facts[0]["state"]="revoked"
            else: f.facts[0]["data"]["observed_at"]="2026-12-12T00:00:00Z"
            self.assertEqual(self.run_fixture(f)[0]["applicability"],"undetermined")

    def test_excluded_scope_is_not_pass(self):
        f=Fixture(1); f.bindings[0]["data"]["disposition"]="excluded"
        i,p=self.run_fixture(f)
        self.assertEqual(i["applicability"],"not_applicable"); self.assertEqual(i["candidate_status"],"BLOCKED"); self.assertIsNone(p)

    def test_independent_failure_overrides_pass(self):
        f=Fixture(1); q=copy.deepcopy(f.qs[0]); q["id"]="QUAL-FAIL"; q["data"]["outcome"]="fail"; f.qs.append(q)
        i,_=self.run_fixture(f); self.assertEqual(i["candidate_status"],"BLOCKED")

    def test_duplicate_inventory_alias(self):
        f=Fixture(1); entry=copy.deepcopy(f.entries[0]); entry["distribution_name"]="FIXTURE_UNIT_1"; entry["entry_name"]="another"; f.entries.append(entry)
        with self.assertRaises(ValidationError): f.inputs()

    def test_untrusted_release_digest(self):
        a=Fixture().inputs(); a["request"]["knowledge_digest"]=a["trust_context"]["knowledge_digest"]=sha("0")
        with self.assertRaises(ValidationError): resolve(**a)

    def test_unapproved_explicit_unit_never_fallback(self):
        f=Fixture(2); f.requested=ref("sau","SAU-1"); f.denied=[ref("sau","SAU-1")]
        i,_=self.run_fixture(f); self.assertEqual(i["candidate_status"],"BLOCKED"); self.assertNotIn("selected_sau",i)
