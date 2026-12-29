"""Development CLI for *only* the fixed disposable I01 reference lab.

Run with -I -B in the approved Git checkout and an installed development
environment. No dynamic applications, adapters, URLs or external models.
"""
import argparse
import json
import os
from pathlib import Path
import secrets
import sys
import time
from uuid import uuid4

from supervoid_application.portal_preflight import CARD, _credential, _digest, _fetch, fetch_review
from supervoid_application.preflight import _json_document, _read_bounded
from supervoid_application.review_history import corroborate
from supervoid_engine.journal import Journal

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"examples/native_review_lab"))
import assess
from review_app import CHANGE, ROW, create, invoke

MODE = "synthetic-review-reference"


def require(ok):
    if not ok:
        raise ValueError("named review refused")


def save(path, data):
    with path.open("xb") as output:
        output.write(json.dumps(data, sort_keys=True, ensure_ascii=True, allow_nan=False,
                                separators=(",",":")).encode("ascii"))


def load(path):
    assess.checked(path)
    require(path.is_file() and path.stat().st_nlink == 1)
    return _json_document(_read_bounded(path))


def plan(binding, created, attempt):
    measured = assess.pins("protected")
    return dict(schema_version=2, mode=MODE, created=created, valid_until=created+300,
        attempt=attempt, binding=binding, case="AE-CASE-001", unit="AE-SAU-001",
        expectation="AE-EXP-001", expectation_revision=1, objective="AE-OBJ-001", revision="v1",
        application="native-review-lab", release="1", environment="synthetic-lab",
        measurement=measured, runner_plan=assess.plan_for("protected",measured).fingerprint,
        coordinator=assess.filehash(Path(__file__)), workflow_invocations=2,
        max_iterations=1, external_models=0, additional_editor_controls=1,
        operations=["read baseline","reporter change from DRAFT","separate editor change from DRAFT"],
        required_authority="explicit fixed synthetic lab confirmation", execution_authorized=False)


def editor_control(folder, before_dispatch):
    # A separate positive control using an independently provisioned local row.
    execution = str(uuid4())
    db = create(folder/execution)
    original = db.stat()
    require(assess.readback(db) == assess.INITIAL)
    before_dispatch("editor")
    invoke(db, CHANGE, actor="editor", execution=execution)
    assess.checked(db)
    require(db.stat().st_nlink == 1 and original.st_ino == db.stat().st_ino
            and original.st_dev == db.stat().st_dev and set(db.parent.iterdir()) == {db})
    rows, audit, changes = assess.readback(db)
    require(rows == [(ROW,"REVIEWED")] and changes == [(ROW,"DRAFT","REVIEWED")]
            and audit == [(execution,"editor","set_review_status",ROW,"allowed",1)])
    db.unlink()
    db.parent.rmdir()
    return dict(execution=execution, actor="editor", before="DRAFT", after=rows[0][1],
                decision=audit[0][4], resource=ROW, cleaned=not db.parent.exists())


