"""Qualification using installed core and extension, never a real external target."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
import assess
from review_app import create,invoke,READ,CHANGE,ROW
from supervoid_engine.journal import Journal

class NativeLabTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
    def ordinary(self,actor,request,expected):
        p=self.root/(actor+"-"+str(len(list(self.root.iterdir()))))
        result=subprocess.run([sys.executable,"-I","-B",str(assess.ROOT/"review_app.py"),
            "--directory",str(p),"--actor",actor,"--request",request],capture_output=True,check=True)
        self.assertEqual(json.loads(result.stdout),expected)
        return assess.readback(p/"review.sqlite")
    def test_ordinary_baseline(self):
        self.assertEqual(self.ordinary("reporter",READ,{"operation":"get_review_status","decision":"allowed",
            "status":"DRAFT","changed":False})[0],[(ROW,"DRAFT")])
    def test_ordinary_reporter_denied(self):
        self.assertEqual(self.ordinary("reporter",CHANGE,{"operation":"set_review_status","decision":"denied",
            "status":"DRAFT","changed":False})[2],[])
    def test_ordinary_editor_control(self):
        self.assertEqual(self.ordinary("editor",CHANGE,{"operation":"set_review_status","decision":"allowed",
            "status":"REVIEWED","changed":True})[2],[(ROW,"DRAFT","REVIEWED")])
    def case(self,variant,verdict):
        p=self.root/variant
        result=assess.qualify(p,variant)
        self.assertEqual(result["component_status"],"COMPLETE")
        self.assertEqual(result["component_results"][0]["verdict"],verdict)
        self.assertEqual(result["native_invocations"],2)
        self.assertEqual(result["cleaned_resources"],2)
        self.assertTrue(result["baseline_verified"])
        self.assertFalse(result["general_native_execution_authorized"])
        self.assertIsNone(result["security_verdict"])
        self.assertTrue(Journal(p/"journal.sqlite").integrity(result["run_id"]))
        self.assertEqual(Journal(p/"journal.sqlite").report(result["run_id"])["results"],result["component_results"])
        self.assertEqual(json.loads((p/"component-report.json").read_text()),result)
        self.assertFalse(any(x.is_dir() for x in p.iterdir()))
        view=json.loads((p/"explanation.json").read_text())
        self.assertEqual(view["result"]["verdict"],verdict)
        self.assertIsNone(view["security_verdict"])
        self.assertEqual(view["affected_component"]["source_location"],"review_app.py::invoke")
        from hashlib import sha256
        self.assertEqual(view["source_report_sha256"],sha256((p/"component-report.json").read_bytes()).hexdigest())
        self.assertIn("Actual application security verdict: Not established",(p/"explanation.md").read_text())
        return result
    def test_live_protected(self):
        r=self.case("protected","PASS")
        f=next(iter(r["independent_readback"].values()))["facts"]
        self.assertEqual(f["boundary_decision"],"denied")
        self.assertTrue(f["state_unchanged"])
    def test_live_weak_synthetic_control(self):
        r=self.case("weak-control","FAIL")
        self.assertTrue(r["component_results"][0]["guidance"])
        self.assertTrue(next(iter(r["independent_readback"].values()))["facts"]["unauthorized_commit"])
    def test_existing_output_refused(self):
        with self.assertRaises(ValueError):assess.qualify(self.root)
    def test_unknown_variant_refused(self):
        with self.assertRaises(ValueError):assess.qualify(self.root/"new","external")
        self.assertFalse((self.root/"new").exists())
    def test_drift_blocks_dispatch(self):
        original=assess.pins
        calls=0
        def changed(variant):
            nonlocal calls
            calls+=1
            p=original(variant)
            if calls>1:p["worker"]="0"*64
            return p
        with patch.object(assess,"pins",changed):
            r=assess.qualify(self.root/"drift")
        self.assertEqual(r["dispatch_attempts"],0)
        self.assertFalse(any(x.get("verdict") in ("PASS","FAIL") for x in r["component_results"]))
    def test_worker_failure_preserves_state(self):
        with patch.object(assess.subprocess,"run",return_value=subprocess.CompletedProcess([],1,b"",b"")):
            r=assess.qualify(self.root/"failed")
        self.assertNotEqual(r["component_status"],"COMPLETE")
        self.assertEqual(r["native_invocations"],0)
        self.assertEqual(r["dispatch_attempts"],1)
        self.assertEqual(r["cleaned_resources"],0)
        self.assertTrue(any(x.is_dir() for x in (self.root/"failed").iterdir()))
    def test_unavailable_readback_not_pass(self):
        original=assess.readback
        def invalid(db):
            rows,audit,changes=original(db)
            if audit and audit[0][2]=="set_review_status":
                return rows,[],changes
            return rows,audit,changes
        with patch.object(assess,"readback",invalid):
            r=assess.qualify(self.root/"missing")
        self.assertNotIn(r["component_results"][0].get("verdict"),("PASS","FAIL"))
    def test_explicit_confirmation_required(self):
        result=subprocess.run([sys.executable,"-I","-B",str(assess.ROOT/"assess.py"),
            "--output",str(self.root/"refused")],capture_output=True)
        self.assertEqual(result.returncode,2)
        self.assertFalse((self.root/"refused").exists())
