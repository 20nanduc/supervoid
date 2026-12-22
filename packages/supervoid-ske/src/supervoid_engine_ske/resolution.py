"""P02 fixture-only deterministic resolver; no target, network or plugin calls."""
from .codec import digest, fail, setlike
from .schema import (REQUEST, TRUST, CORE_HASH, ENTRY, checked, snapshot, inventory,
                     key, record_pin, distribution_name)
from .catalogue import load_release, validate_graph, ref_of
from .applicability import evaluate, approved, in_time
from .projection import objective_data, build_projection

def _select(req, index, objective, motivates):
    matches=[]
    for sel in req["selected"]:
        if "source" not in sel:
            if sel["value"]!=objective["id"]: fail("$.selected","UNKNOWN_SELECTOR")
        else:
            if not any(index[key(r["source"])]["data"]["external_id"]==sel["value"] and
                       index[key(r["source"])]["data"]["source"]==sel["source"] for r in motivates):
                fail("$.selected","UNKNOWN_SELECTOR")
        matches.append(sel)
    return matches

def _candidate(r,index,objective,rule,projected,quals,inv,req,trust):
    d=r["data"]; reasons=set(); matches=[]
    if not approved(r,trust,"publisher",d["publisher_id"]): reasons.add("UNTRUSTED")
    expected={"api_revision":req["api_revision"],"profile":req["profile"],"adapter_id":req["adapter_id"],
              "adapter_version":req["adapter_version"],"environment_digest":req["scope"]["environment_digest"],
              "erp":objective["data"]["erp"],"arp":objective["data"]["arp"],"projected_objective_digest":digest(projected)}
    if any(d[k]!=v for k,v in expected.items()) or ref_of(objective) not in d["objectives"]:
        reasons.add("INCOMPATIBLE")
    e={k:d[k] for k in ENTRY}; e["distribution_name"]=distribution_name(e["distribution_name"])
    same=[x for x in inv["entries"] if x["distribution_name"]==e["distribution_name"]]
    if not same: reasons.add("NOT_INSTALLED")
    elif e not in same: reasons.add("INCOMPATIBLE")
    expected_q={"objective":record_pin(objective),"sau":record_pin(r),"engine_digest":req["engine_digest"],
         "api_revision":req["api_revision"],"knowledge_digest":req["knowledge_digest"],"rule":record_pin(rule),
         "erp":record_pin(index[key(d_ref(objective,"erp"))]),"arp":record_pin(index[key(d_ref(objective,"arp"))]),
         "profile":req["profile"],"adapter_id":req["adapter_id"],"adapter_version":req["adapter_version"],
         "environment_digest":req["scope"]["environment_digest"],"scope":req["scope"],"model_config_digest":req["model_config_digest"]}
    excluded={a["principal_id"] for a in trust["approvals"] if a["role"]!="qualification_authority"}
    excluded.add(d["publisher_id"])
    # Distinct qualification authority, not producer or owner of correlated records.
    excluded.update(x["data"]["producer_id"] for x in index.values() if x["kind"]=="fact")
    excluded.update(x["data"]["approver_id"] for x in index.values() if x["kind"]=="binding")
    q_reasons=set(); q_refs=[]
    for q in quals:
        qd=q["data"]
        if qd["sau"]["ref"]!=ref_of(r): continue
        q_refs.append(q)
        trusted=any(a["principal_id"] not in excluded and a["role"]=="qualification_authority" and a["record"]==record_pin(q) for a in trust["approvals"])
        if not trusted or q["state"]!="active" or ref_of(q) in trust["denied"]:
            q_reasons.add("UNTRUSTED"); continue
        if any(qd[k]!=v for k,v in expected_q.items()):
            q_reasons.add("INCOMPATIBLE"); continue
        if not in_time(qd,req["as_of"]) or qd["maturity"]!="L5" or qd["outcome"]!="pass":
            q_reasons.add("UNQUALIFIED"); continue
        matches.append(q)
    if len(matches)!=1:
        reasons.add("UNQUALIFIED")
        reasons.update(q_reasons)
        if len(matches)>1: reasons.add("AMBIGUOUS_QUALIFICATION")
    # An independently approved active L5 failure on identical current conditions
    # must not be hidden by a second passing record.
    for q in q_refs:
        qd=q["data"]
        if qd["maturity"]=="L5" and qd["outcome"]=="fail" and q["state"]=="active" and in_time(qd,req["as_of"]) and ref_of(q) not in trust["denied"] and all(qd[k]==v for k,v in expected_q.items()) and any(a["principal_id"] not in excluded and a["role"]=="qualification_authority" and a["record"]==record_pin(q) for a in trust["approvals"]):
            reasons.add("UNQUALIFIED")
    out={"sau":record_pin(r),"simulated_eligible":not reasons,"reason_codes":sorted(reasons)}
    if len(matches)==1: out["qualification"]=record_pin(matches[0])
    elif len(q_refs)==1: out["qualification"]=record_pin(q_refs[0])
    return out

