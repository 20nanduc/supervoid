import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch
from supervoid_engine_admission import admission as a

WHEELS={n:os.environ[k] for n,k in [("supervoid-engine","ATLAS_CORE_WHEEL"),("supervoid-engine-ske","ATLAS_SKE_WHEEL"),("supervoid-engine-adv-001","ATLAS_ADV_WHEEL")]}
class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.base=Path(cls.tmp.name)
        subprocess.run([sys.executable,"-I","-B",str(Path(__file__).with_name("make_fixture.py")),str(cls.base)],check=True,timeout=120)
        cls.inputs=json.loads((cls.base/"inputs.json").read_text(encoding="utf-8"))
    def setUp(self):
        self.tmp2=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp2.cleanup)
        ledger=Path(self.tmp2.name)/"ledger"
        info=a.initialize_ledger(ledger)
        t=a.now()
        authority=dict(schema=1,record_type="P05B1_LOCAL_AUTHORITY",owner_id="test-owner",ledger_id=info["ledger_id"],
                       path_digest=info["path_digest"],valid_from=a.stamp(t-timedelta(seconds=10)),valid_to=a.stamp(t+timedelta(minutes=4)),
                       revoked_request_ids=[],revoked_approval_ids=[])
        self.kw=dict(root=self.base/"stage",ledger_root=ledger,wheels=WHEELS,integration_wheel=os.environ["ATLAS_INTEGRATION_WHEEL"],
                     **copy.deepcopy(self.inputs),authority=authority)
        p=self.kw["plan"]
        self.kw["request"]=dict(schema=1,record_type="P05B1_EXECUTION_REQUEST",request_id=str(uuid.uuid4()),plan_digest=p["plan_digest"],
            manifest_digest=p["manifest_digest"],binding_digest=p["projection"]["binding_pin"]["digest"],environment_digest=p["environment_digest"],
            planning_approval_digest=p["approval_digest"],mode="SYNTHETIC_ADMISSION_ONLY",resource_id="synthetic-admission-fixture",limits=dict(a.LIMITS))
        self.kw["approval"]=dict(schema=1,record_type="P05B1_EXECUTION_APPROVAL",approval_id="B1-"+str(uuid.uuid4()),approver_id="test-owner",
            request_digest="",authority_digest="",valid_from=a.stamp(t-timedelta(seconds=5)),valid_to=a.stamp(t+timedelta(minutes=2)))
        self.sign()
    def sign(self):
        k=self.kw; k["authority_digest"]=a.digest(k["authority"])
        k["approval"]["authority_digest"]=k["authority_digest"]; k["approval"]["request_digest"]=a.digest(k["request"])
        k["approved_digest"]=a.digest(k["approval"])
    def reject(self,code):
        with self.assertRaisesRegex(a.AdmissionError,"^"+code+"$"):
            a.admit(**self.kw)
        self.assertEqual({x.name for x in self.kw["ledger_root"].iterdir()},{"ledger.json"})
    def test_positive_and_replay(self):
        out=a.admit(**self.kw)
        self.assertEqual(out["status"],"SYNTHETIC_ADMISSION_ELIGIBLE")
        for key in ("execution_authorized","actual_target_execution_authorized","actual_target_qualified","official_support"):
            self.assertIs(out[key],False)
        self.assertEqual(out["native_calls"],0); self.assertNotIn("verdict",out)
        self.assertEqual(a.digest({k:v for k,v in out.items() if k!="record_digest"}),out["record_digest"])
        self.assertEqual(json.loads((self.kw["ledger_root"]/(out["request_id"]+".json")).read_text()),out)
        with self.assertRaisesRegex(a.AdmissionError,"REQUEST_REPLAY"): a.admit(**self.kw)
        print("SYNTHETIC ADMISSION ELIGIBLE; TARGET NATIVE CALLS: 0; EXECUTION AUTHORIZED: FALSE",flush=True)
    def test_concurrent_replay(self):
        def call():
            try: return a.admit(**self.kw)["status"]
            except a.AdmissionError as e: return str(e)
        with ThreadPoolExecutor(2) as ex: results=list(ex.map(lambda _:call(),range(2)))
        self.assertCountEqual(results,["SYNTHETIC_ADMISSION_ELIGIBLE","REQUEST_REPLAY"])
    def test_untrusted_execution_pin(self):
        self.kw["approved_digest"]="0"*64; self.reject("EXECUTION_APPROVAL_PIN")
    def test_untrusted_authority_pin(self):
        self.kw["authority_digest"]="0"*64; self.reject("UNTRUSTED_AUTHORITY")
    def test_planning_approval_cannot_substitute(self):
        self.kw["approval"]=self.kw["context"]["approval"]; self.reject("SCHEMA")
    def test_wrong_owner(self):
        self.kw["approval"]["approver_id"]="other"; self.sign(); self.reject("APPROVAL_AUTHORITY")
    def test_approval_reuse_identity(self):
        self.kw["approval"]["approval_id"]=self.kw["context"]["approval"]["approval_id"]; self.sign(); self.reject("APPROVAL_AUTHORITY")
    def test_request_revoked(self):
        self.kw["authority"]["revoked_request_ids"]=[self.kw["request"]["request_id"]]; self.sign(); self.reject("REVOKED")
    def test_approval_revoked(self):
        self.kw["authority"]["revoked_approval_ids"]=[self.kw["approval"]["approval_id"]]; self.sign(); self.reject("REVOKED")
    def test_plan_approval_revoked(self):
        self.kw["authority"]["revoked_approval_ids"]=[self.kw["context"]["approval"]["approval_id"]]; self.sign(); self.reject("REVOKED")
    def test_expired_authority(self):
        self.kw["authority"]["valid_to"]=a.stamp(a.now()-timedelta(seconds=1)); self.sign(); self.reject("AUTHORITY_EXPIRED_OR_WINDOW")
    def test_expired_approval(self):
        self.kw["approval"]["valid_to"]=a.stamp(a.now()-timedelta(seconds=1)); self.sign(); self.reject("AUTHORITY_EXPIRED_OR_WINDOW")
    def test_broad_approval(self):
        self.kw["authority"]["valid_to"]=a.stamp(a.now()+timedelta(hours=1)); self.sign(); self.reject("AUTHORITY_EXPIRED_OR_WINDOW")
    def test_actual_target_mode(self):
        self.kw["request"]["mode"]="ACTUAL_TARGET"; self.sign(); self.reject("REQUEST_SCOPE_OR_LIMITS")
    def test_network(self):
        self.kw["request"]["limits"]["network_allowed"]=True; self.sign(); self.reject("REQUEST_SCOPE_OR_LIMITS")
    def test_budget_bool(self):
        self.kw["request"]["limits"]["baseline_invocations"]=True; self.sign(); self.reject("REQUEST_SCOPE_OR_LIMITS")
    def test_excess_budget(self):
        self.kw["request"]["limits"]["max_invocations"]=3; self.sign(); self.reject("REQUEST_SCOPE_OR_LIMITS")
    def test_binding_swap(self):
        self.kw["request"]["binding_digest"]="0"*64; self.sign(); self.reject("REQUEST_PIN_MISMATCH")
    def test_plan_tamper(self):
        self.kw["plan"]["execution_authorized"]=True; self.reject("PLAN_DIGEST")
    def repin_plan(self):
        p=self.kw["plan"]; p["plan_digest"]=a.digest({k:v for k,v in p.items() if k!="plan_digest"}); self.kw["request"]["plan_digest"]=p["plan_digest"]; self.sign()
    def test_self_resealed_plan(self):
        self.kw["plan"]["scope"]["actor_role"]="other"; self.repin_plan(); self.reject("PLAN_CONTEXT_CHANGED")
    def test_stale_plan(self):
        self.kw["plan"]["as_of"]=a.stamp(a.now()-timedelta(hours=1)); self.repin_plan(); self.reject("PLAN_STALE_OR_FUTURE")
    def test_future_plan(self):
        self.kw["plan"]["as_of"]=a.stamp(a.now()+timedelta(hours=1)); self.repin_plan(); self.reject("PLAN_STALE_OR_FUTURE")
    def test_plan_claims_execution(self):
        self.kw["plan"]["execution_authorized"]=True; self.repin_plan(); self.reject("PLAN_NOT_CANDIDATE")
    def test_actual_application(self):
        self.kw["context"]["manifest"]["application_id"]="actual-app"; self.reject("FIXTURE_SCOPE")
    def test_wrong_file(self):
        with tempfile.TemporaryDirectory() as td:
            r=Path(td)
            for n,b in a.FIXTURE.items(): (r/n).write_bytes(b)
            (r/"agent.py").write_bytes(b"print('not the fixture')\n")
            self.kw["root"]=r; self.reject("FIXTURE_BYTES")
    def test_wrong_ledger(self):
        self.kw["authority"]["ledger_id"]=str(uuid.uuid4()); self.sign(); self.reject("LEDGER_PIN")
    def test_wrong_integration_wheel(self):
        file=Path(self.tmp2.name)/"fake.whl"; file.write_bytes(b"bad")
        self.kw["integration_wheel"]=file; self.reject("INTEGRATION_WHEEL")
    def test_current_context_drift(self):
        self.kw["context"]["facts"]["records"].pop(); self.reject("REPLAN_REFUSED")
    def test_failed_record_write(self):
        with patch.object(a,"put",side_effect=OSError),patch.object(a,"replan",return_value=self.kw["plan"]):
            self.reject("ADMISSION_REFUSED")
    def test_request_unknown_field(self):
        self.kw["request"]["command"]="run"; self.sign(); self.reject("SCHEMA")
    def test_uuid_path(self):
        self.kw["request"]["request_id"]="../escape"; self.sign(); self.reject("REQUEST_SCOPE_OR_LIMITS")
    def test_ledger_existing_refused(self):
        with self.assertRaises(FileExistsError): a.initialize_ledger(self.kw["ledger_root"])
    def test_duplicate_json_key(self):
        with self.assertRaisesRegex(a.AdmissionError,"DUPLICATE_KEY"): a.parse(b'{"schema":1,"schema":1}')
    def test_native_fresh_files(self):
        with tempfile.TemporaryDirectory() as td:
            for i in range(60):
                p=Path(td)/f"file-{i}.json"; b=f'{{"fixture":{i}}}'.encode()
                p.write_bytes(b); self.assertEqual(a.read(p),b)
        print("ADMISSION NATIVE FRESH FILES: 60/60",os.name,flush=True)
    def test_partial_record_burns_request(self):
        def partial(p,data):
            with p.open("xb") as f: f.write(b"{")
            raise OSError("simulated failed write")
        with patch.object(a,"put",side_effect=partial),patch.object(a,"replan",return_value=self.kw["plan"]):
            with self.assertRaisesRegex(a.AdmissionError,"ADMISSION_REFUSED"): a.admit(**self.kw)
        with self.assertRaisesRegex(a.AdmissionError,"REQUEST_REPLAY"): a.admit(**self.kw)
    def test_preimport_refused(self):
        with patch.dict(sys.modules,{"supervoid_engine_integration":object()}):
            self.reject("PREIMPORT_REQUIRED")
    def test_ledger_schema_bool(self):
        p=self.kw["ledger_root"]/"ledger.json"
        d=json.loads(p.read_text()); d["schema"]=True; p.write_bytes(a.canon(d))
        self.reject("LEDGER_PIN")
    def test_no_target_entry_api(self):
        import supervoid_engine_admission as module
        for name in ("execute","dispatch","run","load_target"):
            self.assertFalse(hasattr(module,name))
    def test_replan_timeout(self):
        with patch.object(a.subprocess,"run",side_effect=subprocess.TimeoutExpired("fixture",90)):
            self.reject("ADMISSION_REFUSED")

    # HF01: actual planner + exclusive persistence; only the parent clock is controlled.
    # The mocked clock does not change the host clock, staged source or child interpreter.
    def _final_clock_case(self, initial_age, advance, expected_error=None, *, expiry=False, single_sample=False):
        t=a.now().replace(microsecond=0)
        p=self.kw["plan"]
        p["as_of"]=a.stamp(t-timedelta(seconds=initial_age))
        self.repin_plan()
        final=a.utc(self.kw["approval"]["valid_to"]) if expiry else t+timedelta(seconds=advance)
        original_put=a.put
        persisted=False
        final_reads=0
        def clock():
            nonlocal final_reads
            if not persisted: return t
            final_reads+=1
            # A second post-write read is distinguishable; all final guards must
            # share the first sampled instant, not ask for a new clock value.
            if single_sample and final_reads>1: return t+timedelta(hours=1)
            return final
        def write_then_advance(path,data):
            nonlocal persisted
            original_put(path,data)
            if data.get("record_type")=="P05B1_ADMISSION_RECORD":
                persisted=True
        with patch.object(a,"now",side_effect=clock),patch.object(a,"put",side_effect=write_then_advance):
            if expected_error:
                with self.assertRaisesRegex(a.AdmissionError,"^"+expected_error+"$"):
                    a.admit(**self.kw)
            else:
                out=a.admit(**self.kw)
        self.assertTrue(persisted)
        self.assertEqual(final_reads,1,"Final temporal validation must use one instant")
        path=self.kw["ledger_root"]/(self.kw["request"]["request_id"]+".json")
        stored=json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(stored["status"],"SYNTHETIC_ADMISSION_ELIGIBLE")
        self.assertEqual(a.digest({k:v for k,v in stored.items() if k!="record_digest"}),stored["record_digest"])
        for key in ("execution_authorized","actual_target_execution_authorized","actual_target_qualified","official_support"):
            self.assertIs(stored[key],False)
        self.assertEqual(stored["native_calls"],0)
        self.assertNotIn("verdict",stored)
        if not expected_error: self.assertEqual(out,stored)
        # Revisit the original valid instant: the consumed ID must still be refused.
        with patch.object(a,"now",return_value=t):
            with self.assertRaisesRegex(a.AdmissionError,"^REQUEST_REPLAY$"):
                a.admit(**self.kw)

    def test_hf01_plan_expiry_during_record_write(self):
        self._final_clock_case(899,2,"PLAN_STALE_OR_FUTURE")

    def test_hf01_plan_exact_max_age_after_write(self):
        self._final_clock_case(899,1)

    def test_hf01_plan_future_after_clock_regression(self):
        self._final_clock_case(1,-2,"PLAN_STALE_OR_FUTURE")

    def test_hf01_approval_expiry_during_record_write(self):
        self._final_clock_case(1,0,"AUTHORITY_EXPIRED_OR_WINDOW",expiry=True)

    def test_hf01_final_checks_use_single_clock_observation(self):
        self._final_clock_case(1,1,single_sample=True)
