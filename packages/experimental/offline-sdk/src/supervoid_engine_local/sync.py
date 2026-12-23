"""Explicit synthetic fixture transfer. No target execution or native evidence."""
from hashlib import sha256
from http.client import HTTPConnection
from supervoid_engine_runtime_offline import canonical,parse,require,shape,uid,sha
from supervoid_engine_review_offline.cli import parse_scope
from supervoid_engine_review_offline.review import review_fixture
from .store import Workspace,validate_config

MODE="VERIFIED_SYNTHETIC_FIXTURE_V1"
MAX_PACKET=1024*1024
BLOBS=("config","scope","fixture","report","lifecycle")
PREFIX="/api/v1/verified-fixtures"

def digest(raw):return sha256(raw).hexdigest()

def packet(workspace,project,run,portal_project):
    uid(portal_project)
    with workspace._connect() as c:
        workspace._verified(c,project,run)
        cfg,=c.execute("SELECT config FROM project WHERE id=?",(project,)).fetchone()
        scope,fixture,report,lifecycle=c.execute(
            "SELECT scope,fixture,report,lifecycle FROM run WHERE project_id=? AND id=?",(project,run)).fetchone()
        d={"schema_version":1,"mode":MODE,"local_project_id":project,"portal_project_id":portal_project,
           "run_id":run,"security_verdict":None,"execution_authorized":False}
        for key,raw in zip(BLOBS,(cfg,scope,fixture,report,lifecycle)):
            d[key+"_hex"]=raw.hex();d[key+"_sha256"]=digest(raw)
        raw=canonical(d)
        require(len(raw)<=MAX_PACKET,"PACKET_SIZE")
        return raw

def verify_packet(raw):
    require(type(raw) is bytes and 0<len(raw)<=MAX_PACKET,"PACKET_SIZE")
    d=parse(raw)
    shape(d,"schema_version mode local_project_id portal_project_id run_id security_verdict execution_authorized "+
          " ".join(k+s for k in BLOBS for s in ("_hex","_sha256")))
    require(canonical(d)==raw and type(d["schema_version"]) is int and d["schema_version"]==1 and
            d["mode"]==MODE and d["security_verdict"] is None and d["execution_authorized"] is False,"PACKET_MODE")
    for k in ("local_project_id","portal_project_id","run_id"):uid(d[k])
    blobs={}
    for k in BLOBS:
        value=d[k+"_hex"];require(type(value) is str,"PACKET_HEX")
        b=bytes.fromhex(value)
        require(b.hex()==value and digest(b)==d[k+"_sha256"],"PACKET_PIN")
        blobs[k]=b
    cfg=validate_config(blobs["config"])
    require(cfg==blobs["config"],"CONFIG_CANONICAL")
    s=parse_scope(blobs["scope"],d["scope_sha256"])
    Workspace._scope_matches(parse(cfg),s)
    require(s.run_id==d["run_id"] and s.fixture_sha256==d["fixture_sha256"],"PACKET_SCOPE")
    result=review_fixture(blobs["fixture"],expected_scope=s,existing_report=blobs["report"])
    require(result.canonical_report==blobs["report"] and result.lifecycle_projection==blobs["lifecycle"],"PACKET_REPORT")
    return d,blobs

def receipt(d,pin):
    return {"mode":MODE,"portal_project_id":d["portal_project_id"],"local_project_id":d["local_project_id"],
            "run_id":d["run_id"],"packet_sha256":pin,"report_sha256":d["report_sha256"],
            "disposition":"verified-synthetic-fixture-stored","provenance":"recomputed-fixture-not-native-authenticity",
            "security_verdict":None,"execution_authorized":False,"publication":"not-published"}

def validate_port(port):
    require(type(port) is int and 1024<=port<=65535,"PORT")
    return port

def loopback_request(path,authorization,raw,*,portal_port):
    require(path in (PREFIX,PREFIX+"/enroll"),"PATH")
    c=HTTPConnection("127.0.0.1",validate_port(portal_port),timeout=15)
    try:
        c.request("POST",path,body=raw,headers={"Authorization":authorization,"Content-Type":"application/json"})
        r=c.getresponse()
        require(r.status in (200,201) and r.getheader("Content-Type","").split(";")[0]=="application/json","SYNC_REFUSED")
        b=r.read(16385);require(len(b)<=16384,"RESPONSE_SIZE")
        return r.status,parse(b)
    finally:c.close()

def sync_exchange(raw,human_token,request=None,*,portal_port=None):
    # No implicit destination. Validate before any credential is transmitted.
    if request is None:
        port=validate_port(portal_port)
        def request(path,authorization,body):
            return loopback_request(path,authorization,body,portal_port=port)
    d,_=verify_packet(raw);pin=digest(raw)
    enrollment={k:d[k] for k in ("portal_project_id","local_project_id","run_id")}
    enrollment["packet_sha256"]=pin
    status,g=request(PREFIX+"/enroll","Bearer "+human_token,canonical(enrollment))
    require(status==201,"ENROLLMENT_REFUSED")
    shape(g,"credential_id secret expires_at")
    uid(g["credential_id"]);sha(g["secret"])
    require(type(g["expires_at"]) is int,"EXPIRY")
    status,r=request(PREFIX,"AtlasMachine "+g["credential_id"]+"."+g["secret"],raw)
    require(status in (200,201) and r==receipt(d,pin),"RECEIPT_MISMATCH")
    return r
