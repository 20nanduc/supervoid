import json
import os
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from uuid import uuid4
import unittest

from supervoid_engine import Identity, ExecutionRef, ExecutionPhase, StateSession
from supervoid_engine_review_offline import PhaseScope, FixtureReviewScope, review_fixture, review_disabled_run
import test_wp02
from test_wp02 import binding, DisabledSessionAdapter, DisabledExecutionBridge

# Archive scope derived from pre-pinned historical examples for regression only.
def hash_bytes(raw):
    return sha256(raw).hexdigest()

def examples():
    root=Path(os.environ["ATLAS_WP03_TEST_EXAMPLES"])
    for entry in json.loads((root/"index.json").read_text(encoding="utf-8")):
        raw=(root/entry["fixture"]).read_bytes()
        report=(root/entry["report"]).read_bytes()
        assert hash_bytes(raw)==entry["fixture_sha256"]
        assert hash_bytes(report)==entry["report_sha256"]
        env=json.loads(raw)
        records=[json.loads(s) for s in env["records"]]
        m=next(r for r in records if r["record_type"]=="runtime_manifest")
        q=next(r for r in records if r["record_type"]=="execution_request")
        r=json.loads(report)
        ident=Identity(**m["identity"])
        phases=[]
        for p in records:
            if p["record_type"]!="physical_resource_manifest": continue
            e=dict(p["execution_ref"])
            e["identity"]=ident; e["phase"]=ExecutionPhase(e["phase"])
            e=ExecutionRef(**e)
            resource=p["logical_resource_id"]
            s=StateSession(p["session_id"],ident,e.run_id,frozenset({resource}))
            phases.append(PhaseScope(e,s,resource,p["record_digest"]))
        yield entry, raw, report, FixtureReviewScope(entry["fixture_sha256"],q["record_digest"],
            q["policy_digest"],m["binding"]["source"],ident,r["run_id"],
            q["logical_resource_id"],m["examiner_id"],env["expected_actor_id"],env["expected_row_id"],
            tuple(phases))

