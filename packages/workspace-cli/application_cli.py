"""Review application-owned I01 test records. Never imports or starts a target."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import secrets
import sys
import time

from supervoid_application.connection import measure, read_local, require_reviewed, save_new
from supervoid_application.evidence import ISSUERS, binding, canonical, check, installation, pin
from supervoid_application.evidence_cli import load
from supervoid_application.portal_preflight import (_credential, _digest, _fetch, _preview_retrieved,
                                                   fetch_review)
from supervoid_application.preflight import _json_document, read_manifest
from . import application_review as review


def live(args, *, expected_installation=None):
    cert = read_local(args.portal_cert)
    if expected_installation is not None:
        check(installation(cert)==expected_installation)
    token = _credential(args.token_stdin)
    data,peer = fetch_review(port=args.portal_port,certificate=cert,credential=token,
                             project=args.project_id,assessment=args.assessment_id)
    scope = binding(data["assessment"],data["access_binding"],installation(cert))
    def submit(value):
        challenge = secrets.token_hex(32)
        path = f"/api/v1/projects/{args.project_id}/assessments/{args.assessment_id}/application-reviews"
        raw,destination = _fetch(args.portal_port,cert,path,challenge,False,
                                 submission=canonical(value),credential=token)
        response = _json_document(raw)
        check(destination==peer and set(response)=={"challenge","receipt"} and response["challenge"]==challenge)
        return response["receipt"]
    return data,peer,scope,submit


def read_inputs(args):
    source = read_local(args.python_source) if args.python_source else None
    schema = read_local(args.input_schema) if args.input_schema else None
    workflow = source if source else read_local(args.workflow_file)
    def optional(path):
        return read_local(path) if path else None
    return dict(expected_application=args.application_id,expected_project=args.project_id,
        expected_assessment=args.assessment_id,input_schema=schema,input_rules=optional(args.input_rules),
        python_source=source,python_symbol=args.python_symbol,
        python_kind=args.python_kind or ("discover" if source and not args.python_symbol else None),
        baseline=optional(args.baseline),
        baseline_context=optional(args.baseline_context),
        measurements=measure(workflow,read_local(args.configuration_file),args.environment))


def current(args,data,peer):
    from .auto_connect import metadata, recheck
    options = read_inputs(args)
    manifest = read_manifest(read_local(args.manifest))
    recheck(manifest, data, peer, options, *metadata(args))
    result = _preview_retrieved(manifest,data,peer,mapping_review=read_local(args.mapping_review),**options)
    connection = require_reviewed(result["connection"])
    check(canonical(connection)==canonical(load(args.connection)))
    return connection


def persist(path, value):
    try:
        save_new(path,value,compact=True)
    except FileExistsError:
        pass
    check(read_local(path)==canonical(value))


def advance(args, session):
    """Resume one draft using the existing actions and one authenticated session.

    No extra state file. The only checkpoints are the original verified artifacts.
    No authorization is read from a folder or inferred from a file name.
    """
    root = Path(args.directory).absolute()
    check(root.is_dir() and all(not p.is_symlink() and not p.is_junction() for p in (root,*root.parents)))
    data,peer,scope,_ = session
    names = dict(manifest="application",mapping_review="choices",connection="connection",
                 policy="application-policy",plan="application-plan",registration="registration",
                 owner="owner",lease="lease",out="binding",audit_export="audit",
                 examiner="examiner",isolation="isolation",report="application-report")
    files = {k:root/(v+".json") for k,v in names.items()}
    def present(key):
        path = files[key]
        check(not path.is_symlink() and not path.is_junction())
        return path.exists()
    def step(action,**changes):
        args.stage = action
        options = vars(args) | files | changes | dict(action=action)
        return execute(argparse.Namespace(**options),session=session)
    def result(state,next_action,**values):
        return dict(state=state,next_action=next_action,project_id=args.project_id,
                    assessment_id=args.assessment_id,execution_authorized=False,
                    security_verdict=None,**values)

    check(not args.confirm_review_only or (args.expected_plan and args.policy_sha256))
    check(not args.expected_plan or args.policy_sha256)
    check(args.sync_report is None or present("report"))
    # Reconcile the original outbox independently of current application files.
    # A different release or resource on the command line cannot silently send it.
    if present("report"):
        args.stage = "report"
        check(args.policy_sha256 and args.expected_plan)
        plan = load(files["plan"])
        check(_digest(plan)==pin(args.expected_plan))
        connection = load(files["connection"])
        app = connection["application"]
        check(app["application_id"]==args.application_id and app["release"]==args.release
              and app["adapter_id"]==args.adapter_id
              and connection["connection_sha256"]==plan["connection_sha256"])
        if args.review_resource is not None:
            check(_digest(args.review_resource)==plan["resource_sha256"])
        review.check_connection(connection,scope,plan)
        if args.sync_report is not None:
            return result("synchronized","compare-portal-history",**step("sync"))
        saved = step("show")
        summary = saved["summary"]
        check(summary["request_sha256"]==pin(args.expected_plan)
              and all(summary[k]==v for k,v in scope.items()))
        return result("local-report","review-before-sync",**saved)

    if args.accept_proposal is not None:
        check(args.expected_plan is None or present("plan"))
        step("connect")
    elif not present("connection"):
        check(not args.expected_plan and not any(present(k) for k in ("registration","plan","out")))
        proposed = step("connect")
        return result("mapping",proposed["next_action"],proposal=proposed)
    else:
        # A changed release, adapter or resource must never be ignored on resume.
        proposed = step("connect")
        check(not proposed["gaps"] and proposed["manifest_sha256"]==_digest(load(files["manifest"])))
    args.stage = "preflight"
    connection = current(argparse.Namespace(**(vars(args)|files)),data,peer)
    required = review.requirements(connection,scope,require_lifecycle=True)
    if args.policy_sha256 is None:
        return result("mapping-reviewed","obtain-independent-policy",requirements=required)
    args.stage = "policy"
    policy = review.trusted(load(files["policy"]),args.policy_sha256,active=True)
    check(all(policy[k]==v for k,v in required.items()))
    if not present("plan"):
        check(not args.expected_plan and not any(present(k) for k in ("registration","out","examiner","isolation")))
        return result("plan","review-plan",**step("plan"))
    args.stage = "plan"
    plan = load(files["plan"])
    review.validate_request(plan,policy,scope=scope)
    check(plan["connection_sha256"]==connection["connection_sha256"] and read_local(files["plan"])==canonical(plan))
    digest = _digest(plan)
    check(args.expected_plan is None or pin(args.expected_plan)==digest)
    if not args.confirm_review_only:
        if not present("registration") and int(time.time())>=plan["valid_until"]:
            return result("window-closed","preserve-records-and-create-fresh-plan",plan_sha256=digest)
        return result("plan","review-plan",plan=plan,plan_sha256=digest)

    if not present("registration"):
        check(not any(present(k) for k in ("out","owner","lease","examiner","audit_export","isolation")))
        step("start")
    status = step("status",owner=None,examiner=None,isolation=None,audit_export=None)
    state = status["state"]
    if state in ("cancelled","synchronized"):
        return result(state,status["review"]["next_action"],registration=status)
    if not present("out"):
        if state=="window-closed":
            return result(state,"preserve-records-and-create-fresh-plan",registration=status)
        if not present("owner") or not present("lease"):
            return result("registered","obtain-owner-and-observation-lease",registration=status,
                          missing=[files[k].name for k in ("owner","lease") if not present(k)])
        step("bind")
    args.stage = "binding"
    owner,lease,receipt = (load(files[k]) for k in ("owner","lease","registration"))
    support = review.lifecycle.verify_lease(plan,receipt,policy,owner,lease)
    review.lifecycle.validate_binding(plan,receipt,owner,lease,load(files["out"]))
    missing = [files[k].name for k in ("audit_export","examiner","isolation") if not present(k)]
    if missing:
        if present("examiner") and present("audit_export"):
            from .application_issuer import progress
            progress(plan,receipt,policy,state,dict(owner=owner,examiner=load(files["examiner"])),
                     read_local(files["audit_export"]))
        return result("observation-bound","check-existing-receipts-only" if int(time.time())>=support["expires"]
                      else "await-independent-records",missing=missing,run_id=plan["run_id"])
    return result("local-report","review-before-sync",**step("collect"))


def execute(args, *, session=None):
    action = args.action
    if action=="review":
        return advance(args,session or live(args))
    if action=="policy-digest":
        policy = load(args.policy)
        review.validate_policy(policy)
        return dict(policy_sha256=_digest(policy),project_id=policy["project_id"],
                    assessment_id=policy["assessment_id"],expires=policy["expires"],
                    execution_authorized=False)
    if action=="connect":
        from .auto_connect import connect
        data,peer,_,_ = session or live(args)
        return connect(args,data,peer,read_inputs(args),persist)
    if action=="requirements":
        data,peer,scope,_ = session or live(args)
        return review.requirements(current(args,data,peer),scope,require_lifecycle=args.require_lifecycle)
    policy = review.trusted(load(args.policy),args.policy_sha256,active=action!="show")
    if action=="bind":
        data,peer,scope,submit = session or live(args)
        plan,receipt = load(args.plan),load(args.registration)
        check(_digest(plan)==pin(args.expected_plan))
        review.validate_request(plan,policy,scope=scope)
        connection = current(args,data,peer)
        check(plan["connection_sha256"]==connection["connection_sha256"])
        review.check_connection(connection,scope,plan)
        owner,lease = load(args.owner),load(args.lease)
        review.lifecycle.verify_lease(plan,receipt,policy,owner,lease,live=True)
        if Path(args.out).exists():
            review.lifecycle.validate_binding(plan,receipt,owner,lease,load(args.out))
        result = submit(dict(action="bind",request=plan,registration=receipt,owner=owner,lease=lease))
        review.lifecycle.validate_binding(plan,receipt,owner,lease,result)
        persist(args.out,result)
        return dict(state="observation-bound",run_id=plan["run_id"],binding_sha256=_digest(result),
                    expires=lease["statement"]["expires"],execution_authorized=False,security_verdict=None)
    if action in ("status","cancel"):
        _,_,scope,submit = session or live(args)
        plan,receipt = load(args.plan),load(args.registration)
        check(_digest(plan)==pin(args.expected_plan))
        review.validate_request(plan,policy,scope=scope)
        review.validate_receipt(plan,receipt)
        response = submit(dict(action=action,request=plan,registration=receipt))
        expected = review.review_status(plan,receipt,response["state"],response["report_sha256"])
        check(canonical(response)==canonical(expected) and (action!="cancel" or expected["state"]=="cancelled"))
        if action=="status":
            from .application_issuer import progress
            artifacts = {k:load(getattr(args,k)) for k in ISSUERS if getattr(args,k)}
            audit = read_local(args.audit_export) if args.audit_export else None
            return dict(expected,review=progress(plan,receipt,policy,expected["state"],artifacts,audit))
        return expected
    if action=="normalize":
        from .application_issuer import normalize
        plan,receipt = load(args.plan),load(args.registration)
        check(_digest(plan)==pin(args.expected_plan))
        audit,index = normalize(plan,receipt,policy,load(args.owner),
            dict(reporter=read_local(args.reporter_record),editor=read_local(args.editor_record)))
        out = Path(args.out)
        provenance = Path(str(args.out)+".sources.json")
        if out.exists():
            check(read_local(out)==canonical(audit))
        persist(provenance,index)
        persist(out,audit)
        return index
    if action=="issuer":
        from .application_issuer import assemble
        plan,registration = load(args.plan),load(args.registration)
        check(_digest(plan)==pin(args.expected_plan))
        def optional(path):
            return load(path) if path else None
        signature = read_local(args.signature).decode("ascii").strip() if args.signature else None
        claims = load(args.claims)
        if args.observation_files:
            check(args.issuer=="examiner" and plan["profile"]==review.lifecycle.PROFILE
                  and not set(claims).intersection({"lease","binding","observations"}))
            lease,binding_path,reporter,editor = args.observation_files
            claims = dict(claims,lease=load(lease),binding=load(binding_path),
                          observations=dict(reporter=load(reporter),editor=load(editor)))
        if args.state_files:
            check(args.issuer=="isolation" and plan["profile"]==review.lifecycle.PROFILE
                  and "lifecycle" not in claims)
            reporter,editor = args.state_files
            claims = dict(claims,lifecycle=dict(reporter=load(reporter),editor=load(editor)))
        output = assemble(args.issuer,claims,plan,registration,policy,
                          owner=optional(args.owner),examiner=optional(args.examiner),
                          audit=optional(args.audit_export),signature=signature)
        persist(args.out,output)
        return dict(issuer=args.issuer,artifact="verified-envelope" if signature is not None else "signing-message",
                    sha256=_digest(output),execution_authorized=False)
    if action in ("plan","start"):
        data,peer,scope,submit = session or live(args)
        connection = current(args,data,peer)
        if action=="plan":
            plan = review.plan(connection,scope,policy)
            save_new(args.plan,plan,compact=True)
            return dict(plan=plan,plan_sha256=_digest(plan))
        plan = load(args.plan)
        review.validate_request(plan,policy,scope=scope)
        check(read_local(args.plan)==canonical(plan) and _digest(plan)==pin(args.expected_plan)
              and plan["connection_sha256"]==connection["connection_sha256"]
              and int(time.time())<plan["valid_until"])
        review.check_connection(connection,scope,plan)
        destination = Path(args.registration)
        if destination.exists():
            review.validate_receipt(plan,load(destination))
        receipt = submit({"registration":plan})
        review.validate_receipt(plan,receipt)
        persist(destination,receipt)
        return dict(state="awaiting-independent-receipts",registration=receipt,execution_authorized=False)
    if action=="collect":
        request = load(args.plan)
        check(_digest(request)==pin(args.expected_plan))
        packet = dict(request=request,registration=load(args.registration),
                      **{k:load(getattr(args,k)) for k in ISSUERS})
        doc = review.report(packet,policy)
        # The examiner binds its independent, local audit export. Never upload those bytes.
        check(sha256(read_local(args.audit_export)).hexdigest()==packet["examiner"]["statement"]["source_sha256"])
        persist(args.report,doc)
    raw = read_local(args.report)
    packet = _json_document(raw)["packet"]
    doc = review.report(packet,policy)
    check(raw==canonical(doc))
    if action=="sync":
        if getattr(args,"sync_report",None) is not None:
            # Compare the exact document we are about to send. Never reopen it
            # between checking the caller's digest and submitting the packet.
            check(_digest(doc)==pin(args.sync_report) and _digest(packet["request"])==pin(args.expected_plan))
        _,_,scope,submit = session or live(args)
        review.validate_request(packet["request"],policy,scope=scope)
        summary = doc["summary"]
        expected = dict(project_id=args.project_id,assessment_id=args.assessment_id,run_id=summary["run_id"],
                        report_sha256=_digest(doc),evidence_sha256=summary["evidence_sha256"])
        ack = Path(str(args.report)+".ack.json")
        if ack.exists():
            check(read_local(ack)==canonical(expected))
        receipt = submit(packet)
        check(canonical(receipt)==canonical(expected))
        persist(ack,receipt)
        return dict(acknowledged=True,receipt=receipt)
    return {k:v for k,v in doc.items() if k!="packet"} | dict(report_sha256=_digest(doc),
        policy_active_at_read=policy["not_before"]<=int(time.time())<policy["expires"])


def main(argv=None):
    parser = argparse.ArgumentParser(prog="supervoid assessment application",description=__doc__,
                                     allow_abbrev=False)
    sub = parser.add_subparsers(dest="action",required=True)
    sub.add_parser("policy-digest",allow_abbrev=False).add_argument("--policy",required=True)
    for name in ("review","connect","requirements","plan","start","bind","status","cancel","normalize","issuer","collect","show","sync"):
        cmd = sub.add_parser(name,allow_abbrev=False)
        def field(*names):
            for item in names:
                cmd.add_argument("--"+item,required=True)
        if name=="requirements":
            cmd.add_argument("--require-lifecycle",action="store_true",
                             help="Require passive observation and lifecycle receipts for manual mappings too")
        if name=="review":
            cmd.add_argument("--directory",default=".",help="Existing private folder for one named review")
            cmd.add_argument("--policy-sha256",help="Digest supplied by the independent policy owner")
            cmd.add_argument("--expected-plan",help="Digest of the exact reviewed plan")
            cmd.add_argument("--confirm-review-only",action="store_true",help="Register and bind evidence only")
            cmd.add_argument("--sync-report",help="Send only this reviewed report digest to this draft")
        if name not in ("review","connect","requirements"):
            field("policy","policy-sha256")
        if name in ("review","connect","requirements","plan","start","bind","status","cancel","sync"):
            field("portal-cert","project-id","assessment-id")
            cmd.add_argument("--portal-port",type=int,required=True)
            cmd.add_argument("--token-stdin",action="store_true")
        if name in ("review","connect","requirements","plan","start","bind"):
            field("application-id")
            cmd.add_argument("--configuration-file",required=name!="review",default="settings.json")
            cmd.add_argument("--tools",help="Local JSON tool catalog")
            cmd.add_argument("--vocabulary",help="Local JSON role aliases")
            if name in ("connect","review"):
                field("release")
                cmd.add_argument("--adapter-id",choices=("native","langgraph-v1"),required=True)
                cmd.add_argument("--review-resource",help="Logical review resource for unscoped operations")
                cmd.add_argument("--accept-proposal",help="Digest of the exact reviewed proposal")
                if name=="connect":
                    cmd.add_argument("--connection",default="connection.json")
                    cmd.add_argument("--manifest",default="application.json")
                    cmd.add_argument("--mapping-review",default="choices.json")
            else:
                field("connection","manifest","mapping-review")
            cmd.add_argument("--environment",choices=("isolated",),required=name!="review",default="isolated")
            source = cmd.add_mutually_exclusive_group(required=name!="review")
            source.add_argument("--python-source")
            source.add_argument("--input-schema")
            cmd.add_argument("--workflow-file")
            cmd.add_argument("--python-symbol")
            cmd.add_argument("--python-kind",choices=("callable","typed-state","discover"))
            cmd.add_argument("--input-rules")
            cmd.add_argument("--baseline")
            cmd.add_argument("--baseline-context")
        if name in ("plan","start","bind","status","cancel","normalize","issuer","collect"):
            field("plan")
        if name in ("start","bind","status","cancel","normalize","issuer","collect"):
            field("registration","expected-plan")
        if name=="bind":
            field("owner","lease","out")
        if name=="status":
            for opt in (*ISSUERS,"audit-export"):
                cmd.add_argument("--"+opt)
        if name=="cancel":
            cmd.add_argument("--confirm-cancel",required=True,action="store_true")
        if name=="start":
            cmd.add_argument("--confirm-review-only",required=True,action="store_true")
        if name=="normalize":
            field("reporter-record","editor-record","owner","out")
        if name=="issuer":
            field("claims","out")
            cmd.add_argument("--issuer",choices=(*ISSUERS,"lease"),required=True)
            inputs = cmd.add_mutually_exclusive_group()
            inputs.add_argument("--observation-files",nargs=4,metavar=("LEASE","BINDING","REPORTER","EDITOR"))
            inputs.add_argument("--state-files",nargs=2,metavar=("REPORTER","EDITOR"))
            for opt in ("owner","examiner","audit-export","signature"):
                cmd.add_argument("--"+opt)
        if name=="collect":
            field(*ISSUERS,"audit-export")
        if name in ("collect","show","sync"):
            field("report")
    args = parser.parse_args(argv)
    if args.action=="review" and not args.input_schema and not args.python_source:
        args.python_source = "workflow.py"
    if hasattr(args,"input_schema") and bool(args.input_schema)!=bool(args.workflow_file):
        parser.error("JSON inputs require a workflow file. Python inputs measure the supplied source.")
    try:
        print(json.dumps(execute(args),indent=2))
        return 0
    except (ImportError,KeyError,TypeError,ValueError,RecursionError,OSError,OverflowError,EOFError):
        if args.action=="review":
            stage = getattr(args,"stage","scope")
            remedy = {
                "scope":"check-portal-access-and-draft",
                "connect":"check-proposal-inputs-and-output-directory",
                "preflight":"refresh-connection-after-changes",
                "policy":"check-independent-policy-and-digest",
                "plan":"check-current-plan-and-approval",
                "start":"check-registration-and-validity-window",
                "status":"check-current-access-and-registration",
                "bind":"verify-owner-lease-and-fresh-stores",
                "binding":"verify-saved-binding-and-receipts",
                "collect":"check-signed-evidence-and-audit",
                "report":"check-original-review-scope",
                "show":"verify-report-and-policy",
                "sync":"preserve-local-report-and-verify-receipt",
            }
            print(json.dumps(dict(state="refused",stage=stage,next_action=remedy.get(stage,"check-review-inputs"),
                                  execution_authorized=False,security_verdict=None)),file=sys.stderr)
            return 2
        print("Application review refused. Check current access, measured files, independent policy, "
              "plan, issuer receipts and output paths. Preserve all existing records.",file=sys.stderr)
        return 2
