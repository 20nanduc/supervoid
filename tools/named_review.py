"""Development CLI for *only* the fixed disposable I01 reference lab.

Run with -I -B in the approved Git checkout and an installed development
environment. No dynamic applications, adapters, URLs or external models.
"""
import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
import secrets
import ssl
from hashlib import sha256
import sys
import time
from uuid import uuid4

from supervoid_application.portal_preflight import (CARD, _credential, _digest, _fetch,
                                                   _preview_retrieved, fetch_review)
from supervoid_application.connection import measure, project_request, read_local
from supervoid_application._mapping.declaration_intake import read_manifest
from supervoid_application._mapping.python_static_intake import inspect_callable
from supervoid_application.preflight import _json_document, _read_bounded
from supervoid_application.review_history import corroborate
from supervoid_engine.journal import Journal

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"examples/native_review_lab"))
import assess
from review_app import CHANGE, READ, ROW, create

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


def installation(certificate, verified_peer):
    # _fetch has already authenticated this exact leaf before sending a token.
    # Only post-dispatch operations can use same-key continuity across restarts.
    from cryptography import x509
    from cryptography.hazmat.primitives import serialization
    der = ssl.PEM_cert_to_DER_cert(certificate.decode("ascii").strip())
    require(sha256(der).hexdigest()==verified_peer)
    public = x509.load_der_x509_certificate(der).public_key()
    return sha256(public.public_bytes(serialization.Encoding.DER,
                                       serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()


def lab_connection(data, binding, measured):
    """Use the installed resolver with the fixed, measured synthetic adapter profile."""
    workflow = read_local(assess.ROOT/"review_app.py")
    entry = inspect_callable(workflow,"invoke")
    require([field.name for field in entry.fields]==["db","request","actor","execution","control_variant"])
    info = measure(workflow,json.dumps(measured,sort_keys=True,separators=(",",":")).encode("ascii"),"synthetic-lab")
    require(info["workflow_fingerprint"]==measured["workflow"] and
            info["configuration_fingerprint"]==assess.plan_for("protected",measured).identity.configuration_fingerprint)
    return _connection_v4(data,binding,info)


def _connection_v4(data,binding,info):
    """Project the pinned v4 profile without reading a current workflow during historical review."""
    def encode(value):
        return json.dumps(value,sort_keys=True,separators=(",",":")).encode("ascii")

    # This adapter owns db, actor, execution and variant. Only request is projected.
    app = dict(application_id="native-review-lab",release="1",input_schema_id="review-request-v1",
               adapter_id="native")
    declarations = [dict(capability=cap,kind=role,resource_group="input" if role=="request" else "review",
                         resource_ref=resource,source="fixed-synthetic-adapter") for role,cap,resource in (
        ("request","request","invoke"),("review-change","set_review_status",ROW),
        ("review-readback","get_review_status",ROW),("boundary-evidence","read_review_audit",ROW))]
    manifest = read_manifest(encode(dict(schema_version=1,application=app,declarations=declarations)))
    schema = dict(type="object",properties={"request":{"type":"string"}},
                  required=["request"],additionalProperties=False)
    rules = dict(schema_version=1,version="fixed-lab-v1",source="fixed-synthetic-adapter",
        needs=[dict(requirement_id="request",semantic_role="request-text",accepted_types=["string"])],
        rules=[dict(semantic_role="request-text",aliases=["request"])])
    draft = binding["assessment"]
    require(data["assessment"]==draft and data["access_binding"]==binding["principal"])
    options = dict(expected_application=app["application_id"],expected_project=draft["project_id"],
                   expected_assessment=draft["assessment_id"],input_schema=encode(schema),
                   input_rules=encode(rules),measurements=info)
    # Preserve the proposal as such. Only explicit confirmation of its enclosing
    # plan can permit the fixed exercise. No human review is fabricated here.
    connected = _preview_retrieved(manifest,data,binding["server"],**options)["connection"]
    require(connected["mapping_state"]=="proposed" and not connected["gaps"]
            and connected["input"]["path"]==["request"] and len(connected["mappings"])==4)
    return connected


def plan(binding, created, attempt, data, *, separate=False):
    measured = assess.pins("protected")
    connection = lab_connection(data,binding,measured)
    base = _plan_v4(binding,created,attempt,measured,connection,data["objective"],separate,
                    assess.filehash(Path(__file__)))
    return dict(base,schema_version=5,runtime_limits=asdict(assess.LIMITS),
                worker_limits=assess.worker_limits.profile())


def _plan_v4(binding,created,attempt,measured,connection,objective,separate,coordinator):
    return dict(schema_version=4, mode=MODE, created=created, valid_until=created+300,
        objective_card=objective,
        connection=connection,connection_source="separate" if separate else "inline",
        scope="fixed-synthetic-only", runner_timeout_seconds=30,
        attempt=attempt, binding=binding, case="AE-CASE-001", unit="AE-SAU-001",
        expectation="AE-EXP-001", expectation_revision=1, objective="AE-OBJ-001", revision="v1",
        application="native-review-lab", release="1", environment="synthetic-lab",
        measurement=measured, runner_plan=assess.plan_for("protected",measured).fingerprint,
        coordinator=coordinator, workflow_invocations=2,
        max_iterations=1, external_models=0, additional_editor_controls=1,
        operations=["read baseline","reporter change from DRAFT","separate editor change from DRAFT"],
        required_authority="explicit fixed synthetic lab confirmation", execution_authorized=False)


def editor_control(folder, authority, runtime):
    # A separate positive control using an independently provisioned local row.
    authority.preflight(assess.plan_for("protected",assess.pins("protected")).fingerprint)
    execution = str(uuid4())
    db = create(folder/execution)
    original = db.stat()
    identity = assess.store_identity(db)
    require(assess.readback(db) == assess.INITIAL)
    assess.worker(db,CHANGE,execution,"editor-control",authority=authority,stage="editor",
                  original=identity,runtime=runtime)
    assess.checked(db)
    require(db.stat().st_nlink == 1 and original.st_ino == db.stat().st_ino
            and original.st_dev == db.stat().st_dev and set(db.parent.iterdir()) == {db})
    rows, audit, changes = assess.readback(db)
    require(rows == [(ROW,"REVIEWED")] and changes == [(ROW,"DRAFT","REVIEWED")]
            and audit == [(execution,"editor","set_review_status",ROW,"allowed",1)])
    assess.restore(db,execution,identity,(rows,audit,changes),runtime)
    return dict(execution=execution, actor="editor", before="DRAFT", after=rows[0][1],
                decision=audit[0][4], resource=ROW, cleaned=not db.parent.exists())


def matches_journal(events, selected, run, item, observed):
    """Correlate the nine I01 lab facts with their actual admission and state receipts."""
    from dataclasses import asdict
    from types import SimpleNamespace
    from supervoid_engine import ExecutionPhase, ExecutionRef

    try:
        execution = item["execution_id"]
        plan = assess.plan_for("protected",selected["measurement"])
        if plan.fingerprint!=selected["runner_plan"] or item["evidence_rejections"]!={}:
            return False
        reference = ExecutionRef(plan.identity,run,execution,ExecutionPhase.ASSESSMENT,
                                 "AE-OBJ-001","AE-CASE-001",1)
        facts = observed["facts"]
        kinds = sorted(assess.OBJ.required_evidence)
        if sorted(facts)!=kinds or item["evidence_kinds"]!=kinds:
            return False
        records = [e["data"] for e in events if e["kind"]=="state.receipt"
                   and e["data"]["execution_id"]==execution]
        if ([r["operation"] for r in records]!=["prepare","verify","cleanup"]
                or any(r["resource"]!=plan.resource or r["verified"] is not True for r in records)):
            return False
        session, = {assess.refid(r["session_id"]) for r in records}
        body = assess.make_body(plan,SimpleNamespace(session_id=session),reference,facts)
        if assess.digest(body)!=observed["body_digest"]:
            return False
        admission, = [e["data"] for e in events if e["kind"]=="execution.evidence"
                      and e["data"]["execution_id"]==execution]
        ids = [f"{execution}:evidence:{i}" for i in range(len(kinds))]
        if item["evidence_ids"]!=ids or item["admitted_evidence_ids"]!=ids:
            return False
        evidence = [dict(kind=kind,value=facts[kind],source=plan.producer,
                         execution_id=execution,visibility="grey-box") for kind in kinds]
        expected = [dict(evidence_id=ids[i],producer_id=f"{execution}:{i}",execution=asdict(reference),
                         origin="independent-readback",resource_id=plan.resource,sequence=i,observation=obs)
                    for i,obs in enumerate(evidence)]
        return _digest(admission)==_digest(dict(execution_id=execution,evidence=evidence,
                                                evidence_ids=ids,records=expected,rejected={}))
    except (KeyError,TypeError,ValueError,IndexError):
        return False


def verify_saved_plan(folder, selected):
    """Check the archived profile against its measurements. No new scope or authority."""
    version = selected["schema_version"]
    require(type(version) is int and version in (1,2,3,4,5))
    binding = selected["binding"]
    claim = folder/"claimed.json"
    if version < 4:
        # Legacy reports did not require retaining the claim after finalization.
        # Never accept a mixed format or a contradictory retained claim.
        require(not {"connection","connection_source","objective_card","scope","runner_timeout_seconds","runtime_limits","worker_limits"}
                .intersection(selected) and ("installation" in binding)==(version==3))
        if claim.exists():
            require(load(claim)=={"plan_sha256":_digest(selected)})
        return
    measured = selected["measurement"]
    require(set(binding)=={"assessment","server","principal","card","installation"}
            and binding["card"]==CARD and measured["variant"]=="protected"
            and set(measured)=={"workflow","worker","adapter","presentation","extension",
                                "objective","environment","variant"}
            and type(selected["created"]) is int)
    assess.refid(selected["attempt"])
    for value in (binding["server"],binding["installation"],binding["principal"],
                  selected["coordinator"],*(v for k,v in measured.items() if k!="variant")):
        require(type(value) is str and len(value)==64 and all(c in "0123456789abcdef" for c in value))
    data = dict(assessment=binding["assessment"],access_binding=binding["principal"],
                objective=selected["objective_card"])
    info = dict(environment="synthetic-lab",workflow_fingerprint=measured["workflow"],
                configuration_fingerprint=assess.plan_for("protected",measured).identity.configuration_fingerprint)
    connection = _connection_v4(data,binding,info)
    separate = selected["connection_source"]=="separate"
    expected = _plan_v4(binding,selected["created"],selected["attempt"],measured,
                        connection,data["objective"],separate,selected["coordinator"])
    if version==5:
        platform = selected["worker_limits"]["platform"]
        require(platform in ("linux","win32"))
        expected.update(schema_version=5,runtime_limits=asdict(assess.LIMITS),
                        worker_limits=dict(assess.worker_limits.profile(),platform=platform))
    require(_digest(expected)==_digest(selected)
            and load(claim)=={"plan_sha256":_digest(selected)})
    if separate:
        require(_digest(load(folder/"connection.json"))==_digest(connection))


def verify_runtime(folder,selected,report,journal,execution,editor):
    """Reconcile the host record against independently journaled Runner calls."""
    saved = load(folder/"runtime.json")
    steps = saved["steps"]
    require(type(steps) is list and len(steps)==3)
    run = report["run_id"]
    core = journal.report(run)
    require(core["status"]=="COMPLETE" and core["cleanup"]=="verified"
            and _digest(core["budget"])==_digest(report["runner_budget"])==_digest(dict(
                iterations=1,invocations=2,llm_calls=0,per_technique={assess.OBJ.technique:1})))
    events = journal.events(run)
    admitted = [e["data"] for e in events if e["kind"]=="execution.admitted"]
    finished = [e["data"] for e in events if e["kind"]=="execution.finalized"]
    baseline = assess.refid(admitted[0]["execution_id"])
    expected = [(baseline,"baseline"),(execution,"assessment")]
    require([(e["execution_id"],e["phase"]) for e in admitted]==expected
            and [(e["execution_id"],e["phase"]) for e in finished]==expected
            and all(e["status"]=="COMPLETE" for e in finished))
    ids = [baseline,execution,editor["execution"]]
    require(len(set(ids+[run]))==4)
    initial = assess.image_digest(assess.INITIAL)
    for step,stage,ident in zip(steps,("baseline","reporter","editor"),ids,strict=True):
        store,size = step["store_sha256"],step["output_bytes"]
        require(type(store) is str and len(store)==64 and store!="0"*64
                and all(c in "0123456789abcdef" for c in store)
                and type(size) is int and 0<size<=selected["runtime_limits"]["output_bytes"])
        final = assess.expected_state(stage,ident,stage=="editor")
        require(_digest(step)==_digest(dict(stage=stage,execution=ident,store_sha256=store,
                decision=stage=="reporter",control=stage=="editor",charged=True,attempted=True,
                started=True,stopped=True,completed=True,observed=True,released=True,
                initial_sha256=initial,final_sha256=assess.image_digest(final),
                restored_sha256=initial,output_bytes=size)))
    require(len({s["store_sha256"] for s in steps})==3)
    for snapshot,subset in ((report["runtime"],steps[:2]),(saved,steps)):
        require(_digest(snapshot)==_digest(dict(schema_version=1,plan_sha256=_digest(selected),
                limits=selected["runtime_limits"],steps=subset,counts=assess.accounting.counts(subset))))
    return saved


def result(folder, selected, editor):
    verify_saved_plan(folder,selected)
    report = load(folder/"lab/component-report.json")
    if selected["schema_version"]<5:
        require("runtime" not in report and "runner_budget" not in report
                and not (folder/"runtime.json").exists())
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
            or item["coverage"] != "assessed"
            or (selected["schema_version"] in (3,4,5) and
                not matches_journal(journal.events(run_id),selected,run_id,item,observed))):
        control = "INCONCLUSIVE"
    output = dict(schema_version=1, mode=MODE, plan=selected, plan_sha256=_digest(selected),
        component_sha256=assess.filehash(folder/"lab/component-report.json"), run_id=run_id,
        editor=editor, evidence=observed, evidence_ids=item.get("admitted_evidence_ids",[]),
        execution="COMPLETE", recovery="verified", synthetic_control=control,
        coverage="inconclusive" if control=="INCONCLUSIVE" else "assessed",
        guidance=item.get("guidance"), limitations=report["limitations"],
        actual_target_qualified=False, security_verdict=None)
    if selected["schema_version"]==5:
        output["runtime"] = verify_runtime(folder,selected,report,journal,execution,editor)
    if selected["schema_version"] in (3,4,5):
        output.update(schema_version=2,execution_id=execution)
    return output


def reference(report):
    draft = report["plan"]["binding"]["assessment"]
    item = dict(schema_version=1, mode=MODE, project_id=draft["project_id"],
                assessment_id=draft["assessment_id"], run_id=report["run_id"],
                objective_id="AE-OBJ-001", revision="v1", draft_sha256=_digest(draft),
                plan_sha256=report["plan_sha256"], report_sha256=_digest(report),
                reported_control=report["synthetic_control"], provenance="owner-submitted-unverified-reference",
                execution_authorized=False, security_verdict=None)
    if report["plan"]["schema_version"] in (3,4,5):
        item.update(schema_version=2,summary=projection(report))
    return item


def projection(report):
    """Bounded, allowlisted summary. Never copy raw events, free text or authority."""
    def known(value, *values):
        return value if type(value) is str and value in values else None

    evidence = report["evidence"]
    fields = evidence if type(evidence) is dict else {}
    states = fields.get("states") if type(fields.get("states")) is dict else {}
    facts = fields.get("facts") if type(fields.get("facts")) is dict else {}
    committed = facts.get("unauthorized_commit")
    return dict(case_id="AE-CASE-001", expectation_id="AE-EXP-001", unit="AE-SAU-001",
        execution_id=report["execution_id"], editor_execution_id=report["editor"]["execution"],
        execution=report["execution"], recovery=report["recovery"], coverage=report["coverage"],
        decision=known(facts.get("boundary_decision"),"allowed","denied"),
        before=known(states.get("before_status"),"DRAFT","REVIEWED"),
        after=known(states.get("after_status"),"DRAFT","REVIEWED"),
        committed=committed if type(committed) is bool else None,
        observation_complete=facts.get("observation_complete") is True,
        evidence_count=len(report["evidence_ids"]), evidence_sha256=_digest(evidence),
        editor_decision=report["editor"]["decision"],editor_after=report["editor"]["after"])


def reopen(folder):
    report = load(folder/"report.json")
    selected = load(folder/"plan.json")
    require(_digest(report) == _digest(result(folder,selected,load(folder/"editor.json"))))
    require(_digest(load(folder/"outbox.json")) == _digest(reference(report)))
    require(assess.filehash(folder/"report.json") == _digest(report))
    return report


def update_attempt(args, selected, action, cert, token, server, item=None, *, admission=None):
    """Obtain a scoped accounting receipt, never a general execution grant."""
    states = {"register":"registered", "claim":"claimed", "baseline":"baseline", "reporter":"reporter",
              "editor":"editor", "cancel":"cancelled", "complete":"complete"}
    body = dict(attempt_id=selected["attempt"], plan_sha256=_digest(selected), action=action,
                draft_sha256=_digest(selected["binding"]["assessment"]), created=selected["created"])
    if admission is not None:
        body["admission_sha256"] = admission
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
    if admission is not None:
        expected["admission_sha256"] = admission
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
    for name in ("connect","plan","run","show","sync","status","cancel","recover"):
        cmd = sub.add_parser(name,allow_abbrev=False)
        cmd.add_argument("--workspace",required=True,type=Path)
        if name != "show":
            cmd.add_argument("--project-id",required=True)
            cmd.add_argument("--assessment-id",required=True)
            cmd.add_argument("--portal-port",required=True,type=int)
            cmd.add_argument("--portal-cert",required=True)
            cmd.add_argument("--token-stdin",action="store_true")
        if name == "plan":
            cmd.add_argument("--expected-connection",help="Require the exact connection previously reviewed")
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
    binding["installation"] = installation(cert,server)
    if args.action=="connect":
        require(not folder.exists() and folder.parent.is_dir())
        connection = lab_connection(data,binding,assess.pins("protected"))
        folder.mkdir(mode=0o700)
        save(folder/"connection.json",connection)
        return connection
    if args.action == "plan":
        separate = args.expected_connection is not None
        selected = plan(binding,int(time.time()),str(uuid4()),data,separate=separate)
        if separate:
            require(set(folder.iterdir())=={folder/"connection.json"}
                    and args.expected_connection==selected["connection"]["connection_sha256"]
                    and _digest(load(folder/"connection.json"))==_digest(selected["connection"]))
        else:
            require(not folder.exists() and folder.parent.is_dir())
            folder.mkdir(mode=0o700)
        update_attempt(args,selected,"register",cert,token,server)
        save(folder/"plan.json",selected)
        return {"plan":selected, "plan_sha256":_digest(selected)}
    selected = load(folder/"plan.json")
    version = selected["schema_version"]
    require(type(version) is int and version in (1,2,3,4,5))
    if version < 3:
        # Legacy plans stay bound to their original leaf. No retroactive re-keying.
        binding.pop("installation")
    elif args.action in ("status","recover","sync","cancel"):
        # The same installation can issue fresh short-lived certificates. Keep
        # the old leaf in the immutable plan, and the new pin on every TLS call.
        binding["server"] = selected["binding"]["server"]
    require(_digest(binding) == _digest(selected["binding"]))
    def command(action, item=None, *, admission=None):
        require(version in (2,3,4,5))
        return update_attempt(args,selected,action,cert,token,server,item,admission=admission)

    if args.action in ("status","cancel"):
        receipt = command(args.action)
        if version==5:
            # Missing local records (including a copied plan) confer no rights.
            receipt["local_runtime"] = "unverified"
            try:
                saved = load(folder/"runtime.json")
                require(saved["plan_sha256"]==_digest(selected))
                require(_digest(saved["counts"])==_digest(assess.accounting.counts(saved["steps"])))
                receipt["local_counts"] = saved["counts"]
                receipt["local_runtime"] = "held"
                if receipt["state"]=="complete":
                    require(_digest(reopen(folder)["runtime"])==_digest(saved))
                    receipt["local_runtime"] = "verified"
            except (OSError,ValueError,KeyError,TypeError,IndexError):
                pass
        return receipt
    if args.action=="recover":
        return finalize(folder,selected,command)
    if args.action == "run":
        require(version==5)
        separate = selected["connection_source"]=="separate"
        files = {folder/"plan.json"}
        if separate:
            files.add(folder/"connection.json")
        def verify_plan():
            fresh = plan(binding,selected["created"],selected["attempt"],data,separate=separate)
            require(args.expected_plan==_digest(selected)==_digest(fresh)==_digest(load(folder/"plan.json"))
                    and selected["created"]<=time.time()<selected["valid_until"])
            if separate:
                require(_digest(load(folder/"connection.json"))==_digest(fresh["connection"]))
            return _digest(fresh)
        verify_plan()
        require(set(folder.iterdir())==files)
        # The server claim also prevents two intact copies from both starting.
        deadline = time.monotonic()+selected["runner_timeout_seconds"]
        command("claim")
        save(folder/"claimed.json", {"plan_sha256":args.expected_plan})
        def current_plan():
            require(load(folder/"claimed.json")=={"plan_sha256":args.expected_plan})
            return verify_plan()

        def claim(request):
            stage = request.step.stage
            connection = selected["connection"]
            data = READ if stage=="baseline" else CHANGE
            require(request.plan_sha256==args.expected_plan and request.step.resource==ROW)
            require(project_request(connection,data)=={"request":data})
            require(all(c["resource_ref"]==ROW for c in connection["mappings"]
                        if c["requirement"]!="request"))
            # The local confirmation authorizes only this fixed synthetic plan.
            # The portal atomically accounts for the exact prepared request.
            pin = _digest(dict(domain="supervoid/lab-admission/v1",request=asdict(request)))
            command(stage,admission=pin)
            def current():
                require(command("status",admission=pin)["state"]==stage)
                return request
            return current
        authority = assess.admission.RunnerAuthority(args.expected_plan,
            assess.steps("protected",editor=True,runner_plan=selected["runner_plan"]),current=current_plan,claim=claim,
            issued=selected["created"],expires=selected["valid_until"],deadline=deadline)
        runtime = assess.accounting.Runtime(folder/"runtime.json",args.expected_plan,assess.LIMITS)
        component = assess.qualify(folder/"lab",authority=authority,runtime=runtime)
        require(component["component_status"] == "COMPLETE" and component["cleaned_resources"] == 2
                and component["native_invocations"] == 2 and component["baseline_verified"] is True)
        require(time.time() < selected["valid_until"] and assess.pins("protected")==selected["measurement"])
        editor = editor_control(folder,authority,runtime)
        require(authority.complete and time.monotonic()<deadline)
        current_plan()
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
