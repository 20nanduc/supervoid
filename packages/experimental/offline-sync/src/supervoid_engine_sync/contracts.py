"""Offline-only wire contract. No credential, execution or publication authority."""
from supervoid_engine_runtime_offline import canonical,parse,require,shape,uid,sha
from supervoid_engine_local.store import hash_bytes

SDK_SHA="31155c4e583c1fe07de1e22341f58e181d96a4f13a571b528cfc6aff3ec9e049"
MODE="OFFLINE_SYNC_SIMULATION"
MAX_BYTES=262144

def integer(value,minimum=1):
    require(type(value) is int and minimum<=value<=2**53-1,"INTEGER")

def exact(raw):
    require(type(raw) is bytes and 0<len(raw)<=MAX_BYTES,"MESSAGE_SIZE")
    d=parse(raw)
    require(canonical(d)==raw,"NONCANONICAL")
    return d

def packet(export):
    e=exact(export)
    return canonical({"schema_version":1,"mode":MODE,"sequence":1,"final":True,
                      "export_sha256":hash_bytes(export),"export":e})

def validate_packet(raw):
    p=exact(raw)
    shape(p,"schema_version mode sequence final export_sha256 export")
    require(type(p["schema_version"]) is int and p["schema_version"]==1 and p["mode"]==MODE
            and type(p["sequence"]) is int and p["sequence"]==1 and p["final"] is True,"COMPLETE_FINAL_ONLY")
    e=p["export"]
    shape(e,"schema_version mode project_id run_id config_sha256 scope_sha256 report_sha256 lifecycle_sha256 report lifecycle connectivity sync publication security_verdict execution_authorized")
    require(type(e["schema_version"]) is int and e["schema_version"]==1 and e["mode"]=="LOCAL_FIXTURE_EXPORT_ONLY"
            and e["security_verdict"] is None and e["execution_authorized"] is False
            and e["connectivity"]=="not-checked" and e["sync"]=="local-only" and e["publication"]=="not-published","EXPORT_MODE")
    uid(e["project_id"]);uid(e["run_id"])
    for k in ("config_sha256","scope_sha256","report_sha256","lifecycle_sha256"):sha(e[k])
    require(type(e["report"]) is dict and type(e["lifecycle"]) is dict,"EXPORT_BODY")
    require(e["report"].get("run_id")==e["run_id"],"RUN_CORRELATION")
    require(hash_bytes(canonical(e))==p["export_sha256"] and
            hash_bytes(canonical(e["report"]))==e["report_sha256"] and
            hash_bytes(canonical(e["lifecycle"]))==e["lifecycle_sha256"],"PAYLOAD_INTEGRITY")
    return e

def receipt(raw):
    e=validate_packet(raw)
    return canonical({"schema_version":1,"mode":MODE,"project_id":e["project_id"],
                      "run_id":e["run_id"],"packet_sha256":hash_bytes(raw),
                      "report_sha256":e["report_sha256"],"sequence":1,
                      "disposition":"simulated-durable-accept","publication":"not-published",
                      "execution_authorized":False,"security_verdict":None})

def enrollment(raw):
    d=exact(raw)
    shape(d,"schema_version mode credential_kind enrollment_id project_id config_sha256 sdk_sha256 generation valid_from valid_until")
    require(type(d["schema_version"]) is int and d["schema_version"]==1 and d["mode"]==MODE
            and d["credential_kind"]=="synthetic-machine-reference" and d["sdk_sha256"]==SDK_SHA,"ENROLLMENT_MODE")
    uid(d["enrollment_id"]);uid(d["project_id"]);sha(d["config_sha256"])
    for k in ("generation","valid_from","valid_until"):integer(d[k])
    require(d["valid_from"]<d["valid_until"],"VALIDITY")
    return d