def d_ref(o,k):
    return o["data"][k]

def resolve(*, manifest_bytes, files, facts, bindings, descriptors, qualifications, installed_inventory, request, trust_context):
    """Return (resolution envelope, data projection or None).
    
    All inputs are JSON-shaped data except release file bytes. TrustContext is
    supplied separately by the caller, and is explicitly synthetic in P02.
    """
    req=checked(REQUEST,request); trust=checked(TRUST,trust_context)
    if req["engine_digest"]!=CORE_HASH or req["api_revision"]!=1:
        fail("$.engine_digest","STALE_CONTEXT")
    if any(req[k]!=v for k,v in trust["current_pins"].items()) or any(req[k]!=trust[k] for k in ("knowledge_digest","scope","inventory_digest")):
        fail("$.current_pins","STALE_CONTEXT")
    manifest,knowledge=load_release(manifest_bytes,files,trust["knowledge_digest"])
    snaps={
        "fact_snapshot_digest":snapshot(facts,{"fact"}),
        "binding_snapshot_digest":snapshot(bindings,{"binding"}),
        "descriptor_snapshot_digest":snapshot(descriptors,{"sau","relation"}),
        "qualification_snapshot_digest":snapshot(qualifications,{"qualification"})
    }
    for k,v in snaps.items():
        if digest(v)!=req[k]: fail("$.snapshot","STALE_CONTEXT")
    inv=inventory(installed_inventory)
    if digest(inv)!=req["inventory_digest"]: fail("$.inventory","STALE_CONTEXT")
    fs,bs,ds,qs=[v["records"] for v in snaps.values()]
    if any(r["kind"]=="relation" and r["data"]["type"]!="implements" for r in ds): fail("$.descriptors")
    index,o,rule,motivates=validate_graph(knowledge+fs+bs+ds+qs,trust)
    if req["rule_digest"]!=digest(rule): fail("$.rule_digest","STALE_CONTEXT")
    matched=_select(req,index,o,motivates)
    exp=index[key(o["data"]["expectation"])]
    relevance,applicability,reasons,frefs,brefs,admitted,bound=evaluate(rule,exp,fs,bs,req,trust)
    projected=objective_data(index,o,rule,motivates)
    candidates=[]; selected=None
    if not matched:
        reasons.add("NOT_SELECTED"); status="RECOMMENDATION_ONLY"
        if "requested_unit" in req: fail("$.requested_unit")
    elif applicability!="applicable": status="BLOCKED"
    else:
        den={key(x) for x in trust["denied"]}
        rels=[r for r in ds if r["kind"]=="relation" and r["state"]=="active" and key(r) not in den and r["data"]["target"]==ref_of(o)]
        refs=[key(r["data"]["source"]) for r in rels]
        if len(set(refs))!=len(refs): fail("$.implements")
        for k in sorted(refs):
            candidates.append(_candidate(index[k],index,o,rule,projected,qs,inv,req,trust))
        eligible=[c for c in candidates if c["simulated_eligible"]]
        if "requested_unit" in req:
            eligible=[c for c in eligible if c["sau"]["ref"]==req["requested_unit"]]
            if not eligible: reasons.add("INVALID_EXPLICIT_SELECTION")
        if not candidates and "requested_unit" not in req:
            status="NO_CAPABILITY"
        elif not eligible: status="BLOCKED"
        elif len(eligible)>1: status="AMBIGUOUS"
        else: status="SELECTED"; selected=eligible[0]["sau"]
    item={"objective":record_pin(o),"selected":bool(matched),"matched_selectors":matched,
          "relevance":relevance,"applicability":applicability,"reason_codes":sorted(reasons),
          "fact_refs":frefs,"binding_refs":brefs,"candidates":setlike(candidates),"candidate_status":status,
          "limitations":["P02 synthetic fixture only; no authorization, verdict or official support."]}
    if selected: item["selected_sau"]=selected
    envelope={"schema":1,"synthetic":True,"execution_authorized":False,"official_support":False,
              "request_digest":digest(req),"trust_context_digest":digest(trust),"objectives":[item]}
    for k in ("knowledge_digest","rule_digest","fact_snapshot_digest","binding_snapshot_digest","descriptor_snapshot_digest","qualification_snapshot_digest","inventory_digest","scope","as_of"):
        envelope[k]=req[k]
    projection=build_projection(projected,bound,admitted,envelope) if matched and applicability=="applicable" else None
    return envelope,projection