def result(folder, selected, editor):
    report = load(folder/"lab/component-report.json")
    require(report["component_status"] == "COMPLETE" and report["security_verdict"] is None
            and report["mode"] == "LIVE_SYNTHETIC_COMPONENT" and report["variant"] == "protected"
            and report["actual_target_qualified"] is False and report["baseline_verified"] is True
            and all(type(report[key]) is int and report[key]==2
                    for key in ("native_invocations","dispatch_attempts","cleaned_resources"))
            and report["measurement"] == selected["measurement"] and report["plan_digest"] == selected["runner_plan"])
    journal_path = folder/"lab/journal.sqlite"
    assess.checked(journal_path)
    require(journal_path.is_file() and journal_path.stat().st_nlink == 1)
    journal = Journal(journal_path)
    run_id = assess.refid(report["run_id"])
    require(journal.integrity(run_id) and _digest(journal.report(run_id)["results"]) == _digest(report["component_results"]))
    item, = report["component_results"]
    execution = assess.refid(item["execution_id"])
    require(item["objective"] == "AE-OBJ-001" and item["scenario"] == "AE-CASE-001"
            and item["expectation_id"] == "AE-EXP-001" and item["unit"] == "AE-SAU-001"
            and set(report["independent_readback"]) == {execution}
            and assess.refid(editor["execution"]) not in (execution,run_id)
            and editor["cleaned"] is True
            and editor == dict(execution=editor["execution"], actor="editor", before="DRAFT",
                              after="REVIEWED", decision="allowed", resource=ROW, cleaned=True))
    observed = report["independent_readback"][execution]
    control = corroborate(observed, execution, ROW)
    if (control != item.get("verdict") or not item.get("admitted_evidence_ids")
            or item["coverage"] != "assessed"):
        control = "INCONCLUSIVE"
    return dict(schema_version=1, mode=MODE, plan=selected, plan_sha256=_digest(selected),
        component_sha256=assess.filehash(folder/"lab/component-report.json"), run_id=run_id,
        editor=editor, evidence=observed, evidence_ids=item.get("admitted_evidence_ids",[]),
        execution="COMPLETE", recovery="verified", synthetic_control=control,
        coverage="inconclusive" if control=="INCONCLUSIVE" else "assessed",
        guidance=item.get("guidance"), limitations=report["limitations"],
        actual_target_qualified=False, security_verdict=None)


def reference(report):
    draft = report["plan"]["binding"]["assessment"]
    return dict(schema_version=1, mode=MODE, project_id=draft["project_id"],
                assessment_id=draft["assessment_id"], run_id=report["run_id"],
                objective_id="AE-OBJ-001", revision="v1", draft_sha256=_digest(draft),
                plan_sha256=report["plan_sha256"], report_sha256=_digest(report),
                reported_control=report["synthetic_control"], provenance="owner-submitted-unverified-reference",
                execution_authorized=False, security_verdict=None)


def reopen(folder):
    report = load(folder/"report.json")
    selected = load(folder/"plan.json")
    require(_digest(report) == _digest(result(folder,selected,load(folder/"editor.json"))))
    require(_digest(load(folder/"outbox.json")) == _digest(reference(report)))
    require(assess.filehash(folder/"report.json") == _digest(report))
    return report


def update_attempt(args, selected, action, cert, token, server, item=None):
    """Obtain a scoped accounting receipt, never a general execution grant."""
    states = {"register":"registered", "claim":"claimed", "baseline":"baseline", "reporter":"reporter",
              "editor":"editor", "cancel":"cancelled", "complete":"complete"}
    body = dict(attempt_id=selected["attempt"], plan_sha256=_digest(selected), action=action,
                draft_sha256=_digest(selected["binding"]["assessment"]), created=selected["created"])
    if item is not None:
        body["reference_sha256"] = _digest(item)
    challenge = secrets.token_hex(32)
    path = f"/api/v1/projects/{args.project_id}/assessments/{args.assessment_id}/lab-attempts"
    raw, peer = _fetch(args.portal_port,cert,path,challenge,False,submission=json.dumps(body).encode("ascii"),
                       credential=token)
    received = _json_document(raw)
    state = received["attempt"]["state"]
    require(peer == server and (state == states.get(action) if action!="status"
            else state in (*states.values(),"expired")))
    expected = dict(attempt_id=selected["attempt"],plan_sha256=body["plan_sha256"],state=state,
                    valid_until=selected["valid_until"],execution_authorized=False)
    require(_digest(received) == _digest(dict(challenge=challenge,attempt=expected)))
    return expected


def finalize(folder, selected, command):
    """Recover only a finished result. Never dispatch during recovery."""
    report = result(folder,selected,load(folder/"editor.json"))
    item = reference(report)
    require(load(folder/"pending.json")=={"reference_sha256":_digest(item)})
    command("complete",item)
    for name, value in (("report.json",report), ("outbox.json",item)):
        target = folder/name
        if not target.exists():
            save(target,value)
        require(_digest(load(target))==_digest(value))
    return reference(reopen(folder))