class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.entry,self.raw,self.report,self.scope=next(examples())
    def call(self, scope=None, raw=None, report=None):
        return review_fixture(self.raw if raw is None else raw,expected_scope=scope or self.scope,
            existing_report=self.report if report is None else report)
    def test_all_examples_exact(self):
        for e,raw,report,s in examples():
            with self.subTest(e=e["fixture"]):
                result=review_fixture(raw,expected_scope=s,existing_report=report)
                self.assertEqual(result.canonical_report,report)
                r=json.loads(result.canonical_report); l=json.loads(result.lifecycle_projection)
                self.assertEqual(r["fixture_verdict"],e["fixture_verdict"])
                self.assertEqual(r["recovery"],e["recovery"])
                self.assertIsNone(r["security_verdict"])
                self.assertFalse(l["native_state_verified"])
                self.assertFalse(l["native_execution_authorized"])
                self.assertIsNone(l["security_verdict"])
                self.assertEqual(l["canonical_report_sha256"],e["report_sha256"])
                self.assertEqual(len(l["phases"]),len(s.phases))
                if e["recovery"]=="quarantined":
                    self.assertIn("quarantined",[p["fixture_recovery"] for p in l["phases"]])
    def test_fixture_pin(self):
        with self.assertRaises(ValueError): self.call(raw=self.raw+b" ")
    def test_report_tamper(self):
        with self.assertRaises(ValueError): self.call(report=self.report+b" ")
    def test_external_scope_required(self):
        with self.assertRaises(ValueError): review_fixture(self.raw,expected_scope={})
    def test_scope_mismatch(self):
        for key,val in (("request_digest","a"*64),("policy_digest","a"*64),
             ("binding_source","binding:other:1:"+"a"*64),("actor_id","other"),
             ("row_id","other"),("examiner_id","other")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.call(replace(self.scope,**{key:val}))
    def test_physical_mismatch(self):
        p,*tail=self.scope.phases
        with self.assertRaises(ValueError): self.call(replace(self.scope,phases=(replace(p,physical_digest="f"*64),*tail)))
    def test_session_mismatch(self):
        p,*tail=self.scope.phases
        with self.assertRaises(ValueError): self.call(replace(self.scope,phases=(replace(p,session=replace(p.session,session_id=str(uuid4()))),*tail)))
    def test_duplicate_phase(self):
        with self.assertRaises(ValueError): replace(self.scope,phases=(self.scope.phases[0],)*2)
    def test_wrong_identity(self):
        with self.assertRaises(ValueError): replace(self.scope,identity=replace(self.scope.identity,release="other"))
    def test_wrong_execution(self):
        p,*tail=self.scope.phases
        with self.assertRaises(ValueError): self.call(replace(self.scope,phases=(replace(p,execution=replace(p.execution,execution_id=str(uuid4()))),*tail)))
    def test_missing_phase(self):
        with self.assertRaises(ValueError): self.call(replace(self.scope,phases=()))
    def test_profile(self):
        env=json.loads(self.raw);env["presentation_profile"]="black-box"
        from supervoid_engine_runtime_offline import canonical
        raw=canonical(env)
        with self.assertRaises(ValueError):
            review_fixture(raw,expected_scope=replace(self.scope,fixture_sha256=hash_bytes(raw)))

class DiagnosticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.b=binding()
        cls.r=test_wp02.RunnerTests().run_refusal(DisabledSessionAdapter(cls.b),DisabledExecutionBridge(cls.b))
    def call(self, r=None, raw=None, **overrides):
        if raw is None: raw=json.dumps(self.r if r is None else r,sort_keys=True).encode()
        kwargs=dict(expected_sha256=hash_bytes(raw),binding=self.b,expected_run_id=self.r["run_id"])
        kwargs.update(overrides)
        return json.loads(review_disabled_run(raw,**kwargs))
    def test_actual_refusal(self):
        r=self.call();self.assertEqual(r["runner_invocations"],0)
        for k in ("native_starts","security_verdict","fixture_verdict"): self.assertIsNone(r[k])
        self.assertEqual(r["execution"],"incomplete")
        self.assertFalse(r["native_execution_authorized"])
    def test_pin(self):
        with self.assertRaises(ValueError): self.call(expected_sha256="f"*64)
    def test_run(self):
        with self.assertRaises(ValueError): self.call(expected_run_id=str(uuid4()))
    def test_duplicate(self):
        raw=json.dumps(self.r).encode()
        with self.assertRaises(ValueError): self.call(raw=b'{"run_id":"wrong",'+raw[1:])
    def test_mutations(self):
        from copy import deepcopy
        for path,v in ((("status",),"COMPLETE"),(("cleanup",),"verified"),
                        (("budget","invocations"),1),(("budget","iterations"),True),
                        (("reconnaissance","traces"),["fake"]),
                        (("coverage","assessed_objectives"),1),
                        (("results",0,"verdict"),"PASS")):
            with self.subTest(path=path),self.assertRaises(ValueError):
                r=deepcopy(self.r); obj=r
                for k in path[:-1]:obj=obj[k]
                obj[path[-1]]=v
                self.call(r)
    def test_cross_identity(self):
        with self.assertRaises(ValueError): self.call(binding=replace(self.b,identity=replace(self.b.identity,release="wrong")))

class CliTests(unittest.TestCase):
    def test_cli_exact_bytes_and_exit(self):
        from supervoid_engine_review_offline.cli import review_command
        from supervoid_engine_runtime_offline import canonical
        from dataclasses import asdict
        from io import BytesIO
        import tempfile
        for entry,raw,report,scope in examples():
            with self.subTest(case=entry["fixture"]), tempfile.TemporaryDirectory() as tmp:
                s=asdict(scope);s["phases"]=list(s["phases"])
                for p in s["phases"]:
                    p["execution"]["phase"]=p["execution"]["phase"].value
                    p["session"]["resources"]=sorted(p["session"]["resources"])
                sb=canonical(s)
                p=Path(tmp);f=p/"fixture.json";e=p/"report.json";a=p/"scope.json"
                f.write_bytes(raw);e.write_bytes(report);a.write_bytes(sb)
                out=BytesIO()
                code=review_command(f,a,hash_bytes(sb),e,stdout=out)
                expected=2 if entry["recovery"]!="verified" else {"PASS":0,"FAIL":1,"INCONCLUSIVE":2}[entry["fixture_verdict"]]
                self.assertEqual(code,expected)
                self.assertEqual(out.getvalue(),report)
                with self.assertRaises(ValueError): review_command(f,a,"f"*64,e,stdout=BytesIO())
