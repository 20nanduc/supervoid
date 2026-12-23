"""Strict synthetic report-summary synchronization, separate from actual evidence."""
from dataclasses import dataclass
from hashlib import sha256
from hmac import compare_digest
import json,re,time
from typing import Protocol
from .projects import uuid4_text, HumanPrincipal, Invalid, Missing, Conflict

MODE="SYNTHETIC_REPORT_SYNC_V1"
MAX_BODY=8192
SDK_SHA="31155c4e583c1fe07de1e22341f58e181d96a4f13a571b528cfc6aff3ec9e049"
HEX=re.compile(r"[0-9a-f]{64}\Z")
class Denied(Exception): pass
class Unavailable(Exception): pass

def digest(raw): return sha256(raw).hexdigest()
def canonical(data):
    return json.dumps(data,sort_keys=True,separators=(",",":"),ensure_ascii=True,allow_nan=False).encode("ascii")
def pin(value):
    if type(value) is not str or HEX.fullmatch(value) is None: raise Invalid("invalid digest")
    return value
def require(ok):
    if not ok: raise Invalid("invalid summary")
def unique(pairs):
    result={}
    for k,v in pairs:
        require(k not in result);result[k]=v
    return result
def bad_constant(_): raise Invalid("nonfinite")

def parse_summary(raw):
    require(type(raw) is bytes and 0<len(raw)<=MAX_BODY)
    try:
        d=json.loads(raw.decode("utf-8"),object_pairs_hook=unique,parse_constant=bad_constant)
        require(type(d) is dict and set(d)=={
            "schema_version","mode","project_id","run_id","config_sha256","scope_sha256",
            "report_sha256","lifecycle_sha256","sdk_sha256","execution","fixture_verdict",
            "recovery","security_verdict","execution_authorized","publication","sequence","final"})
        require(canonical(d)==raw)
        require(type(d["schema_version"]) is int and d["schema_version"]==1 and d["mode"]==MODE)
        require(type(d["sequence"]) is int and d["sequence"]==1 and d["final"] is True)
        require(d["security_verdict"] is None and d["execution_authorized"] is False
                and d["publication"]=="not-published" and d["sdk_sha256"]==SDK_SHA)
        uuid4_text(d["project_id"]);uuid4_text(d["run_id"])
        for k in ("config_sha256","scope_sha256","report_sha256","lifecycle_sha256"):pin(d[k])
        require(d["fixture_verdict"] in ("PASS","FAIL","INCONCLUSIVE"))
        require((d["execution"],d["recovery"]) in (("complete","verified"),("incomplete","quarantined")))
        return d
    except (ValueError,TypeError,UnicodeError,RecursionError):
        raise Invalid("invalid summary") from None

@dataclass(frozen=True,slots=True)
class MachineGrant:
    credential_id:str
    organization_id:str
    project_id:str
    enrollment_id:str
    generation:int
    secret_digest:str
    config_sha256:str
    scope_sha256:str
    sdk_sha256:str
    valid_from:int
    valid_until:int
    enabled:bool=True
    def __post_init__(self):
        for v in (self.credential_id,self.organization_id,self.project_id,self.enrollment_id):uuid4_text(v)
        for v in (self.secret_digest,self.config_sha256,self.scope_sha256,self.sdk_sha256):pin(v)
        require(self.sdk_sha256==SDK_SHA and type(self.generation) is int and 0<self.generation<2**53
                and type(self.valid_from) is int and type(self.valid_until) is int
                and 0<self.valid_from<self.valid_until<2**53 and type(self.enabled) is bool)

class MachineAccess:
    """Per-request trusted directory. No credential minting; distinct auth scheme."""
    def __init__(self,lookup,clock=time.time):
        require(callable(lookup) and callable(clock))
        self._lookup,self._clock=lookup,clock
    def authenticate(self,headers):
        try:
            require(type(headers) is list and len(headers)==1 and type(headers[0]) is str and len(headers[0])<=128)
            scheme,token=headers[0].split(" ",1)
            require(scheme.lower()=="atlasmachine")
            cid,secret=token.split(".")
            uuid4_text(cid);pin(secret)
        except (ValueError,TypeError):
            raise Denied() from None
        try:
            g=self._lookup(cid);now=int(self._clock())
        except Exception:
            raise Unavailable() from None
        if g is None: raise Denied()
        if type(g) is not MachineGrant or g.credential_id!=cid: raise Unavailable()
        if not g.enabled or not g.valid_from<=now<g.valid_until or not compare_digest(g.secret_digest,digest(secret.encode("ascii"))):
            raise Denied()
        return g

@dataclass(frozen=True,slots=True)
class Accepted:
    raw:bytes
    sha256:str
    def summary(self):
        try:d=parse_summary(self.raw)
        except Invalid:raise Unavailable() from None
        if digest(self.raw)!=self.sha256: raise Unavailable()
        return d
    def receipt(self):
        d=self.summary()
        return {"schema_version":1,"mode":MODE,"project_id":d["project_id"],"run_id":d["run_id"],
                "summary_sha256":self.sha256,"report_sha256":d["report_sha256"],
                "disposition":"synthetic-summary-stored","publication":"not-published",
                "security_verdict":None,"execution_authorized":False,
                "provenance":"unverified-fixture-reference"}

class Repository(Protocol):
    def accept(self,grant:MachineGrant,record:Accepted)->tuple[Accepted,bool]:...
    def get(self,principal:HumanPrincipal,project_id:str,run_id:str)->Accepted|None:...

class Reports:
    def __init__(self,repository:Repository):
        self._repo=repository
    def accept(self,g,raw):
        require(type(g) is MachineGrant)
        d=parse_summary(raw)
        if (d["project_id"],d["config_sha256"],d["scope_sha256"],d["sdk_sha256"])!=(g.project_id,g.config_sha256,g.scope_sha256,g.sdk_sha256):
            raise Missing("report not found")
        record=Accepted(raw,digest(raw))
        # Repository must check project/org and commit report+audit atomically.
        stored,created=self._repo.accept(g,record)
        if type(stored) is not Accepted or type(created) is not bool or stored!=record:
            raise Unavailable()
        return stored.receipt(),created
    def get(self,p,project,run):
        require(type(p) is HumanPrincipal)
        uuid4_text(project);uuid4_text(run)
        record=self._repo.get(p,project,run)
        if record is None: raise Missing("report not found")
        if type(record) is not Accepted: raise Unavailable()
        d=record.summary()
        if d["project_id"]!=project or d["run_id"]!=run: raise Unavailable()
        return {"summary":d,"receipt":record.receipt()}
