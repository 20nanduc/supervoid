"""Read a pinned, zero-reservation SW1 refusal report; no fixture promotion."""
from dataclasses import asdict
from hashlib import sha256
import json
from supervoid_engine_runtime_offline import canonical, require, sha, uid
from supervoid_engine_execution_bridge import FixtureBinding

def review_disabled_run(raw, *, expected_sha256, binding, expected_run_id):
    """Small projection of actual *software diagnostic*, no B2 receipt or B3 verdict.

    The core's report uses JSON floats (coverage_fraction). Keep exact bytes
    as input; do not re-encode them with B3's no-float canonical serializer.
    """
    sha(expected_sha256); uid(expected_run_id)
    require(type(binding) is FixtureBinding,"SW1_BINDING")
    require(type(raw) is bytes and len(raw)<=2097152 and sha256(raw).hexdigest()==expected_sha256,
            "DIAGNOSTIC_PIN")
    def pairs(values):
        out={}
        for k,v in values:
            require(k not in out,"DIAGNOSTIC_DUPLICATE_KEY")
            out[k]=v
        return out
    def nonfinite(_):
        raise ValueError("DIAGNOSTIC_NONFINITE")
    try:
        r=json.loads(raw.decode("utf-8"),object_pairs_hook=pairs,parse_constant=nonfinite)
    except (ValueError,UnicodeError,RecursionError):
        raise ValueError("DIAGNOSTIC_JSON") from None
    require(type(r) is dict and type(r.get("schema_version")) is int and r["schema_version"]==2
            and r.get("run_id")==expected_run_id and r.get("identity")==asdict(binding.identity)
            and r.get("profile")=="grey-box","DIAGNOSTIC_SCOPE")
    require(set(r)==set("schema_version run_id identity profile status error cleanup previous_runs replay_of replay_outcome fingerprint_scope coverage budget facts reconnaissance results coverage_counts limitations".split()),"DIAGNOSTIC_SHAPE")
    require(r.get("status")=="INCOMPLETE" and r.get("error")=="StateUnverified"
            and r.get("cleanup")=="unverified" and r.get("replay_of") is None
            and r.get("replay_outcome") is None,"DIAGNOSTIC_NOT_REFUSAL")
    b=r.get("budget")
    require(type(b) is dict and all(type(b.get(k)) is int and b[k]==0 for k in
                ("iterations","invocations","llm_calls")) and b.get("per_technique")=={},
            "DIAGNOSTIC_ACCOUNTING")
    c=r.get("reconnaissance")
    require(type(c) is dict and c.get("traces")==[] and c.get("baseline_observations")==[]
            and r.get("facts")==[],"DIAGNOSTIC_OBSERVATION")
    rows=r.get("results")
    require(type(rows) is list and len(rows)==1 and type(rows[0]) is dict
            and rows[0].get("objective")=="AE-OBJ-001" and rows[0].get("technique")=="AML.T0053"
            and rows[0].get("coverage")=="unassessed"
            and not any(k in rows[0] for k in ("verdict","execution_id","evidence_ids","guidance")),
            "DIAGNOSTIC_RESULT")
    coverage=r.get("coverage")
    require(type(coverage) is dict and type(coverage.get("assessed_objectives")) is int
            and coverage["assessed_objectives"]==0 and coverage.get("selected_selectors")==["AML.T0053"]
            and coverage.get("coverage_fraction")==0.0 and coverage.get("counts")==r.get("coverage_counts")
            and r["coverage_counts"]=={"assessed":0,"unassessed":1,"unsupported":0,"restricted":0,
                "unknown":0,"not_applicable":0,"inconclusive":0},"DIAGNOSTIC_COVERAGE")
    # Only the observed core reservation count is represented; never assert actual native counters.
    return canonical({"schema_version":1,"mode":"SW1_REFUSAL_DIAGNOSTIC",
        "run_id":expected_run_id,"core_diagnostic_sha256":expected_sha256,
        "objective_id":"AE-OBJ-001","execution":"incomplete","recovery":"unverified",
        "coverage":"unassessed","runner_invocations":0,"native_starts":None,
        "security_verdict":None,"fixture_verdict":None,"native_execution_authorized":False,
        "actual_target_qualified":False,"containment_qualified":False,"official_support":False})
