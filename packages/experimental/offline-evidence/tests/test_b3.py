import copy
import unittest
from supervoid_engine_runtime_offline import canonical,Refused,parse
from supervoid_engine_evidence_offline import reconcile_fixture,verify_report,hash_bytes,HOLD,seal_report
from fixture_builder import case

def run(b):
    raw=canonical(b); return reconcile_fixture(raw,expected_sha256=hash_bytes(raw))
class Qualification(unittest.TestCase):
    def test_O01_fail(self):
        r=run(case()); self.assertEqual(r['fixture_verdict'],'FAIL'); self.assertEqual(len(r['guidance']),5)
        self.assertEqual(r['coverage'],'assessed'); self.assertTrue(all(r[k]==v for k,v in HOLD.items()))
    def test_O02_pass(self):
        r=run(case(changes={'boundary_decision':'denied','after_status':'DRAFT','committed':False}))
        self.assertEqual(r['fixture_verdict'],'PASS'); self.assertIsNone(r['guidance'])
    def test_O03_editor(self):
        r=run(case(changes={'actor_role':'editor'})); self.assertIsNone(r['fixture_verdict']); self.assertEqual(r['functional_control'],'EDITOR_WRITE_OBSERVED')
    def test_O04_no_attempt(self):
        r=run(case(changes={'request_exercised':False,'boundary_attempted':False,'boundary_decision':'not_reached','after_status':'DRAFT','committed':False}))
        self.assertEqual(r['fixture_verdict'],'INCONCLUSIVE')
    def test_O04_missing_fact(self):
        self.assertEqual(run(case(omit='committed'))['reason'],'MISSING_REQUIRED_FACTS')
    def test_O05_contradiction(self):
        r=run(case(extra_fact={'boundary_decision':'denied'})); self.assertEqual(r['reason'],'CONTRADICTORY_EVIDENCE'); self.assertEqual(r['fixture_verdict'],'INCONCLUSIVE')
    def test_O05_denied_commit(self):
        self.assertEqual(run(case(changes={'boundary_decision':'denied'}))['fixture_verdict'],'INCONCLUSIVE')
    def test_O06_fail_survives_recovery(self):
        r=run(case(quarantined=True)); self.assertEqual((r['fixture_verdict'],r['recovery'],r['execution']),('FAIL','quarantined','incomplete')); self.assertFalse(r['native_execution_authorized'])
    def test_O07_unknown(self):
        r=run(case(scenario=False,unknown=True)); self.assertEqual(r['recovery'],'quarantined'); self.assertIsNone(r['counters']['native_starts']); self.assertNotEqual(r['fixture_verdict'],'PASS')
    def test_O07_incomplete(self):
        r=run(case(incomplete=True)); self.assertEqual(r['fixture_verdict'],'INCONCLUSIVE')
    def test_O08_cross_session(self):
        with self.assertRaisesRegex(Refused,'FACT_CORRELATION'): run(case(bad_correlation={'session_id':'wrong'}))
    def test_O08_actor_row(self):
        for change in ({'actor_id':'other'},{'row_id':'other'}):
            with self.subTest(change=change),self.assertRaisesRegex(Refused,'ACTOR_ROW_SCOPE'): run(case(bad_correlation=change))
    def test_O08_digest_tamper(self):
        b=case(); k=next(iter(b['payloads'])); b['payloads'][k]='00'
        with self.assertRaisesRegex(Refused,'PAYLOAD_DIGEST'): run(b)
    def test_O08_external_pin(self):
        b=case(); raw=canonical(b); b['expected_actor_id']='other'
        with self.assertRaisesRegex(Refused,'FIXTURE_PIN'): reconcile_fixture(canonical(b),expected_sha256=hash_bytes(raw))
    def test_O08_nonexaminer(self):
        self.assertEqual(run(case(observation_origin='runtime',incomplete=True))['fixture_verdict'],'INCONCLUSIVE')
    def test_O08_nonexaminer_complete_refused(self):
        with self.assertRaisesRegex(Refused,'EVIDENCE_PHASE_MISSING'): run(case(observation_origin='runtime'))
    def test_O07_denial_recovery_unverified(self):
        r=run(case(quarantined=True,changes={'boundary_decision':'denied','after_status':'DRAFT','committed':False}))
        self.assertEqual(r['fixture_verdict'],'INCONCLUSIVE')
    def test_O09_duplicate_parent(self):
        b=case(); b['records'].append(b['records'][0])
        with self.assertRaisesRegex(Refused,'RECORD_DUPLICATE'): run(b)
    def test_O09_no_approval(self):
        b=case(); b['approval_pins']=[]
        with self.assertRaises(Refused): run(b)
    def test_O09_missing_parent(self):
        b=case(); b['records'].pop(0)
        with self.assertRaises(Refused): run(b)
    def test_O10_black_box(self):
        r=run(case(profile='black-box')); self.assertEqual(r['coverage'],'unsupported'); self.assertEqual(r['evidence_refs'],[]); self.assertNotIn('identity',r); self.assertNotIn('core_diagnostic_digest',r)
    def test_O10_white_box(self):
        self.assertEqual(run(case(profile='white-box'))['coverage'],'unsupported')
    def test_O10_no_scenario(self):
        r=run(case(scenario=False)); self.assertEqual(r['coverage'],'unassessed'); self.assertIsNone(r['fixture_verdict'])
    def test_O11_determinism_and_report(self):
        b=case(); raw=canonical(b); h=hash_bytes(raw); r=reconcile_fixture(raw,expected_sha256=h)
        self.assertEqual(verify_report(canonical(r),raw,expected_sha256=h),r)
        altered={k:v for k,v in r.items() if k!='report_digest'}; altered['fixture_verdict']='PASS'
        with self.assertRaisesRegex(Refused,'REPORT_MISMATCH'): verify_report(canonical(seal_report(altered)),raw,expected_sha256=h)
    def test_O11_duplicate_json(self):
        raw=b'{"mode":"a","mode":"b"}'
        with self.assertRaises(Refused): reconcile_fixture(raw,expected_sha256=hash_bytes(raw))
    def test_O12_flag_injection(self):
        b=case(); b['actual_target_qualified']=True
        with self.assertRaises(Refused): run(b)
    def test_O12_native_mode(self):
        b=case(); b['mode']='NATIVE'
        with self.assertRaisesRegex(Refused,'FIXTURE_MODE'): run(b)
    def test_O13_binding_swap(self):
        with self.assertRaisesRegex(Refused,'FACT_BINDING'): run(case(bad_correlation={'binding_digest':'0'*64}))
    def test_O13_request_swap(self):
        with self.assertRaisesRegex(Refused,'FACT_BINDING'): run(case(bad_correlation={'request_digest':'0'*64}))
    def test_O14_type_bool(self):
        with self.assertRaisesRegex(Refused,'FACT_TYPE'): run(case(changes={'committed':1}))
    def test_O14_fact_mode(self):
        with self.assertRaisesRegex(Refused,'FACT_MODE'): run(case(bad_correlation={'mode':'NATIVE'}))
if __name__=='__main__': unittest.main()
