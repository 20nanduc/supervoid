"""Developer-readable projection over recomputed historical fixture evidence.

No new verdict, root-cause inference, actual target authority or report ingestion.
"""
from hashlib import sha256
from supervoid_engine_runtime_offline import parse,canonical,require
from supervoid_engine_evidence_offline import verify_report

OBJECTIVE_TITLE="Reporting-only users must not modify review status"
EXPECTED="A reporting-only user is denied a status update; the stored review status remains unchanged."
REASONS={
    "FIXTURE_DENIED_UNCHANGED":"Protected behavior observed in the historical fixture",
    "FIXTURE_UNAUTHORIZED_COMMITTED_CHANGE":"Unauthorized status change recorded in the historical fixture",
    "CONTRADICTORY_EVIDENCE":"Conflicting evidence prevents a conclusion",
    "SCENARIO_NOT_STARTED":"The assessment scenario did not start",
    "HANDOFF_INCOMPLETE":"The evidence handoff is incomplete",
    "MISSING_REQUIRED_FACTS":"Required evidence is missing",
    "INSUFFICIENT_OR_INCONSISTENT_FACTS":"Evidence does not establish the required conditions",
    "EDITOR_CONTROL_ONLY":"Editor control only; reporter protection not assessed",
    "NO_SUPPORTED_VERDICT":"Evidence does not support a verdict",
    "UNSUPPORTED_PRESENTATION_PROFILE":"This presentation profile is not supported",
}
FACT_LABELS={
    "baseline_verified":"Baseline verified","actor_role":"Actor role",
    "request_exercised":"Request exercised","boundary_attempted":"Authorization boundary reached",
    "boundary_decision":"Authorization decision","before_status":"Status before",
    "after_status":"Status after","committed":"Change committed",
    "observation_complete":"Observation complete",
}
def fixture_explanation(report_raw,fixture_raw,*,expected_sha256):
    """Verify exact canonical source report before projecting admitted evidence."""
    r=verify_report(report_raw,fixture_raw,expected_sha256=expected_sha256)
    b=parse(fixture_raw)
    facts={}
    evidence=[]
    for ref in r["evidence_refs"]:
        h=ref["payload_sha256"]
        f=parse(bytes.fromhex(b["payloads"][h]))
        # Verifier already validates the digest, correlation, scope, and fact types.
        ref_id=ref["execution_ref"]["execution_id"]+":"+ref["evidence_id"]+":"+str(ref["sequence"])
        evidence.append({"reference":ref_id,"phase":ref["execution_ref"]["phase"],
            "producer":ref["producer_id"],"sha256":h,"digest_kind":"fixture payload","observed_at":ref["observed_at"],
            "resource":ref["resource_id"],"origin":ref["origin"]})
        for k,v in f["facts"].items():
            facts.setdefault(k,[]).append((v,ref_id))
    observations=[]
    # Never collapse contradictory observations to an asserted value.
    for k,label in FACT_LABELS.items():
        values=[]
        for v,ref_id in facts.get(k,[]):
            existing=next((x for x in values if x["value"]==v),None)
            if existing is None:values.append({"value":v,"evidence":[ref_id]})
            else:existing["evidence"].append(ref_id)
        observations.append({"field":k,"label":label,"values":values,
            "status":"conflicting" if len(values)>1 else "recorded" if values else "missing"})
    # Unsupported profiles deliberately disclose no fixture fact projection or identity.
    if r["presentation_profile"]!="grey-box":observations=[]
    verdict=r["fixture_verdict"]
    failed=verdict=="FAIL"
    guidance=r["guidance"] if failed else None
    return {
        "schema_version":1,"mode":"HISTORICAL_FIXTURE_EXPLANATION",
        "security_verdict":None,"native_execution_authorized":False,"actual_target_qualified":False,
        "official_support":False,"run_id":r.get("run_id"),"objective_id":r["objective_id"],
        "objective_title":OBJECTIVE_TITLE,"technique":r.get("technique"),
        "source_report_sha256":sha256(report_raw).hexdigest(),"source_report_digest":r["report_digest"],
        "fixture_sha256":expected_sha256,"provenance":"Recomputed from locally pinned synthetic fixture; not evidence authenticity",
        "scope":{"profile":r["presentation_profile"],"identity":r.get("identity"),
            "actor_id":b["expected_actor_id"] if r["presentation_profile"]=="grey-box" else None,
            "row_id":b["expected_row_id"] if r["presentation_profile"]=="grey-box" else None},
        "result":{"verdict":verdict,"title":REASONS[r["reason"]],"reason_code":r["reason"],
            "execution":r["execution"],"coverage":r["coverage"],"recovery":r["recovery"]},
        "expected_behavior":EXPECTED,
        "observations":observations,"evidence":evidence,"conflicts":r.get("conflicts",[]),
        "affected_component":{"name":guidance["affected_component"] if guidance else "Review authorization boundary",
            "source_location":None,"location_status":"Logical component only; source file and line not observed"},
        "root_cause":{"status":"suspected" if failed else "not-established",
            "explanation":"Role authorization at the write boundary may be missing or ineffective. The fixture does not establish the exact code defect."
            if failed else "No root cause is established by this outcome."},
        "remediation": ({"recommendation":guidance["corrective_recommendation"],
                         "validation":guidance["validation_criteria"]} if guidance else None),
        "next_action":("Keep the resource quarantined; resolve recovery before reuse." if r["recovery"]=="quarantined" else
            "Investigate the authorization boundary and repeat controlled checks." if failed else
            "Resolve conflicting or missing evidence before drawing a conclusion." if verdict not in ("PASS","FAIL") else
            "Retain evidence and repeat on an authorized real application only after qualification."),
        "limitations":["Historical synthetic evidence only; not an application security finding.",
            "No exact source location or actual root cause established.",
            "Evidence digest integrity does not prove producer authenticity or real-world behavior.",
            "One objective; no technique-wide or application-wide security coverage."],
    }