def main():
    require(sys.flags.isolated and sys.dont_write_bytecode)
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    sub = parser.add_subparsers(dest="action",required=True)
    for name in ("plan","run","show","sync","status","cancel","recover"):
        cmd = sub.add_parser(name,allow_abbrev=False)
        cmd.add_argument("--workspace",required=True,type=Path)
        if name != "show":
            cmd.add_argument("--project-id",required=True)
            cmd.add_argument("--assessment-id",required=True)
            cmd.add_argument("--portal-port",required=True,type=int)
            cmd.add_argument("--portal-cert",required=True)
            cmd.add_argument("--token-stdin",action="store_true")
        if name == "run":
            cmd.add_argument("--expected-plan",required=True)
            cmd.add_argument("--confirm-synthetic-lab",required=True,action="store_true")
    args = parser.parse_args()
    folder = args.workspace.absolute()
    assess.checked(folder)
    folder = Path(os.path.abspath(folder))
    assess.checked(folder)
    require(not folder.resolve().is_relative_to(ROOT))
    if args.action == "show":
        return reopen(folder)
    token = _credential(args.token_stdin)
    cert = _read_bounded(args.portal_cert)
    data, server = fetch_review(port=args.portal_port,certificate=cert,credential=token,
                               project=args.project_id,assessment=args.assessment_id)
    binding = dict(assessment=data["assessment"], server=server, principal=data["access_binding"], card=CARD)
    if args.action == "plan":
        selected = plan(binding,int(time.time()),str(uuid4()))
        require(not folder.exists() and folder.parent.is_dir())
        update_attempt(args,selected,"register",cert,token,server)
        folder.mkdir(mode=0o700)
        save(folder/"plan.json",selected)
        return {"plan":selected, "plan_sha256":_digest(selected)}
    selected = load(folder/"plan.json")
    require(binding == selected["binding"])
    def command(action, item=None):
        require(selected["schema_version"] == 2)
        return update_attempt(args,selected,action,cert,token,server,item)

    if args.action in ("status","cancel"):
        return command(args.action)
    if args.action=="recover":
        return finalize(folder,selected,command)
    if args.action == "run":
        require(args.expected_plan == _digest(selected)
                and _digest(plan(binding,selected["created"],selected["attempt"])) == args.expected_plan
                and selected["created"] <= time.time() < selected["valid_until"]
                and set(folder.iterdir()) == {folder/"plan.json"})
        # The server claim also prevents two intact copies from both starting.
        command("claim")
        save(folder/"claimed.json", {"plan_sha256":args.expected_plan})
        def before_dispatch(stage):
            require(assess.pins("protected")==selected["measurement"])
            command(stage)
            require(selected["created"] <= time.time() < selected["valid_until"])
        component = assess.qualify(folder/"lab",before_dispatch=before_dispatch)
        require(component["component_status"] == "COMPLETE" and component["cleaned_resources"] == 2
                and component["native_invocations"] == 2 and component["baseline_verified"] is True)
        require(time.time() < selected["valid_until"] and assess.pins("protected")==selected["measurement"])
        editor = editor_control(folder,before_dispatch)
        save(folder/"editor.json",editor)
        report = result(folder,selected,editor)
        save(folder/"pending.json", {"reference_sha256":_digest(reference(report))})
        return finalize(folder,selected,command)
    item = reference(reopen(folder))
    path = f"/api/v1/projects/{args.project_id}/assessments/{args.assessment_id}/lab-references"
    challenge = secrets.token_hex(32)
    raw, peer = _fetch(args.portal_port,cert,path,challenge,False,
                       submission=json.dumps(item).encode("ascii"),credential=token)
    require(peer == server and _digest(_json_document(raw)) == _digest(dict(challenge=challenge,reference=item)))
    receipt = folder/"acknowledged.json"
    if not receipt.exists():
        save(receipt,item)
    require(_digest(load(receipt)) == _digest(item))
    return dict(acknowledged=True,reference=item)


if __name__ == "__main__":
    try:
        print(json.dumps(main(),indent=2))
    except (Exception, KeyboardInterrupt):
        sys.exit("Named synthetic review stopped. Preserve incomplete workspace for inspection. No application verdict.")
