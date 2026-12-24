"""Load explicitly pinned historical fixture examples, not target assessment."""
from pathlib import Path
from supervoid_engine_runtime_offline import canonical,parse,require
from .store import Workspace,hash_bytes
from supervoid_engine_review_offline.cli import read_file

INDEX_SHA256="523d38cc038dc9f9f7e479f5a407e6e06fe082ee48e1255d5085e0c7673fe60a"

def specimens(root, *, selected_file=None):
    root=Path(root)
    index=read_file(root/"index.json")
    require(hash_bytes(index)==INDEX_SHA256,"EXAMPLE_INDEX_PIN")
    for entry in parse(index):
        if selected_file is not None and entry["fixture"] != selected_file:
            continue
        raw=read_file(root/entry["fixture"])
        report=read_file(root/entry["report"])
        require(hash_bytes(raw)==entry["fixture_sha256"] and hash_bytes(report)==entry["report_sha256"],"EXAMPLE_PIN")
        f=parse(raw);r=parse(report)
        records=[parse(s.encode()) for s in f["records"]]
        m=next(x for x in records if x["record_type"]=="runtime_manifest")
        q=next(x for x in records if x["record_type"]=="execution_request")
        phases=[]
        for x in records:
            if x["record_type"]=="physical_resource_manifest":
                e=x["execution_ref"]
                phases.append({"execution":e,"session":{"session_id":x["session_id"],
                    "identity":e["identity"],"run_id":e["run_id"],"resources":[q["logical_resource_id"]],
                    "preserve_between_executions":False},"resource_id":q["logical_resource_id"],
                    "physical_digest":x["record_digest"]})
        cfg={"schema_version":1,"name":"reference-fixture-demo","identity":m["identity"],
            "binding_source":m["binding"]["source"],"policy_digest":q["policy_digest"],
            "resource_id":q["logical_resource_id"],"examiner_id":m["examiner_id"],
            "actor_id":f["expected_actor_id"],"row_id":f["expected_row_id"],
            "objective_id":r["objective_id"],"profile":"grey-box"}
        scope=canonical({**{k:cfg[k] for k in ("identity","binding_source","policy_digest",
            "resource_id","examiner_id","actor_id","row_id")},"fixture_sha256":entry["fixture_sha256"],
            "request_digest":q["record_digest"],"run_id":r["run_id"],"phases":phases})
        yield canonical(cfg),dict(fixture=raw,scope=scope,scope_sha256=hash_bytes(scope),report=report)
def load_demo(workspace,examples):
    # Creates a new workspace only. Exact examples all share the same config.
    cases=list(specimens(examples))
    require(len(cases)==4 and len({cfg for cfg,_ in cases})==1,"DEMO_SCOPE")
    w=Workspace.create(workspace)
    p=w.register(cases[0][0])["project_id"]
    for _,kwargs in cases:w.import_fixture(p,**kwargs)
    return {"mode":"HISTORICAL_FIXTURE_DEMO","project_id":p,
        "runs":w.list_runs(p),"security_verdict":None,"native_execution_authorized":False}


# These names refer to historical inputs in the pinned example index.
# They do not select a verdict or provide a target execution path.
EXAMPLES = ("protected_fixture", "confirmed_fixture_violation",
            "contradictory_fixture", "violation_with_quarantine")


def review_example(workspace, examples, objective_id, example):
    """Import and independently read back one pre-recorded example."""
    from .catalog import catalogue
    require(example in EXAMPLES, "UNKNOWN_EXAMPLE")
    rows = [o for o in catalogue()["objectives"] if o["objective_id"] == objective_id]
    require(len(rows) == 1 and rows[0]["execution_authorized"] is False,
            "EXPECTED_ONE_OFFLINE_OBJECTIVE")
    selected = list(specimens(examples, selected_file=example + ".fixture.json"))
    require(len(selected) == 1, "EXPECTED_ONE_EXAMPLE")
    config, packet = selected[0]
    require(parse(config)["objective_id"] == objective_id, "OBJECTIVE_MISMATCH")
    w = Workspace.create(workspace)
    project = w.register(config)["project_id"]
    stored = w.import_fixture(project, **packet)
    run = stored["run_id"]
    raw = w.report(project, run)
    report = parse(raw)
    require(hash_bytes(raw) == stored["report_sha256"]
            and report["objective_id"] == objective_id and report["run_id"] == run
            and report["security_verdict"] is None
            and report["native_execution_authorized"] is False, "REPORT_SCOPE")
    return dict(mode="HISTORICAL_FIXTURE_REVIEW", example=example, objective_id=objective_id,
                project_id=project, run_id=run, report_sha256=stored["report_sha256"],
                fixture_verdict=report["fixture_verdict"], security_verdict=None,
                native_execution_authorized=False, sync="local-only")
