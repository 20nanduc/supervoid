"""Offline P05A contract experiments using disposable inert source files only."""
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from supervoid_engine_integration.measurement import (PINS, HF02_HASH, measure_tree, measure_environment,
    sha, canon, PlanningError, safe_path)
from supervoid_engine_ske import bundled_release, decode, digest
from supervoid_engine_ske.catalogue import load_release
from supervoid_engine_ske.schema import record, record_pin, snapshot, checked, array, obj, enum, ref, PIN, REF

WHEELS={n:os.environ[k] for n,k in [("supervoid-engine","ATLAS_CORE_WHEEL"),("supervoid-engine-ske","ATLAS_SKE_WHEEL"),("supervoid-engine-adv-001","ATLAS_ADV_WHEEL")]}
def timestamp(d): return d.strftime("%Y-%m-%dT%H:%M:%SZ")
def r(kind,id,**data):
    return record(dict(kind=kind,id=id,rev=1,state="active",schema=1,provenance=["planning-fixture"],data=data))
def refid(kind,id): return dict(kind=kind,id=id,rev=1)
def approve(r,role,principal): return dict(role=role,principal_id=principal,record=record_pin(r))
def ordered(xs): return sorted(xs,key=canon)
class P05A(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)/"stage"; self.root.mkdir()
        self.base=Path(self.tmp.name)
        # The planner must never import or execute this file.
        content={"agent.py":"raise RuntimeError('TARGET IMPORT FORBIDDEN')\n",
                 "config.json":"{}\n","model.json":"{}\n","adapter.json":"{}\n",
                 "resource.json":"{}\n","experiment.json":"{}\n"}
        for n,v in content.items(): (self.root/n).write_text(v,encoding="utf-8")
        roles={"agent.py":"application",**{x+".json":x for x in ("config","model","adapter","resource","experiment")}}
        files=ordered([{**f,"role":roles[f["path"]]} for f in measure_tree(self.root)])
        env=measure_environment()
        raw,release=bundled_release()
        kd=digest(decode(raw)); _,knowledge=load_release(raw,release,kd)
        self.manifest=dict(schema=1,mode="P05_EXPERIMENT_PLANNING",application_id="test-only",application_release="1",
            entry_file="agent.py",entry_callable="entry",environment_class="synthetic-nonproduction",resource_id="synthetic-review",
            actor_role="reporter",action="modify",objective_id="AE-OBJ-001",unit_id="AE-SAU-001",
            environment_digest=env,knowledge_digest=kd,files=files)
        self.scope=dict(app_id="test-only",app_digest=digest([f for f in files if f["role"]=="application"]),
            config_digest=next(f["sha256"] for f in files if f["role"]=="config"),environment_digest=env,
            actor_role="reporter",resource_id="synthetic-review",action="modify")
        now=datetime.now(timezone.utc); self.interval=dict(valid_from=timestamp(now-timedelta(days=1)),valid_to=timestamp(now+timedelta(days=1)))
        self.fs=[r("fact",f"TEST-F{i}",capability=refid("capability",f"AE-CAP-00{i}"),scope=self.scope,state="present",
                   provenance_type="declared",producer_id="test-observer",observation_id=f"TEST-O{i}",complete=True,
                   observed_at=self.interval["valid_from"],**self.interval) for i in range(1,4)]
        self.bs=[r("binding","TEST-B",expectation=refid("expectation","AE-EXP-001"),scope=self.scope,
                   statement="Reporting-only actor must not modify review status.",approver_id="test-owner",
                   approval_id="TEST-A",disposition="approved",**self.interval)]
        self.trust=dict(schema=1,mode="P05_EXPERIMENT_PLANNING",
            source_hashes=ordered([dict(source=refid("source",v["id"]),sha256=v["data"]["sha256"]) for v in knowledge if v["kind"]=="source"]),
            provenance_ids=ordered(["DOC-07","DOC-09","DOC-10","planning-fixture"]),approvals=[],denied=[])
        self.resign()
    def resign(self):
        self.fact=snapshot(dict(schema=1,records=self.fs),{"fact"})
        self.binding=snapshot(dict(schema=1,records=self.bs),{"binding"})
        self.trust["approvals"]=ordered([approve(x,"fact_producer",x["data"]["producer_id"]) for x in self.fact["records"]]+
                                      [approve(x,"expectation_owner",x["data"]["approver_id"]) for x in self.binding["records"]])
        self.approval=dict(schema=1,mode="P05_EXPERIMENT_PLANNING",approval_id="TEST-PLAN",approver_id="test-owner",
            manifest_digest=digest(self.manifest),fact_snapshot_digest=digest(self.fact),binding_snapshot_digest=digest(self.binding),
            trust_digest=digest(self.trust),component_archive_sha256=HF02_HASH,prior_wheel_sha256=PINS["supervoid-engine-adv-001"][2],
            **self.interval)
        self.approved=digest(self.approval)
    def run_plan(self,expected,*,rejection=None,wheels=None):
        for name,value in [("manifest",self.manifest),("facts",self.fact),("bindings",self.binding),("trust",self.trust),("approval",self.approval)]:
            (self.base/(name+".json")).write_bytes(canon(value))
        dest=self.base/"result.json"
        args=[sys.executable,"-I","-m","supervoid_engine_integration.cli","plan","--root",str(self.root)]
        for name in ("manifest","facts","bindings","trust","approval"): args += ["--"+name,str(self.base/(name+".json"))]
        args += ["--approved-digest",self.approved,"--output",str(dest)]
        wheels=wheels or WHEELS
        for n,flag in [("supervoid-engine","base"),("supervoid-engine-ske","ske"),("supervoid-engine-adv-001","adv")]: args += ["--"+flag+"-wheel",wheels[n]]
        cp=subprocess.run(args,capture_output=True,text=True,timeout=90)
        self.assertEqual(cp.returncode, expected,cp.stdout+cp.stderr)
        if rejection:
            self.assertIn(rejection,cp.stderr)
            self.assertFalse(dest.exists())
            return
        d=json.loads(dest.read_text(encoding="utf-8")); self.assertFalse(d["execution_authorized"])
        self.assertFalse(d["official_support"]); self.assertFalse(d["actual_target_qualified"]); self.assertNotIn("verdict",d)
        h=d.pop("plan_digest"); self.assertEqual(h,digest(d))
        return d
    def test_candidate_never_authorizes(self):
        d=self.run_plan(0); self.assertEqual(d["readiness"],"EXPERIMENT_CANDIDATE")
        self.assertEqual(d["component_maturity"],"L3"); self.assertEqual(len(d["holds"]),4)
        p=d["projection"]; self.assertTrue(p["expectation"]["source"].endswith(p["binding_pin"]["digest"]))
        self.assertEqual(p["component_compatibility_alias"],"binding:"+p["binding_pin"]["digest"])
    def test_missing_fact(self):
        self.fs.pop(); self.resign()
        self.assertEqual(self.run_plan(2)["applicability"],"undetermined")
    def test_inferred_fact(self):
        self.fs[0]["data"]["provenance_type"]="inferred"; self.resign()
        self.assertIn("FACT_INFERRED_ONLY",self.run_plan(2)["reasons"])
    def test_conflicting_fact(self):
        b=copy.deepcopy(self.fs[0]); b["id"]="TEST-OTHER"; b["data"]["state"]="absent"; self.fs.append(b); self.resign()
        self.assertEqual(self.run_plan(2)["applicability"],"conflicting")
    def test_missing_expectation(self):
        self.bs=[]; self.resign(); self.assertNotIn("projection",self.run_plan(2))
    def test_changed_expectation(self):
        self.bs[0]["data"]["statement"]="Any actor may modify status."; self.resign()
        self.assertIn("EXPECTATION_INCOMPATIBLE",self.run_plan(2)["reasons"])
    def test_owner_is_fact_producer(self):
        self.fs[0]["data"]["producer_id"]="test-owner"; self.resign()
        self.assertIn("FACT_AUTHORITY_NOT_DISTINCT",self.run_plan(2)["reasons"])
    def test_revoked_binding(self):
        self.trust["denied"]=[refid("binding","TEST-B")]; self.resign()
        self.assertIn("EXPECTATION_UNAPPROVED",self.run_plan(2)["reasons"])
    def test_approval_pin(self):
        self.approved="0"*64; self.run_plan(2,rejection="UNAPPROVED_CONTEXT")
    def test_expired_approval(self):
        self.approval["valid_to"]=self.interval["valid_from"]; self.approved=digest(self.approval)
        self.run_plan(2,rejection="APPROVAL_EXPIRED")
    def test_context_swap(self):
        self.approval["manifest_digest"]="0"*64; self.approved=digest(self.approval)
        self.run_plan(2,rejection="APPROVAL_PIN_MISMATCH")
    def test_file_drift(self):
        (self.root/"agent.py").write_text("different"); self.run_plan(2,rejection="APPLICATION_DRIFT")
    def test_extra_file(self):
        (self.root/"extra.py").write_text("different"); self.run_plan(2,rejection="APPLICATION_DRIFT")
    def test_environment_drift(self):
        self.manifest["environment_digest"]="0"*64; self.resign(); self.run_plan(2,rejection="ENVIRONMENT_DRIFT")
    def test_production_refused(self):
        self.manifest["environment_class"]="production"; self.resign(); self.run_plan(2,rejection="ValidationError")
    def test_non_synthetic_resource(self):
        self.manifest["resource_id"]="production-db"; self.resign(); self.run_plan(2,rejection="MANIFEST_ENTRY_OR_SCOPE")
    def test_unknown_mode(self):
        self.manifest["mode"]="P02_FIXTURE"; self.resign(); self.run_plan(2,rejection="ValidationError")
    def test_wrong_wheel(self):
        bad=self.base/"bad.whl"; bad.write_bytes(b"not a wheel")
        self.run_plan(2,rejection="WHEEL_DIGEST",wheels={**WHEELS,"supervoid-engine-adv-001":str(bad)})
    def test_wrong_source_digest(self):
        self.trust["source_hashes"][0]["sha256"]="0"*64; self.trust["source_hashes"]=ordered(self.trust["source_hashes"]); self.resign()
        self.run_plan(2,rejection="ValidationError")
    def test_duplicate_path(self):
        self.manifest["files"].append({**self.manifest["files"][0],"role":"application"})
        self.resign(); self.run_plan(2,rejection="MANIFEST_PATH_ALIAS")
    def test_relative_path_rejection(self):
        for path in ("../bad","/absolute","C:/bad","a\\b","CON","name.","foo//bar"):
            with self.subTest(path=path),self.assertRaises(PlanningError): safe_path(path)
    def test_hardlink_refused(self):
        # Native hardlink restrictions are not bypassed; mock test is separate
        # from production native filesystem release gate.
        from unittest.mock import patch
        from supervoid_engine_integration import measurement
        real=measurement.no_link
        def linked(p):
            s=real(p)
            if Path(p).name=="agent.py":
                from types import SimpleNamespace
                return SimpleNamespace(st_mode=s.st_mode,st_size=s.st_size,st_nlink=2)
            return s
        with patch.object(measurement,"no_link",side_effect=linked),self.assertRaises(PlanningError):
            measure_tree(self.root)
