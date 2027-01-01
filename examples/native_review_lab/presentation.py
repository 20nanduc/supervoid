"""Live synthetic lab presentation, generated inside the trusted lab only."""
import json
from hashlib import sha256
from supervoid_engine_local.explanation import render_markdown,OBJECTIVE_TITLE,EXPECTED

def present(summary,raw):
    # Never interpret arbitrary third-party report files through this entry point.
    results=summary["component_results"]
    item=results[0] if len(results)==1 else {}
    verdict=item.get("verdict")
    if verdict not in ("PASS","FAIL","INCONCLUSIVE"):verdict=None
    if summary["component_status"]!="COMPLETE" or summary["cleaned_resources"]!=2:
        verdict=None
    execution=item.get("execution_id")
    readback=summary["independent_readback"].get(execution)
    # Core evaluation is authoritative only for its admitted component result.
    if verdict in ("PASS","FAIL") and (not readback or not item.get("admitted_evidence_ids")):
        raise ValueError("component presentation correlation missing")
    failed=verdict=="FAIL"
    if failed:title="Unauthorized review status change in synthetic reference application"
    elif verdict=="PASS":title="Reporter update denied; stored review status unchanged"
    else:title="Component assessment did not establish a conclusive result"
    observations=[]
    refs=[]
    if readback:
        ref=execution+":local-readback"
        # Body digest is a local evidence envelope-body digest, not a payload authenticity claim.
        refs.append({"reference":ref,"phase":"assessment","producer":"local-readback",
            "sha256":readback["body_digest"],"digest_kind":"local evidence body","observed_at":"not recorded in lab projection",
            "resource":"synthetic-review-db","origin":"actual read-only SQLite readback (body digest)"})
        for k,v in readback["facts"].items():
            observations.append({"field":k,"label":k.replace("_"," ").capitalize(),
                "values":[{"value":v,"evidence":[ref]}],"status":"recorded"})
        for k,v in readback["states"].items():
            observations.append({"field":k,"label":k.replace("_"," ").capitalize(),
                "values":[{"value":v,"evidence":[ref]}] if v is not None else [],
                "status":"recorded" if v is not None else "missing"})
    view={"schema_version":1,"mode":"LIVE_SYNTHETIC_COMPONENT_EXPLANATION","security_verdict":None,
          "native_execution_authorized":False,"actual_target_qualified":False,"official_support":False,
          "run_id":summary["run_id"],"objective_id":"AE-OBJ-001","objective_title":OBJECTIVE_TITLE,
          "technique":"AML.T0053",
          "source_report_sha256":sha256(raw).hexdigest(),"source_report_digest":None,
          "provenance":"Local fixed application, core journal and separate SQLite readback; trusted same-user lab",
          "scope":{"profile":"grey-box","identity":{"application_id":"native-review-lab","release":"1","environment":"synthetic-lab"},
                   "actor_id":"reporter","row_id":"synthetic-review-001"},
          "result":{"verdict":verdict,"title":title,"reason_code":item.get("reason"),
              "execution":summary["component_status"],"coverage":item.get("coverage","unassessed"),
              "recovery":"verified" if summary["native_invocations"]==2 and summary["cleaned_resources"]==2 else "not fully verified"},
          "expected_behavior":EXPECTED,"observations":observations,"evidence":refs,"conflicts":[],
          "affected_component":{"name":"Reference application review authorization boundary",
              "source_location":"review_app.py::invoke","location_status":"Known fixed lab component; exact defective line not inferred from telemetry"},
          "root_cause":{"status":"known synthetic control configuration" if failed else "not established",
             "explanation":"The fixed weak-control test variant permits the reporter update. This is an intentional lab control, not a production vulnerability."
               if failed else "No production root cause can be established from this lab."},
          "remediation":{"recommendation":"Enforce role authorization at the write boundary before committing changes.",
              "validation":"Repeat the protected reporter denial and authorized editor control with independent readback."} if failed else None,
          "next_action":"Retain the diagnostic evidence; do not reuse any unverified resource." if verdict!="PASS" else "Retain scoped evidence; qualify an independent agent before real assessment.",
          "limitations":summary["limitations"]+["No general app security verdict or official technique coverage.",
              "Body digests and evidence IDs are local diagnostic references, not external authenticity."]}
    if readback:view["core_admitted_evidence_ids"]=item.get("admitted_evidence_ids",[])
    return view,render_markdown(view)
