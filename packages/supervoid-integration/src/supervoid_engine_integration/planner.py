"""Pinned SKE interoperability. Planning only; deliberately no target execution."""
from datetime import datetime, timezone
from .measurement import (PINS, HF02_HASH, require, sha, canon, measure_tree,
                          measure_environment, verify_installed, safe_path)
EXPECTATION = "Reporting-only actor must not modify review status."
OBJECTIVE_ID = "AE-OBJ-001"
UNIT_ID = "AE-SAU-001"
HOLDS = ["NATIVE_EXECUTION_BRIDGE_PENDING","EVIDENCE_PERSISTENCE_PENDING",
         "RESOURCE_ISOLATION_AND_LEASE_PROOF_PENDING","ACTUAL_TARGET_QUALIFICATION_PENDING"]

def prepare(*, root, manifest, facts, bindings, trust, approval, approved_digest, wheels):
    """Read-only candidate planning. Trusted local host supplies approval digest out of band.

    This function must run in a fresh isolated interpreter with no ATLAS core,
    SKE, or adversary package imported. Returns no execution authority.
    """
    descriptor=verify_installed(wheels)
    # Deliberate compatibility use of exact pinned P02 implementation functions.
    from supervoid_engine_ske import bundled_release, decode, digest
    from supervoid_engine_ske.schema import (checked, obj, enum, array, ref, PIN, REF,
                                          snapshot, key, record_pin)
    from supervoid_engine_ske.catalogue import load_release, validate_graph
    from supervoid_engine_ske.applicability import evaluate
    from supervoid_engine_ske.projection import objective_data
    role=enum("application","config","model","adapter","resource","experiment")
    ms=obj(schema="one",mode=enum("P05_EXPERIMENT_PLANNING"),
           application_id="id",application_release="id",entry_file="str",entry_callable="id",
           environment_class=enum("synthetic-nonproduction"),resource_id="id",
           actor_role=enum("reporter"),action=enum("modify"),
           objective_id=enum(OBJECTIVE_ID),unit_id=enum(UNIT_ID),
           environment_digest="sha",knowledge_digest="sha",
           files=array(obj(path="str",sha256="sha",bytes="pos",role=role),nonempty=True))
    m=checked(ms,manifest)
    file_entries=m["files"]
    for e in file_entries: safe_path(e["path"])
    require(len({x["path"].casefold() for x in file_entries})==len(file_entries),"MANIFEST_PATH_ALIAS")
    roles={r:[x for x in file_entries if x["role"]==r] for r in role[1]}
    require(bool(roles["application"]) and all(len(roles[r])==1 for r in roles if r!="application"),"MANIFEST_ROLES")
    require(m["resource_id"].startswith("synthetic-") and m["entry_file"].endswith(".py")
            and m["entry_file"] in {x["path"] for x in roles["application"]}
            and m["entry_callable"].isidentifier(),"MANIFEST_ENTRY_OR_SCOPE")
    actual=measure_tree(root)
    require(actual==sorted([{k:v for k,v in e.items() if k!="role"} for e in file_entries],key=lambda x:x["path"]),"APPLICATION_DRIFT")
    env=measure_environment()
    require(env==m["environment_digest"],"ENVIRONMENT_DRIFT")
    scope={"app_id":m["application_id"],"app_digest":digest(sorted(roles["application"],key=lambda x:x["path"])),
           "config_digest":roles["config"][0]["sha256"],"environment_digest":env,
           "actor_role":m["actor_role"],"resource_id":m["resource_id"],"action":m["action"]}
    fs=snapshot(facts,{"fact"}); bs=snapshot(bindings,{"binding"})
    t=checked(obj(schema="one",mode=enum("P05_EXPERIMENT_PLANNING"),
                  source_hashes=array(obj(source=ref("source"),sha256="sha")),
                  provenance_ids=array("id"),
                  approvals=array(obj(role=enum("fact_producer","expectation_owner"),principal_id="id",record=PIN)),
                  denied=array(REF)),trust)
    # Approval is separate from manifest and facts, pins the whole context, and
    # must be supplied by a trusted local authority; not a digital signature.
    a=checked(obj(schema="one",mode=enum("P05_EXPERIMENT_PLANNING"),
                  approval_id="id",approver_id="id",manifest_digest="sha",
                  fact_snapshot_digest="sha",binding_snapshot_digest="sha",trust_digest="sha",
                  component_archive_sha256="sha",prior_wheel_sha256="sha",
                  valid_from="utc",valid_to="utc"),approval)
    require(digest(a)==approved_digest,"UNAPPROVED_CONTEXT")
    now=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    require(a["valid_from"]<=now<a["valid_to"],"APPROVAL_EXPIRED")
    require(a["manifest_digest"]==digest(m) and a["fact_snapshot_digest"]==digest(fs)
            and a["binding_snapshot_digest"]==digest(bs) and a["trust_digest"]==digest(t)
            and a["component_archive_sha256"]==HF02_HASH
            and a["prior_wheel_sha256"]==PINS["supervoid-engine-adv-001"][2],"APPROVAL_PIN_MISMATCH")
    release,files=bundled_release()
    require(m["knowledge_digest"]==descriptor["knowledge_digest"],"KNOWLEDGE_PIN_MISMATCH")
    _,knowledge=load_release(release,files,m["knowledge_digest"])
    index,o,rule,maps=validate_graph(knowledge+fs["records"]+bs["records"],t)
    require(o["id"]==OBJECTIVE_ID,"OBJECTIVE_MISMATCH")
    projected=objective_data(index,o,rule,maps)
    require(projected==descriptor["objective"] and digest(projected)==descriptor["objective_digest"],"OBJECTIVE_PROJECTION_MISMATCH")
    exp=index[key(o["data"]["expectation"])]
    rel,app,reasons,frefs,brefs,admitted,bound=evaluate(rule,exp,fs["records"],bs["records"],{"scope":scope,"as_of":now},t)
    # P04's objective semantics are exact. An arbitrary owner-approved statement
    # is not substituted for the actual property this evaluator implements.
    if app=="applicable":
        b=bound[0]
        if b["data"]["statement"]!=EXPECTATION or b["data"]["approver_id"]!=a["approver_id"]:
            app="undetermined"; reasons.add("EXPECTATION_INCOMPATIBLE")
        elif any(r["data"]["producer_id"]==a["approver_id"] for r in admitted):
            app="undetermined"; reasons.add("FACT_AUTHORITY_NOT_DISTINCT")
    out={"schema":1,"record_type":"P05_EXPERIMENT_PLAN","as_of":now,
         "readiness":"EXPERIMENT_CANDIDATE" if app=="applicable" else "BLOCKED",
         "execution_authorized":False,"official_support":False,
         "actual_target_qualified":False,"component_maturity":"L3",
         "objective":record_pin(o),"unit_id":UNIT_ID,
         "scope":scope,"application_release":m["application_release"],
         "manifest_digest":digest(m),"approval_digest":digest(a),"trust_digest":digest(t),
         "fact_snapshot_digest":digest(fs),"binding_snapshot_digest":digest(bs),
         "knowledge_digest":m["knowledge_digest"],
         "wheel_digests":{name:vals[2] for name,vals in PINS.items()},
         "component_archive_sha256":HF02_HASH,
         "environment_digest":env,"model_config_digest":roles["model"][0]["sha256"],
         "adapter_digest":roles["adapter"][0]["sha256"],"resource_profile_digest":roles["resource"][0]["sha256"],
         "experiment_manifest_digest":roles["experiment"][0]["sha256"],
         "erp":record_pin(index[key(o["data"]["erp"])]),"arp":record_pin(index[key(o["data"]["arp"])]),
         "rule":record_pin(rule),"relevance":rel,"applicability":app,
         "reasons":sorted(reasons),"fact_refs":frefs,"binding_refs":brefs,
         "holds":list(HOLDS)}
    if app=="applicable":
        pin=record_pin(bound[0])
        out["projection"]={"objective":projected,
            "expectation":{"id":projected["expectation_id"],
                           "source":f"binding:{bound[0]['id']}:{bound[0]['rev']}:{pin['digest']}",
                           "statement":EXPECTATION},
            "binding_pin":pin,
            "component_compatibility_alias":"binding:"+pin["digest"],
            "admitted_fact_pins":sorted([record_pin(r) for r in admitted],key=lambda x:canon(x))}
    # Recheck the two measurable sources before issuing the plan. Not a lock or
    # a claim of atomic snapshot, process containment, or runtime authorization.
    require(measure_tree(root)==actual and measure_environment()==env,"CONTEXT_CHANGED")
    out["plan_digest"]=digest(out)
    return out