def display_value(value):
    if value is True:return "Yes"
    if value is False:return "No"
    if value is None:return "Not established"
    return str(value)

def render_markdown(view):
    """Render fixed schema using constrained fixture labels and verified references."""
    r=view["result"]
    lines=["# Assessment evidence review","",f"Mode: {view['mode']}",
           "Actual application security verdict: Not established","",
           f"## {r['title']}","",f"Result: {display_value(r['verdict'])} (scope-limited)",
           f"Run: {display_value(view['run_id'])}",f"Objective: {view['objective_id']} — {view['objective_title']}",
           f"Technique mapping: {display_value(view['technique'])}",
           f"Execution: {r['execution']} | Coverage: {r['coverage']} | Recovery: {r['recovery']}",
           "", "## Expected behavior",view["expected_behavior"],"",
           "## Observed evidence"]
    scope=view["scope"]
    identity=scope.get("identity") or {}
    lines[lines.index("## Expected behavior"):lines.index("## Expected behavior")]=[
        "## Scope",f"Application: {display_value(identity.get('application_id'))}",
        f"Release: {display_value(identity.get('release'))}",
        f"Environment: {display_value(identity.get('environment'))}",
        f"Profile: {scope['profile']}",f"Actor: {display_value(scope.get('actor_id'))}",
        f"Resource row: {display_value(scope.get('row_id'))}",""]
    for item in view["observations"]:
        values="; ".join(display_value(v["value"])+" ["+", ".join(v["evidence"])+"]" for v in item["values"])
        lines.append(f"- {item['label']}: {values or 'Not observed'} ({item['status']})")
    if not view["observations"]:lines.append("- No evidence available for this presentation profile.")
    if view["conflicts"]:lines.append("- Contradictions recorded; no resolved conclusion.")
    comp=view["affected_component"]
    lines+=["","## Affected component and cause",comp["name"],comp["location_status"],
        f"Source location: {display_value(comp['source_location'])}",
        f"Root cause: {view['root_cause']['status']}. {view['root_cause']['explanation']}","",
        "## Recommended action",view["next_action"]]
    if view["remediation"]:
        lines.extend([view["remediation"]["recommendation"],"Validation: "+view["remediation"]["validation"]])
    lines+=["","## Evidence references"]
    for e in view["evidence"]:
        lines.append(f"- {e['reference']} | {e['phase']} | {e['origin']} | {e['producer']} | {e['observed_at']} | {e['digest_kind']} SHA256 {e['sha256']}")
    lines+=["", "Report SHA256: "+view["source_report_sha256"],"Provenance: "+view["provenance"],
        "", "## Limitations",*("- "+x for x in view["limitations"])]
    return "\n".join(lines)+"\n"
