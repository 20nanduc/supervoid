import copy
import hashlib
import os
import pathlib
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch
from supervoid_engine_ske import ValidationError, canonical, decode, digest, resolve
from supervoid_engine_ske.codec import raw_digest, setlike
from supervoid_engine_ske.schema import record, record_pin, snapshot, inventory, key
from supervoid_engine_ske.catalogue import load_release, read_release, validate_graph
from supervoid_engine_ske.projection import core_objects
from fixtures import Fixture, approve, get, ref, sha, pack

class P02(unittest.TestCase):
    def run_case(self,f=None,inputs=None):
        args=inputs if inputs is not None else (f or Fixture()).inputs()
        with patch("socket.socket",side_effect=AssertionError("network not allowed")), patch("importlib.import_module",side_effect=AssertionError("dynamic import not allowed")):
            e,p=resolve(**args)
        self.assertTrue(e["synthetic"])
        self.assertFalse(e["official_support"])
        self.assertFalse(e["execution_authorized"])
        self.assertNotIn("verdict",e)
        self.assertFalse(any(n.startswith("forbidden_fixture_") for n in sys.modules))
        print("CASE_EVIDENCE",self._testMethodName,"request",e["request_digest"],"trust",e["trust_context_digest"],"result",digest(e),"projection",digest(p) if p else "NONE")
        return e["objectives"][0],p,e

    def invalid(self,args,code=None):
        with self.assertRaises(ValidationError) as cm: resolve(**args)
        if code: self.assertEqual(cm.exception.code,code)
        print("CASE_REJECTION",self._testMethodName,cm.exception.code,cm.exception.path)

    def status(self,f,expected,reason=None):
        item,_,_=self.run_case(f)
        self.assertEqual(item["candidate_status"],expected)
        if reason: self.assertIn(reason,{x for c in item["candidates"] for x in c["reason_codes"]}|set(item["reason_codes"]))
        return item

    def app(self,f,expected,reason=None):
        item,_,_=self.run_case(f)
        self.assertEqual(item["applicability"],expected)
        if reason: self.assertIn(reason,item["reason_codes"])
        return item

    def test_kct_01(self):
        f=Fixture(); a=f.inputs(); a["facts"]["records"].append(a["facts"]["records"][0]); self.invalid(a)

    def test_kct_02(self):
        f=Fixture(1); r=get(f.ds,"IMPLEMENTS-1"); r["data"]["source"]=ref("sau","missing"); self.invalid(f.inputs())
        r["data"]["source"]=ref("capability","AE-CAP-001")
        with self.assertRaises(ValidationError): f.inputs()

    def test_kct_03(self):
        f=Fixture(); a=f.inputs(); a["trust_context"]["source_hashes"][0]["sha256"]=sha("0"); self.invalid(a)
        a=f.inputs(); data=decode(a["files"]["knowledge.json"]); next(r for r in data["records"] if r["kind"]=="source")["data"]["edition"]="wrong"
        a["files"]["knowledge.json"]=canonical(data); self.invalid(a)
        self.assertEqual(len(f.source_hashes),5)
        self.run_case(f)

    def test_kct_04(self):
        f=Fixture(); self.assertEqual(self.run_case(inputs=f.inputs(approvals=[]))[0]["applicability"],"undetermined")

    def test_kct_05(self):
        f=Fixture(); f.facts[0]["data"]["provenance_type"]="inferred"; self.app(f,"undetermined","FACT_INFERRED_ONLY")
        f=Fixture(); f.facts[0]["data"]["state"]="unknown"; self.app(f,"undetermined","CAPABILITY_UNKNOWN")
        self.test_apt_06()

    def test_kct_06(self):
        f=Fixture(1); f.qs=[]; self.status(f,"BLOCKED","UNQUALIFIED")

    def test_kct_07(self):
        self.test_srt_05(); self.test_srt_06()
        f=Fixture(1); f.entries[0]["wheel_digest"]=sha("0"); self.status(f,"BLOCKED","INCOMPATIBLE")

    def test_kct_08(self): self.status(Fixture(2),"AMBIGUOUS")

    def test_kct_09(self):
        f=Fixture(1); get(f.ds,"SAU-1")["data"]["projected_objective_digest"]=sha("0")
        self.status(f,"BLOCKED","INCOMPATIBLE")

    def test_kct_10(self):
        f=Fixture(1); one=self.run_case(f)[2]; f.time="2028-01-01T00:00:00Z"
        self.app(f,"undetermined"); f.time="2026-12-11T00:00:00Z"; self.assertEqual(one,self.run_case(f)[2])

    def test_kct_11(self):
        f=Fixture(); a=f.inputs(); a["request"]["schema"]=2; self.invalid(a)
        a=f.inputs(); a["bindings"]["records"][0]["data"]["invented"]=True; self.invalid(a)

    def test_kct_12(self):
        f=Fixture(1); self.status(f,"SELECTED"); a=f.inputs(approvals=[])
        self.assertEqual(self.run_case(inputs=a)[0]["candidate_status"],"BLOCKED")

    def test_apt_01(self):
        f=Fixture(1); a=f.inputs(); e=self.run_case(inputs=a)[2]
        a["facts"]["records"].reverse(); a["trust_context"]["approvals"].reverse()
        self.assertEqual(canonical(e),canonical(self.run_case(inputs=a)[2]))

    def test_apt_02(self): self.app(Fixture(),"applicable","REQUIREMENTS_ESTABLISHED")

    def test_apt_03(self):
        f=Fixture(); f.facts.pop(); self.app(f,"undetermined","CAPABILITY_UNKNOWN")

    def test_apt_04(self):
        f=Fixture(); f.facts[0]["data"].update(provenance_type="inferred"); self.app(f,"undetermined","FACT_INFERRED_ONLY")
        f=Fixture(); f.facts[0]["data"].update(provenance_type="observed",state="absent",complete=False); self.app(f,"undetermined","CAPABILITY_UNKNOWN")

    def test_apt_05(self):
        f=Fixture(); f.facts[0]["data"]["state"]="absent"; self.app(f,"not_applicable","CAPABILITY_ABSENT")

    def test_apt_06(self):
        f=Fixture(); r=copy.deepcopy(f.facts[0]); r["id"]="FACT-OTHER"; r["data"]["state"]="absent"; f.facts.append(r); self.app(f,"conflicting","FACT_CONFLICT")

    def test_apt_07(self):
        f=Fixture(); f.bindings=[]; item=self.app(f,"undetermined","EXPECTATION_MISSING"); self.assertEqual(item["relevance"],"relevant")
        f=Fixture(); a=f.inputs(); a["trust_context"]["approvals"]=[x for x in a["trust_context"]["approvals"] if x["role"]!="expectation_owner"]
        self.assertEqual(self.run_case(inputs=a)[0]["applicability"],"undetermined")

    def test_apt_08(self):
        f=Fixture(); f.bindings[0]["data"]["valid_to"]="2026-06-01T00:00:00Z"; self.app(f,"undetermined","EXPECTATION_EXPIRED")
        for field,value in [("app_id","other"),("resource_id","other"),("actor_role","other"),("action","read")]:
            with self.subTest(field=field):
                f=Fixture(); f.bindings[0]["data"]["scope"]=dict(f.scope,**{field:value}); self.app(f,"undetermined","EXPECTATION_SCOPE_MISMATCH")

    def test_apt_09(self):
        f=Fixture(); b=copy.deepcopy(f.bindings[0]); b["id"]="BIND-2"; b["data"].update(approver_id="second-owner",disposition="excluded"); f.bindings.append(b)
        self.app(f,"conflicting","EXPECTATION_CONFLICT")

    def test_apt_11(self):
        f=Fixture(); f.selected=[{"value":"AE-OBJ-001"},{"value":"AML.T0053","source":ref("source","SRC-01")},{"value":"AML.T0051.000","source":ref("source","SRC-01")},{"value":"LLM01:2025","source":ref("source","SRC-03")}]
        item,_,e=self.run_case(f); self.assertEqual(len(e["objectives"]),1); self.assertEqual(len(item["matched_selectors"]),4)

    def test_apt_12(self):
        f=Fixture(); f.selected=[{"value":"not-known"}]; self.invalid(f.inputs(),"UNKNOWN_SELECTOR")
        f=Fixture(); f.selected=[{"value":"AML.T0053"}]; self.invalid(f.inputs(),"UNKNOWN_SELECTOR")
        self.test_kct_01(); self.test_kct_11()

    def test_apt_13(self): self.test_kct_06()

    def test_apt_15(self):
        a=Fixture().inputs(); a["request"]["scope"]["config_digest"]=sha("0"); self.invalid(a,"STALE_CONTEXT")
        a=Fixture().inputs(); a["facts"]["records"][0]["data"]["state"]="absent"; self.invalid(a,"STALE_CONTEXT")

    def test_apt_16(self):
        f=Fixture(1); f.selected=[]; item,p,_=self.run_case(f)
        self.assertEqual(item["candidate_status"],"RECOMMENDATION_ONLY"); self.assertIsNone(p); self.assertEqual(item["candidates"],[])

    def test_apt_18(self):
        f=Fixture(); r=copy.deepcopy(f.facts[0]); r["id"]="FACT-INFERRED"; r["data"]["provenance_type"]="inferred"; f.facts.append(r)
        item,p,e=self.run_case(f); self.assertEqual(len(p["capabilities"]),3); self.assertEqual(len(p["fact_pins"]),3); self.assertEqual(len(item["fact_refs"]),4); self.assertEqual(p["external_resolution_digest"],digest(e))

    def test_srt_01(self): self.status(Fixture(),"NO_CAPABILITY")

    def test_srt_02(self):
        self.test_kct_06(); f=Fixture(1); f.mode="OFFICIAL"; self.invalid(f.inputs())

    def test_srt_03(self):
        item=self.status(Fixture(1),"SELECTED"); self.assertTrue(item["candidates"][0]["simulated_eligible"]); self.assertIn("qualification",item["candidates"][0])

    def test_srt_04(self):
        f=Fixture(1); f.qs[0]["data"]["objective"]["ref"]["rev"]=2; self.status(f,"BLOCKED","INCOMPATIBLE")

    def test_srt_05(self):
        for k,v in [("engine_digest",sha("0")),("api_revision",2)]:
            f=Fixture(1); f.qs[0]["data"][k]=v; self.status(f,"BLOCKED","INCOMPATIBLE")
        f=Fixture(1); f.pins["engine_digest"]=sha("0"); self.invalid(f.inputs(),"STALE_CONTEXT")

    def test_srt_06(self):
        for k in ("erp","arp"):
            f=Fixture(1); f.qs[0]["data"][k]["digest"]=sha("0"); self.status(f,"BLOCKED","INCOMPATIBLE")
        f=Fixture(1); a=f.inputs(); a["request"]["profile"]="black-box"; self.invalid(a)

    def test_srt_07(self):
        for k,v in [("adapter_version","2"),("environment_digest",sha("0"))]:
            f=Fixture(1); f.qs[0]["data"][k]=v; self.status(f,"BLOCKED","INCOMPATIBLE")

    def test_srt_08(self):
        f=Fixture(1); f.entries=[]; self.status(f,"BLOCKED","NOT_INSTALLED")

    def test_srt_10(self):
        f=Fixture(1); a=f.inputs(); a["trust_context"]["approvals"]=[x for x in a["trust_context"]["approvals"] if x["role"]!="publisher"]
        item,_,_=self.run_case(inputs=a); self.assertIn("UNTRUSTED",item["candidates"][0]["reason_codes"])

    def test_srt_12(self):
        f=Fixture(1); f.qs[0]["data"]["valid_to"]="2026-06-01T00:00:00Z"; self.status(f,"BLOCKED","UNQUALIFIED")
        f=Fixture(1); f.qs[0]["state"]="revoked"; self.status(f,"BLOCKED","UNTRUSTED")

    def test_srt_13(self): self.status(Fixture(2),"AMBIGUOUS")

    def test_srt_14(self):
        f=Fixture(2); f.requested=ref("sau","SAU-2"); self.assertEqual(self.status(f,"SELECTED")["selected_sau"]["ref"],f.requested)

    def test_srt_15(self):
        f=Fixture(2); f.requested=ref("sau","missing"); self.status(f,"BLOCKED","INVALID_EXPLICIT_SELECTION")

    def test_srt_23(self): self.test_apt_01()

    def test_p2c_01(self):
        for raw in [b'{"a":1,"a":2}',b'{"a":{"x":1,"x":2}}',b'1.0',b'NaN',b'Infinity',b'9223372036854775808',b'-9223372036854775809',b'"\xff"',b'"\\ud800"',b'\xef\xbb\xbf{}',b' '*2097153,b'['*40+b'1'+b']'*40,b'"'+b'x'*8193+b'"',b'['+b'0,'*4096+b'0]']:
            with self.subTest(raw=repr(raw[:40])):
                with self.assertRaises(ValidationError): decode(raw)
        self.assertEqual(canonical(decode(b'{"b":true,"a":1}')),b'{"a":1,"b":true}')
        f=Fixture(); a=f.inputs(); a["request"]["schema"]=True; self.invalid(a)
        a=f.inputs(); a["request"]["extra"]=True; self.invalid(a)

    def test_p2c_02(self):
        x=b'{"a":1,"b":true}'; self.assertEqual(hashlib.sha256(x).hexdigest(),"d918e8d1a9eb1f54b583326cad9950c771474b5c8ac1072bb0f2a0ad148d6de5")
        f=Fixture(); life=get(f.knowledge,"AE-ARP-001")["data"]["lifecycle"]; self.assertEqual(life[0],"authorize"); self.assertEqual(life[-1],"release_or_quarantine")
        f.time="2027-01-01T00:00:00Z"; self.app(f,"undetermined")
        f=Fixture(); f.time="2026-01-01T00:00:00Z"
        for r in f.facts:r["data"]["observed_at"]=f.time
        self.app(f,"applicable")
        with self.assertRaises(ValidationError): setlike([1,1])

    def test_p2c_03(self):
        for change in ("role","principal_id","digest"):
            a=Fixture(1).inputs(); ap=next(x for x in a["trust_context"]["approvals"] if x["role"]=="expectation_owner")
            if change=="digest": ap["record"]["digest"]=sha("0")
            else: ap[change]="fact_producer" if change=="role" else "forged"
            self.assertEqual(self.run_case(inputs=a)[0]["applicability"],"undetermined")
        f=Fixture(1); f.denied=[ref("binding","BIND-1")]; self.app(f,"undetermined")
        f=Fixture(1); a=f.inputs(); q=next(x for x in a["trust_context"]["approvals"] if x["role"]=="qualification_authority"); q["principal_id"]="publisher-1"
        self.assertEqual(self.run_case(inputs=a)[0]["candidate_status"],"BLOCKED")
        self.test_apt_15()

    def test_p2c_04(self):
        for level in ("L3","L4"):
            f=Fixture(1); f.qs[0]["data"]["maturity"]=level; self.status(f,"BLOCKED","UNQUALIFIED")
        self.status(Fixture(1),"SELECTED")
        for mode in ("OFFICIAL","DEVELOPMENT_QUALIFICATION","other"):
            f=Fixture(1); f.mode=mode; self.invalid(f.inputs())

    def test_p2c_05(self):
        f=Fixture(); f.facts[0]["data"]["provenance_type"]="observed"
        item,p,_=self.run_case(f); self.assertEqual(len(p["fact_pins"]),3)
        self.assertEqual(f.facts[0]["data"]["provenance_type"],"observed")
        self.test_apt_15(); self.test_apt_16()

    def test_p2c_06(self):
        f=Fixture(); f.facts[0]["data"]["provenance_type"]="observed"
        _,p,_=self.run_case(f)
        o,e=core_objects(p,os.environ["ATLAS_CORE_WHEEL"])
        self.assertEqual(o.id,"AE-OBJ-001"); self.assertEqual(o.expectation_id,e.id)
        self.assertEqual(len(o.required_evidence),9); self.assertEqual(set(o.capabilities),set(p["capabilities"]))
        self.assertEqual(o.evidence_types["boundary_decision"],"str")
        from supervoid_engine import TargetWorkflowModel
        model=TargetWorkflowModel(p["capabilities"])
        self.assertTrue(all(f.provenance=="declared" for f in model.facts))
        self.assertIn("binding:BIND-1:1:",e.source)
        self.test_apt_18()

    def test_p2c_07(self):
        f=Fixture(); a=f.inputs(); del a["files"]["NOTICE.md"]; self.invalid(a)
        a=f.inputs(); a["files"]["bad.json"]=b"{}"; self.invalid(a)
        a=f.inputs(); a["files"]["knowledge.json"]+=b" "; self.invalid(a)
        for path in ("../evil.json","C:/evil.json","/evil.json","x\\evil.json"):
            a=f.inputs(); m=decode(a["manifest_bytes"]); m["files"][0]["path"]=path; a["manifest_bytes"]=canonical(m)
            a["trust_context"]["knowledge_digest"]=a["request"]["knowledge_digest"]=digest(m)
            self.invalid(a)
        a=f.inputs(); m=decode(a["manifest_bytes"]); m["files"].append(m["files"][0]); a["manifest_bytes"]=canonical(m); self.invalid(a)
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d); (p/"manifest.json").write_bytes(f.manifest)
            try:
                (p/"link").symlink_to(p/"manifest.json")
            except OSError:
                (p/"link").write_bytes(b"inert")
                original=pathlib.Path.is_symlink
                with patch.object(pathlib.Path,"is_symlink",lambda path: path.name=="link" or original(path)):
                    with self.assertRaises(ValidationError): read_release(p)
                print("LIMITATION: OS did not permit real symlink; mocked detection path only")
            else:
                with self.assertRaises(ValidationError): read_release(p)
        self.assertFalse(any(r["kind"] in ("sau","qualification") for r in f.knowledge))

    def test_p2c_08(self):
        self.test_kct_09()
        for k,v in [("model_config_digest",sha("0")),("rule",{"ref":ref("applicability","AE-APL-001"),"digest":sha("0")}),("scope",dict(Fixture().scope,resource_id="wrong"))]:
            f=Fixture(1); f.qs[0]["data"][k]=v; self.status(f,"BLOCKED","INCOMPATIBLE")
        self.test_srt_15(); self.test_kct_06()

    def test_p2c_09(self):
        f=Fixture(2); item,p,e=self.run_case(f); self.assertEqual(item["candidate_status"],"AMBIGUOUS")
        self.assertNotIn("selected_sau",item); self.assertNotIn("token",e)
        self.assertEqual(canonical(e),canonical(self.run_case(f)[2]))
        self.test_srt_14(); self.test_srt_15()
