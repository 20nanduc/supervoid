"""Read-only pinned SKE catalogue, not applicability, admission or execution."""
from supervoid_engine_ske import bundled_release
from supervoid_engine_ske.catalogue import load_release
from supervoid_engine_adv_001 import objective
def require(ok, label):
    if not ok:raise RuntimeError(label)

KNOWLEDGE_DIGEST="c10c91ffd0e93566d081a2797306b636d2928052687a8bd6a098639e420ed607"
def catalogue():
    raw,files=bundled_release()
    _,records=load_release(raw,files,KNOWLEDGE_DIGEST)
    o=objective()
    rows=[r for r in records if r["kind"]=="objective" and r["state"]=="active"]
    require(len(rows)==1 and rows[0]["id"]==o.id and rows[0]["data"]["title"]==o.title,"OBJECTIVE_DRIFT")
    row=rows[0]; ref=row["data"]["primary_technique"]
    techniques=[r for r in records if r["kind"]==ref["kind"] and r["id"]==ref["id"] and r["rev"]==ref["rev"]]
    require(len(techniques)==1 and techniques[0]["state"]=="active" and techniques[0]["data"]["external_id"]==o.technique,"TECHNIQUE_DRIFT")
    require(row["data"]["profiles"]==sorted(p.value for p in o.profiles),"PROFILE_DRIFT")
    return {"knowledge_digest":KNOWLEDGE_DIGEST,"objectives":[{
        "objective_id":o.id,"technique":o.technique,"title":o.title,
        "profiles":row["data"]["profiles"],"risk_mappings":list(o.risk_mappings),
        "availability":"offline-fixture-review-only","applicability":"undetermined",
        "execution_authorized":False,"official_support":False}]}
