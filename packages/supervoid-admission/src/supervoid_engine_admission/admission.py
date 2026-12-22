"""Local, synthetic-only, fail-closed admission. Never runs target code."""
import hashlib
import io
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import uuid
from datetime import datetime, timezone, timedelta
from importlib import metadata, util
from pathlib import Path
from zipfile import ZipFile

P05A_WHEEL = "349c02b685ef058533509f553e5a145a13aef199dfc62cba3cb92a3b7fd989fb"
FIXTURE = {"agent.py": b"raise RuntimeError('TARGET IMPORT FORBIDDEN')\n",
           **{x+".json": b"{}\n" for x in ("config","model","adapter","resource","experiment")}}
LIMITS = dict(baseline_invocations=1, scenario_invocations=1, max_invocations=2, max_iterations=1,
              max_model_calls=0, network_allowed=False, deadline_seconds=60)
HOLDS = ["NATIVE_EXECUTION_BRIDGE_PENDING","EVIDENCE_PERSISTENCE_PENDING",
         "RESOURCE_ISOLATION_AND_LEASE_PROOF_PENDING","ACTUAL_TARGET_QUALIFICATION_PENDING",
         "RT-P02-001_DEFERRED_MANDATORY"]
class AdmissionError(ValueError):
    """Fixed reason code; no uncontrolled exception details."""
def require(ok, code):
    if not ok: raise AdmissionError(code)
def canon(x):
    return json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()
def sha(x): return hashlib.sha256(x).hexdigest()
def digest(x): return sha(canon(x))
def clone(x):
    # Accept exact builtins, bounded depth/size, no custom objects or numeric aliases.
    count=0
    def visit(v, depth=0):
        nonlocal count
        count+=1
        require(count<=50000 and depth<=24,"INVALID_INPUT")
        t=type(v)
        if t is dict:
            require(all(type(k) is str and len(k)<=1024 for k in v),"INVALID_INPUT")
            return {k:visit(y,depth+1) for k,y in v.items()}
        if t is list: return [visit(y,depth+1) for y in v]
        require(t in (str,int,bool,type(None)),"INVALID_INPUT")
        if t is str: require(len(v)<=65536,"INVALID_INPUT")
        if t is int: require(abs(v)<=2**63-1,"INVALID_INPUT")
        return v
    out=visit(x)
    require(len(canon(out))<=2*1024*1024,"INPUT_LIMIT")
    return out
def exact(x, fields):
    require(type(x) is dict and set(x)==set(fields.split()),"SCHEMA")
    require(type(x.get("schema")) is int and x["schema"]==1,"SCHEMA")
def hexpin(x):
    return type(x) is str and re.fullmatch("[a-f0-9]{64}",x) is not None
def ident(x):
    return type(x) is str and re.fullmatch("[A-Za-z0-9][A-Za-z0-9_.-]{0,95}",x) is not None
def uid(x):
    return type(x) is str and re.fullmatch("[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}",x) is not None
