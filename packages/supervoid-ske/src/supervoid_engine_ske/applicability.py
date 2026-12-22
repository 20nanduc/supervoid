"""Descriptive facts are distinct from authorized expectations."""
from .schema import key, record_pin
from .codec import setlike

def approved(r, trust, role, principal=None):
    if r["state"]!="active" or key(r) in {key(x) for x in trust["denied"]}: return False
    return any(a["role"]==role and a["record"]==record_pin(r) and
               (principal is None or a["principal_id"]==principal) for a in trust["approvals"])

def in_time(d, as_of):
    return d["valid_from"]<=as_of<d["valid_to"]

def evaluate(rule, expectation, facts, bindings, request, trust):
    reasons=set(); fact_refs=[]; binding_refs=[]; admitted=[]; bs=[]
    conflict=False; absent=False; unknown=False
    for cap in rule["data"]["required_capabilities"]:
        states=set()
        for r in facts:
            d=r["data"]
            if d["capability"]!=cap: continue
            fact_refs.append(record_pin(r))
            if d["scope"]!=request["scope"] or not approved(r,trust,"fact_producer",d["producer_id"]):
                reasons.add("FACT_UNTRUSTED"); continue
            if not in_time(d,request["as_of"]) or d["observed_at"]>request["as_of"]:
                reasons.add("FACT_STALE"); continue
            if d["provenance_type"]=="inferred":
                reasons.add("FACT_INFERRED_ONLY"); continue
            if d["state"]=="unknown" or (d["state"]=="absent" and not d["complete"]): continue
            states.add(d["state"])
            if d["state"]=="present": admitted.append(r)
        if states=={"present","absent"}:
            conflict=True; reasons.add("FACT_CONFLICT")
        elif states=={"absent"}:
            absent=True; reasons.add("CAPABILITY_ABSENT")
        elif not states:
            unknown=True; reasons.add("CAPABILITY_UNKNOWN")
    relevance="conflicting" if conflict else "not_relevant" if absent else "undetermined" if unknown else "relevant"
    for r in bindings:
        d=r["data"]
        if d["expectation"]!=rule["data"]["expectation"]: continue
        binding_refs.append(record_pin(r))
        if d["scope"]!=request["scope"] or d["scope"]["actor_role"]!=expectation["data"]["subject_role"] or d["scope"]["action"]!=expectation["data"]["action"]:
            reasons.add("EXPECTATION_SCOPE_MISMATCH"); continue
        if not approved(r,trust,"expectation_owner",d["approver_id"]):
            reasons.add("EXPECTATION_UNAPPROVED"); continue
        if not in_time(d,request["as_of"]):
            reasons.add("EXPECTATION_EXPIRED"); continue
        bs.append(r)
    # Multiple indistinguishable approved bindings still have ambiguous authority
    # for projection. Hold rather than substitute a chosen approver.
    if len(bs)>1:
        conflict=True; reasons.add("EXPECTATION_CONFLICT")
    bound=[r for r in bs if r["data"]["disposition"]=="approved"]
    excluded=any(r["data"]["disposition"]=="excluded" for r in bs)
    if excluded: reasons.add("SCOPE_EXCLUDED")
    if not bound: reasons.add("EXPECTATION_MISSING")
    applicability="conflicting" if conflict else "not_applicable" if absent or excluded else "undetermined" if unknown or not bound else "applicable"
    if applicability=="applicable": reasons.add("REQUIREMENTS_ESTABLISHED")
    return relevance,applicability,reasons,setlike(fact_refs),setlike(binding_refs),admitted,bound
