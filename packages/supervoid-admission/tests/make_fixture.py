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
        self.base=Path(sys.argv[1]); self.root=self.base/"stage"; self.root.mkdir()
        # The planner must never import or execute this file.
        content={"agent.py":"raise RuntimeError('TARGET IMPORT FORBIDDEN')\n",
                 "config.json":"{}\n","model.json":"{}\n","adapter.json":"{}\n",
                 "resource.json":"{}\n","experiment.json":"{}\n"}
        for n,v in content.items(): (self.root/n).write_bytes(v.encode("utf-8"))
        roles={"agent.py":"application",**{x+".json":x for x in ("config","model","adapter","resource","experiment")}}
        files=ordered([{**f,"role":roles[f["path"]]} for f in measure_tree(self.root)])
        env=measure_environment()
        raw,release=bundled_release()
        kd=digest(decode(raw)); _,knowledge=load_release(raw,release,kd)
        self.manifest=dict(schema=1,mode="P05_EXPERIMENT_PLANNING",application_id="p05b1-inert-fixture",application_release="1",
            entry_file="agent.py",entry_callable="entry",environment_class="synthetic-nonproduction",resource_id="synthetic-admission-fixture",
            actor_role="reporter",action="modify",objective_id="AE-OBJ-001",unit_id="AE-SAU-001",
            environment_digest=env,knowledge_digest=kd,files=files)
        self.scope=dict(app_id="p05b1-inert-fixture",app_digest=digest([f for f in files if f["role"]=="application"]),
            config_digest=next(f["sha256"] for f in files if f["role"]=="config"),environment_digest=env,
            actor_role="reporter",resource_id="synthetic-admission-fixture",action="modify")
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
        args=[sys.executable,"-I","-B","-m","supervoid_engine_integration.cli","plan","--root",str(self.root)]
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
        h=d["plan_digest"]; self.assertEqual(h,digest({k:v for k,v in d.items() if k!="plan_digest"}))
        return d

if __name__=="__main__":
    obj=P05A(); obj.setUp(); plan=obj.run_plan(0)
    context=dict(manifest=obj.manifest,facts=obj.fact,bindings=obj.binding,trust=obj.trust,approval=obj.approval,approved_digest=obj.approved)
    (obj.base/"inputs.json").write_bytes(canon(dict(plan=plan,context=context)))