def utc(x):
    require(type(x) is str and re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z",x),"TIME_FORMAT")
    try: return datetime.strptime(x,"%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError: raise AdmissionError("TIME_FORMAT") from None
def now(): return datetime.now(timezone.utc)
def stamp(t): return t.strftime("%Y-%m-%dT%H:%M:%SZ")
def interval(x,t, bounded=True):
    f,e=utc(x["valid_from"]),utc(x["valid_to"])
    require(f<=t<e and (not bounded or e-f<=timedelta(minutes=15)),"AUTHORITY_EXPIRED_OR_WINDOW")
    return f,e
def no_link(p):
    s=p.lstat()
    require(not stat.S_ISLNK(s.st_mode) and not getattr(s,"st_file_attributes",0)&0x400,"LINK_OR_REPARSE")
    return s
def directory(p):
    p=Path(os.path.abspath(p))
    for q in reversed([p,*p.parents]): require(stat.S_ISDIR(no_link(q).st_mode),"DIRECTORY_REQUIRED")
    return p
def read(p,lim=16*1024*1024):
    # Same-API file identity; Windows path/handle ctime semantics differ.
    def key(s):
        require(stat.S_ISREG(s.st_mode) and s.st_nlink==1 and s.st_ino and s.st_size<=lim
                and not getattr(s,"st_file_attributes",0)&0x400,"NOT_REGULAR")
        birth=getattr(s,"st_birthtime_ns",None)
        if os.name=="nt": require(type(birth) is int,"FILE_IDENTITY")
        return (s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_mode,s.st_nlink,
                birth if os.name=="nt" else s.st_ctime_ns)
    p=Path(p); directory(p.parent)
    k=key(no_link(p))
    with p.open("rb") as f:
        a=os.fstat(f.fileno()); data=f.read(lim+1); b=os.fstat(f.fileno())
        require(key(a)==key(b)==key(no_link(p))==k and a.st_ctime_ns==b.st_ctime_ns and len(data)==k[2],"FILE_CHANGED")
        with p.open("rb") as g:
            c=os.fstat(g.fileno())
            require(key(c)==k and c.st_ctime_ns==b.st_ctime_ns,"FILE_CHANGED")
    require(key(no_link(p))==k,"FILE_CHANGED")
    return data
def parse(raw):
    def pairs(xs):
        d={}
        for k,v in xs:
            require(k not in d,"DUPLICATE_KEY"); d[k]=v
        return d
    def bad(_): raise AdmissionError("INVALID_INPUT")
    return clone(json.loads(raw.decode(),object_pairs_hook=pairs,parse_float=bad,parse_constant=bad))
def path_pin(p): return digest(os.path.normcase(str(p)))
def put(p,data):
    with p.open("xb") as f:
        f.write(canon(data)); f.flush(); os.fsync(f.fileno())
def initialize_ledger(root):
    """Trusted host provisioning only: new directory, never reset automatically."""
    p=Path(os.path.abspath(root)); directory(p.parent); p.mkdir(exist_ok=False)
    info={"schema":1,"ledger_id":str(uuid.uuid4()),"path_digest":path_pin(p)}
    put(p/"ledger.json",info)
    return info
def check_fixture(root,m):
    require(type(m) is dict and type(m.get("files")) is list,"FIXTURE_SCOPE")
    expected={"application_id":"p05b1-inert-fixture","application_release":"1",
              "resource_id":"synthetic-admission-fixture","environment_class":"synthetic-nonproduction",
              "entry_file":"agent.py","entry_callable":"entry","actor_role":"reporter","action":"modify",
              "objective_id":"AE-OBJ-001","unit_id":"AE-SAU-001","mode":"P05_EXPERIMENT_PLANNING"}
    require(all(m.get(k)==v for k,v in expected.items()),"FIXTURE_SCOPE")
    rows=[dict(path=n,sha256=sha(b),bytes=len(b),role="application" if n=="agent.py" else n[:-5]) for n,b in FIXTURE.items()]
    require(all(type(r) is dict for r in m["files"]) and canon(sorted(m["files"],key=canon))==canon(sorted(rows,key=canon)),"FIXTURE_MANIFEST")
    require({p.name for p in root.iterdir()}==set(FIXTURE),"FIXTURE_TREE")
    for n,b in FIXTURE.items(): require(read(root/n)==b,"FIXTURE_BYTES")
def verify_integration(wheel):
    require(not any(n=="supervoid_engine_integration" or n.startswith("supervoid_engine_integration.") for n in sys.modules),"PREIMPORT_REQUIRED")
    raw=read(Path(wheel)); require(sha(raw)==P05A_WHEEL,"INTEGRATION_WHEEL")
    ds=[d for d in metadata.distributions() if re.sub("[-_.]+","-",d.metadata.get("Name","")).lower()=="supervoid-engine-integration"]
    require(len(ds)==1 and ds[0].version=="0.1.1","INTEGRATION_DISTRIBUTION")
    d=ds[0]
    require(json.loads(d.read_text("direct_url.json") or "{}").get("archive_info",{}).get("hashes",{}).get("sha256")==P05A_WHEEL,"INTEGRATION_PROVENANCE")
    with ZipFile(io.BytesIO(raw)) as z:
        names=z.namelist()
        require(len(names)==len(set(names)) and z.testzip() is None,"INTEGRATION_WHEEL")
        for n in names:
            if n.endswith(".dist-info/RECORD"): continue
            p=Path(d.locate_file(n))
            require(p.resolve().is_relative_to(Path(sys.prefix).resolve()) and read(p)==z.read(n),"INTEGRATION_BYTES")
        root=Path(d.locate_file("supervoid_engine_integration"))
        spec=util.find_spec("supervoid_engine_integration")
        require(spec is not None and Path(spec.origin).resolve()==(root/"__init__.py").resolve(),"INTEGRATION_ORIGIN")
        actual={p.relative_to(root.parent).as_posix() for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts}
        require(actual=={n for n in names if n.startswith("supervoid_engine_integration/")},"INTEGRATION_INVENTORY")
def replan(root,context,wheels,integration_wheel):
    verify_integration(integration_wheel)
    require(type(wheels) is dict and set(wheels)=={"supervoid-engine","supervoid-engine-ske","supervoid-engine-adv-001"},"WHEEL_SET")
    with tempfile.TemporaryDirectory(prefix="atlas-admission-") as td:
        p=Path(td); args=[sys.executable,"-I","-B","-X","pycache_prefix="+str(p/"cache"),"-m","supervoid_engine_integration.cli","plan","--root",str(root)]
        for n in ("manifest","facts","bindings","trust","approval"):
            file=p/(n+".json"); put(file,context[n]); args+=["--"+n,str(file)]
        args+=["--approved-digest",context["approved_digest"],"--output",str(p/"result.json")]
        for n,flag in (("supervoid-engine","base"),("supervoid-engine-ske","ske"),("supervoid-engine-adv-001","adv")):
            args+=["--"+flag+"-wheel",str(Path(wheels[n]).absolute())]
        proc=subprocess.run(args,cwd=p,capture_output=True,timeout=90)
        require(proc.returncode==0,"REPLAN_REFUSED")
        return parse(read(p/"result.json",2*1024*1024))
def semantic(plan):
    require(type(plan) is dict and hexpin(plan.get("plan_digest")),"PLAN_SCHEMA")
    c={k:v for k,v in plan.items() if k!="plan_digest"}
    require(digest(c)==plan["plan_digest"],"PLAN_DIGEST")
    require(type(c.get("schema")) is int and c["schema"]==1 and c.get("record_type")=="P05_EXPERIMENT_PLAN"
            and c.get("readiness")=="EXPERIMENT_CANDIDATE" and c.get("applicability")=="applicable"
            and c.get("execution_authorized") is False and c.get("official_support") is False
            and c.get("actual_target_qualified") is False and c.get("component_maturity")=="L3"
            and "verdict" not in c,"PLAN_NOT_CANDIDATE")
    utc(c["as_of"])
    del c["as_of"]
    return c
def check_plan_age(plan,t):
    age=t-utc(plan["as_of"])
    require(timedelta()<=age<=timedelta(minutes=15),"PLAN_STALE_OR_FUTURE")
def check_final_validity(plan,context,approval,authority,t):
    # One UTC observation for all final temporal guards; the ledger ID is already consumed.
    check_plan_age(plan,t)
    interval(approval,t)
    interval(authority,t)
    interval(context["approval"],t,False)
def validate(plan,context,request,approval,approved_digest,authority,authority_digest,ledger,t):
    original=semantic(plan)
    check_plan_age(plan,t)
    exact(request,"schema record_type request_id plan_digest manifest_digest binding_digest environment_digest planning_approval_digest mode resource_id limits")
    require(request["record_type"]=="P05B1_EXECUTION_REQUEST" and uid(request["request_id"])
            and request["mode"]=="SYNTHETIC_ADMISSION_ONLY" and request["resource_id"]=="synthetic-admission-fixture"
            and canon(request["limits"])==canon(LIMITS),"REQUEST_SCOPE_OR_LIMITS")
    pins={"plan_digest":plan["plan_digest"],"manifest_digest":plan["manifest_digest"],
          "binding_digest":plan["projection"]["binding_pin"]["digest"],"environment_digest":plan["environment_digest"],
          "planning_approval_digest":plan["approval_digest"]}
    require(all(hexpin(request[k]) and request[k]==v for k,v in pins.items()),"REQUEST_PIN_MISMATCH")
    require(hexpin(context["approved_digest"]) and digest(context["approval"])==context["approved_digest"]==plan["approval_digest"],"PLANNING_APPROVAL_PIN")
    pf,pe=interval(context["approval"],t,False)
    exact(authority,"schema record_type owner_id ledger_id path_digest valid_from valid_to revoked_request_ids revoked_approval_ids")
    require(authority["record_type"]=="P05B1_LOCAL_AUTHORITY" and ident(authority["owner_id"]) and uid(authority["ledger_id"])
            and hexpin(authority["path_digest"]) and hexpin(authority_digest) and digest(authority)==authority_digest,"UNTRUSTED_AUTHORITY")
    af,ae=interval(authority,t)
    for key,checker in (("revoked_request_ids",uid),("revoked_approval_ids",ident)):
        a=authority[key]; require(type(a) is list and all(checker(x) for x in a) and len(a)==len(set(a)),"REVOCATION_SCHEMA")
    exact(approval,"schema record_type approval_id approver_id request_digest authority_digest valid_from valid_to")
    require(approval["record_type"]=="P05B1_EXECUTION_APPROVAL" and ident(approval["approval_id"]) and
            approval["approval_id"]!=context["approval"]["approval_id"] and
            approval["approver_id"]==authority["owner_id"]==context["approval"]["approver_id"],"APPROVAL_AUTHORITY")
    require(hexpin(approved_digest) and digest(approval)==approved_digest and approval["request_digest"]==digest(request)
            and approval["authority_digest"]==authority_digest,"EXECUTION_APPROVAL_PIN")
    ef,ee=interval(approval,t)
    require(max(pf,af)<=ef<ee<=min(pe,ae),"APPROVAL_WINDOW")
    require(request["request_id"] not in authority["revoked_request_ids"] and
            not {approval["approval_id"],context["approval"]["approval_id"]}.intersection(authority["revoked_approval_ids"]),"REVOKED")
    info=parse(read(ledger/"ledger.json"))
    require(canon(info)==canon({"schema":1,"ledger_id":authority["ledger_id"],"path_digest":authority["path_digest"]})
            and info["path_digest"]==path_pin(ledger),"LEDGER_PIN")
    require(not (ledger/(request["request_id"]+".json")).exists(),"REQUEST_REPLAY")
    return original
def admit(*,root,plan,context,request,approval,approved_digest,authority,authority_digest,ledger_root,wheels,integration_wheel):
    """Host supplies trusted pins independently. Not a token or dispatch API."""
    try:
        plan,context,request,approval,authority=map(clone,(plan,context,request,approval,authority))
        require(type(context) is dict and set(context)=={"manifest","facts","bindings","trust","approval","approved_digest"},"CONTEXT_SCHEMA")
        root=directory(root); ledger=directory(ledger_root)
        require(not ledger.is_relative_to(root) and not root.is_relative_to(ledger),"LEDGER_SCOPE")
        check_fixture(root,context["manifest"])
        original=validate(plan,context,request,approval,approved_digest,authority,authority_digest,ledger,now())
        fresh=replan(root,context,wheels,integration_wheel)
        require(canon(semantic(fresh))==canon(original),"PLAN_CONTEXT_CHANGED")
        check_fixture(root,context["manifest"])
        validate(plan,context,request,approval,approved_digest,authority,authority_digest,ledger,now())
        out={"schema":1,"record_type":"P05B1_ADMISSION_RECORD","status":"SYNTHETIC_ADMISSION_ELIGIBLE",
             "request_id":request["request_id"],"request_digest":digest(request),"plan_digest":plan["plan_digest"],
             "revalidated_plan_digest":fresh["plan_digest"],"execution_approval_digest":approved_digest,
             "authority_digest":authority_digest,"ledger_id":authority["ledger_id"],"as_of":stamp(now()),
             "execution_authorized":False,"actual_target_execution_authorized":False,"actual_target_qualified":False,
             "official_support":False,"component_maturity":"L3","native_calls":0,"holds":list(HOLDS)}
        out["record_digest"]=digest(out)
        try: put(ledger/(request["request_id"]+".json"),out)
        except FileExistsError: raise AdmissionError("REQUEST_REPLAY") from None
        # If persistence consumed the remaining validity, burn the request and refuse.
        # The stored record is historical evidence even when the final guard refuses.
        check_final_validity(plan,context,approval,authority,now())
        return out
    except AdmissionError: raise
    except Exception: raise AdmissionError("ADMISSION_REFUSED") from None
