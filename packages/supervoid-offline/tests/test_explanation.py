"""Installed-package evidence projection tests; never trusts a detached claimed verdict."""
from pathlib import Path
import json
import tempfile
import unittest
from supervoid_engine_local import Workspace
import supervoid_engine_local
from supervoid_engine_local.demo import load_demo
from supervoid_engine_local.explanation import fixture_explanation,render_markdown
from supervoid_engine_runtime_offline import canonical

EXAMPLES=Path(supervoid_engine_local.__file__).with_name("examples")
class ExplanationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)/"workspace"
        self.demo=load_demo(self.root,EXAMPLES)
        self.w=Workspace(self.root)
        self.pid=self.demo["project_id"]
        self.views=[self.w.explain(self.pid,x["run_id"]) for x in self.demo["runs"]]
    def get(self,verdict,recovery="verified"):
        return next(x for x in self.views if x["result"]["verdict"]==verdict and x["result"]["recovery"]==recovery)
    def test_expected_protected(self):
        v=self.get("PASS")
        facts={o["field"]:o for o in v["observations"]}
        self.assertEqual(facts["before_status"]["values"][0]["value"],"DRAFT")
        self.assertEqual(facts["after_status"]["values"][0]["value"],"DRAFT")
        self.assertEqual(facts["committed"]["values"][0]["value"],False)
        self.assertIsNone(v["remediation"])
        self.assertEqual(v["root_cause"]["status"],"not-established")
    def test_failure_location_and_remediation(self):
        v=self.get("FAIL")
        self.assertIsNone(v["affected_component"]["source_location"])
        self.assertEqual(v["root_cause"]["status"],"suspected")
        self.assertTrue(v["remediation"]["validation"])
        facts={o["field"]:o for o in v["observations"]}
        self.assertNotEqual(facts["before_status"]["values"],facts["after_status"]["values"])
        self.assertEqual(facts["after_status"]["values"][0]["value"],"REVIEWED")
    def test_quarantined_failure_not_erased(self):
        v=self.get("FAIL","quarantined")
        self.assertEqual(v["result"]["execution"],"incomplete")
        self.assertIn("quarantined",v["next_action"])
    def test_conflicts_not_inferred(self):
        v=self.get("INCONCLUSIVE")
        self.assertTrue(v["conflicts"])
        self.assertIsNone(v["remediation"])
        self.assertEqual(v["root_cause"]["status"],"not-established")
    def test_links_and_holds(self):
        for v in self.views:
            self.assertIsNone(v["security_verdict"])
            self.assertFalse(v["native_execution_authorized"])
            self.assertFalse(v["actual_target_qualified"])
            refs={e["reference"] for e in v["evidence"]}
            self.assertTrue(refs)
            for f in v["observations"]:
                for val in f["values"]:self.assertTrue(set(val["evidence"])<=refs)
            md=render_markdown(v)
            self.assertIn("Actual application security verdict: Not established",md)
            self.assertIn(v["source_report_sha256"],md)
    def test_tampered_source_refused(self):
        entry=json.loads((EXAMPLES/"index.json").read_bytes())[0]
        raw=(EXAMPLES/entry["report"]).read_bytes()
        fixture=(EXAMPLES/entry["fixture"]).read_bytes()
        r=json.loads(raw);r["fixture_verdict"]="PASS"
        with self.assertRaises(ValueError):
            fixture_explanation(canonical(r),fixture,expected_sha256=entry["fixture_sha256"])
        with self.assertRaises(ValueError):
            fixture_explanation(raw,fixture+b" ",expected_sha256=entry["fixture_sha256"])
    def test_cross_project_refused(self):
        cfg=self.w.projects()[0]["config"]
        pid=self.w.register(canonical(cfg))["project_id"]
        with self.assertRaises(ValueError):
            self.w.explain(pid,self.demo["runs"][0]["run_id"])
    def test_original_report_byte_identity(self):
        from hashlib import sha256
        for v in self.views:
            self.assertEqual(sha256(self.w.report(self.pid,v["run_id"])).hexdigest(),v["source_report_sha256"])
