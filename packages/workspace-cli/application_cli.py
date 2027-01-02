"""Review application-owned I01 test records. Never imports or starts a target."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import secrets
import sys
import time

from supervoid_application._mapping.contracts import _uuid4
from supervoid_application.connection import measure, read_local, require_reviewed, save_new
from supervoid_application.evidence import ISSUERS, binding, canonical, check, installation, pin
from supervoid_application.evidence_cli import load
from supervoid_application.portal_preflight import (_credential, _digest, _fetch, _preview_retrieved,
                                                   fetch_review)
from supervoid_application.preflight import _json_document, read_manifest
from . import application_review as review, control_grant, review_plan, review_terminal


def live(args, *, expected_installation=None):
    # Once a policy is pinned, reject a different installation or draft
    # before reading a bearer token. Resume can rotate the leaf, never the key.
    if getattr(args,"policy_sha256",None) is not None:
        path = (Path(args.directory)/"application-policy.json" if args.action=="review" else args.policy)
        policy = review.trusted(load(path),args.policy_sha256,active=True)
        check((args.project_id,args.assessment_id)==(policy["project_id"],policy["assessment_id"]))
        check(expected_installation is None or expected_installation==policy["installation_sha256"])
        expected_installation = policy["installation_sha256"]
    cert = read_local(args.portal_cert)
    if expected_installation is not None:
        check(installation(cert)==expected_installation)
    token = _credential(args.token_stdin)
    data,peer = fetch_review(port=args.portal_port,certificate=cert,credential=token,
                             project=args.project_id,assessment=args.assessment_id)
    scope = binding(data["assessment"],data["access_binding"],installation(cert))
    def submit(value, *, compatibility=False):
        challenge = secrets.token_hex(32)
        path = f"/api/v1/projects/{args.project_id}/assessments/{args.assessment_id}/"
        path += "compatibility" if compatibility else "application-reviews"
        raw,destination = _fetch(args.portal_port,cert,path,challenge,False,
                                 submission=canonical(value),credential=token)
        response = _json_document(raw)
        check(destination==peer and set(response)=={"challenge","receipt"} and response["challenge"]==challenge)
        return response["receipt"]
    return data,peer,scope,submit


def share_proposal(args, proposal, session):
    if not getattr(args,"share_compatibility",False):
        return proposal
    _,_,scope,submit = session
    fit = proposal["compatibility"]
    expires = min(int(time.time())+600,proposal["connection"].get("profile",{}).get("valid_until",2**62))
    missing = sorted(k for k in ("request","review-change","review-readback","boundary-evidence")
                     if "missing-"+k in proposal["gaps"])
    summary = dict(pattern=fit["pattern"],applicability=fit["applicability"],
        expectation_checked=fit["expectation_checked"],missing=missing,expires=expires,
        snapshot=proposal["proposal_sha256"],execution_authorized=False,security_verdict=None)
    check(submit(dict(scope_sha256=_digest(scope),summary=summary),compatibility=True)
          ==dict(summary_sha256=_digest(summary)))
    return proposal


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
    from . import application_profile
    options = read_inputs(args)
    if application_profile.enabled(args):
        expected = application_profile.build(args,data,peer,options,reviewed=True)
        for path,value in zip((args.manifest,args.mapping_review,args.connection),expected,strict=True):
            check(read_local(path)==canonical(value))
        return expected[-1]
    manifest = read_manifest(read_local(args.manifest))
    recheck(manifest, data, peer, options, *metadata(args,options))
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


def registration_status(plan, receipt, policy, session, action="status"):
    _,_,scope,submit = session
    review.validate_request(plan,policy,scope=scope)
    review.validate_receipt(plan,receipt)
    inspect = action=="status" and plan["profile"]==review.lifecycle.PROFILE
    response = submit(dict(action="inspect" if inspect else action,request=plan,registration=receipt))
    expected = review.review_status(plan,receipt,response["state"],response["report_sha256"])
    if inspect:
        review.lifecycle.inspect_reservation(plan,receipt,response["reservation"])
        expected["reservation"] = response["reservation"]
        if "authority_key" in policy:
            claims = response["claims"]
            check(type(claims) is dict and set(claims)<=set(review.ROLES))
            expected["claims"] = {r:control_grant.result(plan,r,c["grant_sha256"],c["claimed_at"],c["expires"])
                                  for r,c in claims.items()}
    check(canonical(response)==canonical(expected) and (action!="cancel" or expected["state"]=="cancelled"))
    return expected


def capture_wait(reservation):
    if reservation is not None and reservation["captures"]:
        for role in review.ROLES:
            row = reservation["captures"].get(role)
            if row is None:
                return "missing-observation","check-existing-records-only",role
            if row["closed"] is None:
                return "closure-unconfirmed","preserve-records-and-reconcile-close",role


def collect_document(args, policy):
    request = load(args.plan)
    check(_digest(request)==pin(args.expected_plan))
    packet = dict(request=request,registration=load(args.registration),
                  **{k:load(getattr(args,k)) for k in ISSUERS})
    doc = review.report(packet,policy)
    # The examiner binds its independent, local audit export. Never upload those bytes.
    check(sha256(read_local(args.audit_export)).hexdigest()==packet["examiner"]["statement"]["source_sha256"])
    return doc


def replay_document(path, policy):
    raw = read_local(path)
    doc = review.report(_json_document(raw)["packet"],policy)
    check(raw==canonical(doc))
    return doc


def check_selection(doc, run_id, expected_report):
    check(doc["summary"]["run_id"]==_uuid4(run_id) and _digest(doc)==pin(expected_report))


def recover_report(args, policy, session):
    """Reconstruct a synchronized report from its signed evidence, never a caller verdict."""
    run = _uuid4(args.run_id)
    digest = pin(args.expected_report)
    check((args.project_id,args.assessment_id)==(policy["project_id"],policy["assessment_id"]))
    target = Path(args.report).absolute()
    check(target.parent.is_dir() and all(not p.is_symlink() and not p.is_junction()
                                        for p in (target,*target.parents)))
    if target.exists():
        check_selection(replay_document(target,policy),run,digest)
    _,_,scope,submit = session or live(args,expected_installation=policy["installation_sha256"])
    check(scope=={k:policy[k] for k in review.SCOPE})
    response = submit(dict(action="recover-report",run_id=run,report_sha256=digest,policy_sha256=_digest(policy)))
    review.exact(response,("packet","report_sha256"))
    check(response["report_sha256"]==digest)
    doc = review.report(response["packet"],policy,scope=scope)
    check_selection(doc,run,digest)
    persist(target,doc)
    return dict(describe(doc,policy),state="recovered",portal_state_checked=True)


def send_document(args, session, doc, policy):
    packet = doc["packet"]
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


def describe(doc, policy):
    return {k:v for k,v in doc.items() if k!="packet"} | dict(report_sha256=_digest(doc),
        policy_active_at_read=policy["not_before"]<=int(time.time())<policy["expires"])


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

    def finish(policy, plan, *, saved=False):
        # Work on one immutable snapshot. Inspect the live registration after
        # verifying the local evidence. Sync repeats the checks atomically.
        args.stage = "report" if saved else "collect"
        if saved:
            doc = replay_document(files["report"],policy)
        else:
            doc = collect_document(argparse.Namespace(**(vars(args)|files)),policy)
        packet = doc["packet"]
        check(canonical(packet["request"])==canonical(plan))
        if not saved:
            examined = packet["examiner"]["statement"]
            check(load(files["out"])==examined["binding"] and load(files["lease"])==examined["lease"])
        args.stage = "status"
        current_status = registration_status(plan,packet["registration"],policy,session)
        state = current_status["state"]
        if state=="cancelled":
            return result(state,"preserve-records",registration=current_status)
        reservation = current_status["reservation"]
        wait = capture_wait(reservation)
        if wait:
            return result(*wait[:2],role=wait[2],registration=current_status)
        args.stage = "capture"
        review.lifecycle.match_records(reservation,packet,historical=state=="synchronized")
        if state=="synchronized":
            check(current_status["report_sha256"]==_digest(doc))
        if not saved:
            persist(files["report"],doc)
        if args.sync_report is not None:
            args.stage = "sync"
            return result("synchronized","compare-portal-history",
                          **send_document(argparse.Namespace(**(vars(args)|files)),session,doc,policy))
        if state=="synchronized":
            return result(state,"compare-portal-history",**describe(doc,policy))
        return result("local-report","review-before-sync",**describe(doc,policy))

    # An old transport leaf is never accepted for new mapping or binding.
    # A complete signed packet may be reconciled on the same installation.
    saved = present("report")
    if args.recover_records:
        check(args.confirm_review_only and not saved and args.accept_proposal is None)
        check(all(present(k) for k in ("registration","out","lease","audit_export",*ISSUERS)))
    if saved or args.recover_records:
        args.stage = "report"
        check(args.policy_sha256 and args.expected_plan)
        policy = review.trusted(load(files["policy"]),args.policy_sha256,active=True)
        plan = load(files["plan"])
        check(_digest(plan)==pin(args.expected_plan) and plan["profile"]==review.lifecycle.PROFILE)
        review.validate_request(plan,policy,scope=scope)
        connection = load(files["connection"])
        app = connection["application"]
        check(app["application_id"]==args.application_id and app["release"]==args.release
              and app["adapter_id"]==args.adapter_id
              and connection["connection_sha256"]==plan["connection_sha256"])
        if args.review_resource is not None:
            check(_digest(args.review_resource)==plan["resource_sha256"])
        review.check_connection(connection,scope,policy)
        return finish(policy,plan,saved=saved)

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
        args.stage = "requirements"
        persist(root/"requirements.json",required)
        return result("mapping-reviewed","obtain-independent-policy",requirements=required,
                      requirements_sha256=_digest(required))
    args.stage = "policy"
    policy = review.trusted(load(files["policy"]),args.policy_sha256,active=True)
    review.check_connection(connection,scope,policy)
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
        return result("plan","review-plan",**review_plan.preview(plan,policy,connection))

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
        status = step("status",owner=None,examiner=None,isolation=None,audit_export=None)
        if status["state"] in ("cancelled","synchronized"):
            return result(status["state"],status["review"]["next_action"],registration=status)
    args.stage = "binding"
    owner,lease,receipt = (load(files[k]) for k in ("owner","lease","registration"))
    support = review.lifecycle.verify_lease(plan,receipt,policy,owner,lease)
    bound = load(files["out"])
    review.lifecycle.validate_binding(plan,receipt,owner,lease,bound)
    review.lifecycle.match_reservation(status["reservation"],owner,lease,bound)
    if "runtime_keys" in policy and state=="pending" and int(time.time())<support["expires"]:
        captures = status["reservation"]["captures"]
        for role in review.ROLES:
            if role not in captures:
                action = "check-independent-host" if role in status["claims"] else "request-hosted-test"
                return result("observation-bound",action,role=role,registration=status)
            if captures[role]["closed"] is None:
                break
    wait = capture_wait(status["reservation"])
    if wait:
        return result(*wait[:2],role=wait[2],registration=status)
    missing = [files[k].name for k in ("audit_export","examiner","isolation") if not present(k)]
    if missing:
        if present("examiner") and present("audit_export"):
            from .application_issuer import progress
            progress(plan,receipt,policy,state,dict(owner=owner,examiner=load(files["examiner"])),
                     read_local(files["audit_export"]))
        return result("observation-bound","check-existing-receipts-only" if int(time.time())>=support["expires"]
                      else "await-independent-records",missing=missing,run_id=plan["run_id"])
    return finish(policy,plan)


def execute(args, *, session=None):
    action = args.action
    if action=="inventory":
        data = review_plan.inventory()
        digest = _digest(data)
        save_new(args.out,review_plan.signing_message(digest),compact=True)
        return dict(inventory=data,inventory_sha256=digest,execution_authorized=False)
    if action=="review":
        return advance(args,session or live(args))
    if action in ("prepare-policy","policy-digest"):
        if action=="prepare-policy":
            # Offline operator action. Only the independent public issuer
            # configuration and validity window may be added to the export.
            required = load(args.requirements)
            check(_digest(required)==pin(args.expected_requirements))
            settings = load(args.issuer_settings)
            allowed = ("keys","not_before","expires")
            if "publisher" in settings:
                allowed += ("publisher",)
            if "authority_key" in settings:
                allowed += ("authority_key",)
            if "runtime_keys" in settings:
                allowed += ("runtime_keys",)
            review.exact(settings,allowed)
            check(not {"publisher","authority_key","runtime_keys"}.intersection(required))
            if "planning" in required:
                review_plan.current_inventory(required)
            check(not set(required).intersection(settings))
            policy = required | settings
            review.validate_policy(policy)
            check(policy["expires"]>int(time.time()))
            persist(args.out,policy)
        else:
            policy = load(args.policy)
            review.validate_policy(policy)
        return dict(policy_sha256=_digest(policy),project_id=policy["project_id"],
                    assessment_id=policy["assessment_id"],expires=policy["expires"],
                    execution_authorized=False)
    if action=="connect":
        from .auto_connect import connect
        session = session or live(args)
        data,peer,_,_ = session
        proposal = connect(args,data,peer,read_inputs(args),persist)
        if args.accept_proposal is None:
            return share_proposal(args,proposal,session)
        return proposal
    if action=="requirements":
        data,peer,scope,_ = session or live(args)
        return review.requirements(current(args,data,peer),scope,require_lifecycle=args.require_lifecycle)
    policy = review.trusted(load(args.policy),args.policy_sha256,active=action!="show")
    if action=="recover-report":
        return recover_report(args,policy,session)
    if action in ("bind","control-message","reserve-control","run"):
        data,peer,scope,submit = session or live(args)
        plan,receipt = load(args.plan),load(args.registration)
        check(_digest(plan)==pin(args.expected_plan))
        review.validate_request(plan,policy,scope=scope)
        connection = current(args,data,peer)
        check(plan["connection_sha256"]==connection["connection_sha256"])
        review.check_connection(connection,scope,policy)
        owner,lease = load(args.owner),load(args.lease)
        review.lifecycle.verify_lease(plan,receipt,policy,owner,lease,live=True)
        if action!="bind":
            check("authority_key" in policy)
            bound = load(args.binding)
            context = (plan,receipt,policy,owner,lease,bound,args.role)
            if action=="control-message":
                state = registration_status(plan,receipt,policy,(data,peer,scope,submit))
                check(state["state"]=="pending" and args.role not in state["claims"])
                review.lifecycle.match_reservation(state["reservation"],owner,lease,bound)
                captures = state["reservation"]["captures"]
                check(args.role not in captures)
                if args.role=="editor":
                    check("reporter" in state["claims"] and "reporter" in captures
                          and captures["reporter"]["closed"] is not None)
                message = control_grant.statement(*context)
                save_new(args.out,message,compact=True)
                return dict(state="unsigned",message_sha256=_digest(message),expires=message["expires"],
                            role=args.role,execution_authorized=False)
            check((action=="run")==("runtime_keys" in policy))
            if action=="run":
                check(args.confirm_hosted_test is True)
            grant = load(args.grant)
            claims = control_grant.verify(grant,*context)
            result = submit(dict(action=action,request=plan,registration=receipt,owner=owner,lease=lease,
                                 binding=bound,role=args.role,digest=_digest(grant)))
            check(result["claimed_at"]>=claims["issued"] and canonical(result)==canonical(
                control_grant.result(plan,args.role,_digest(grant),result["claimed_at"],claims["expires"])))
            if action=="run":
                return dict(result,state="requested",next_action="check-independent-host",
                            grant_sha256=_digest(grant))
            return result
        if Path(args.out).exists():
            review.lifecycle.validate_binding(plan,receipt,owner,lease,load(args.out))
        result = submit(dict(action="bind",request=plan,registration=receipt,owner=owner,lease=lease))
        review.lifecycle.validate_binding(plan,receipt,owner,lease,result)
        persist(args.out,result)
        return dict(state="observation-bound",run_id=plan["run_id"],binding_sha256=_digest(result),
                    expires=lease["statement"]["expires"],execution_authorized=False,security_verdict=None)
    if action in ("status","cancel"):
        plan,receipt = load(args.plan),load(args.registration)
        check(_digest(plan)==pin(args.expected_plan))
        expected = registration_status(plan,receipt,policy,session or live(args),action)
        if action=="status":
            from .application_issuer import progress
            artifacts = {k:load(getattr(args,k)) for k in ISSUERS if getattr(args,k)}
            audit = read_local(args.audit_export) if args.audit_export else None
            advisory = progress(plan,receipt,policy,expected["state"],artifacts,audit)
            wait = capture_wait(expected.get("reservation"))
            if wait and expected["state"] in ("pending","window-closed"):
                advisory.update(next_action=wait[1],role=wait[2])
            elif "reservation" in expected and "examiner" in artifacts:
                examined = artifacts["examiner"]["statement"]
                reservation = expected["reservation"]
                review.lifecycle.match_reservation(reservation,artifacts["owner"],examined["lease"],
                                                   examined["binding"])
                for role,row in reservation["captures"].items():
                    check(row["digest"]==_digest(examined["observations"][role]))
                if "isolation" in artifacts:
                    review.lifecycle.match_records(reservation,artifacts)
            return dict(expected,review=advisory)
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
            result = review_plan.preview(plan,policy,connection)
            save_new(args.plan,plan,compact=True)
            return result
        check(args.confirm_review_only is True)
        plan = load(args.plan)
        review.validate_request(plan,policy,scope=scope)
        check(read_local(args.plan)==canonical(plan) and _digest(plan)==pin(args.expected_plan)
              and plan["connection_sha256"]==connection["connection_sha256"]
              and int(time.time())<plan["valid_until"])
        review.check_connection(connection,scope,policy)
        destination = Path(args.registration)
        if destination.exists():
            review.validate_receipt(plan,load(destination))
        receipt = submit({"registration":plan})
        review.validate_receipt(plan,receipt)
        persist(destination,receipt)
        return dict(state="awaiting-independent-receipts",registration=receipt,execution_authorized=False)
    if action=="collect":
        persist(args.report,collect_document(args,policy))
    doc = replay_document(args.report,policy)
    if action=="show" and (getattr(args,"run_id",None) is not None or getattr(args,"expected_report",None) is not None):
        check_selection(doc,args.run_id,args.expected_report)
    if action=="sync":
        return send_document(args,session,doc,policy)
    return dict(describe(doc,policy),portal_state_checked=False)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="supervoid assessment application",description=__doc__,
                                     allow_abbrev=False)
    sub = parser.add_subparsers(dest="action",required=True)
    sub.add_parser("policy-digest",allow_abbrev=False).add_argument("--policy",required=True)
    inventory = sub.add_parser("inventory",allow_abbrev=False,
        help="Inspect the pinned I01 catalog and export the exact signing message")
    inventory.add_argument("--out",required=True)
    prepare = sub.add_parser("prepare-policy",allow_abbrev=False,
        help="Combine reviewed scope with independent public issuer settings offline")
    for field_name in ("requirements","expected-requirements","issuer-settings","out"):
        prepare.add_argument("--"+field_name,required=True)
    for name in ("review","connect","requirements","plan","start","bind","control-message","reserve-control","run","status","cancel","normalize","issuer","collect","show","sync","recover-report"):
        cmd = sub.add_parser(name,allow_abbrev=False,**(dict(
            help="Start here with the command in Agent integration",
            description="Check one named draft, inspect local mappings and review independent records. "
                        "Copy the scoped command from Agent integration. No target is invoked.",
            epilog="Use --guided in a private terminal or provide --portal-port, --portal-cert, "
                   "--application-id and --release. Supply tokens only at the hidden prompt or via --token-stdin."
        ) if name=="review" else {}))
        def field(*names):
            for item in names:
                prompted = name=="review" and item in ("portal-cert","application-id","release")
                cmd.add_argument("--"+item,required=not prompted)
        if name=="run":
            cmd.add_argument("--confirm-hosted-test",action="store_true",required=True,
                help="Request one approved disposable control from the independent host. No target import.")
        if name=="requirements":
            cmd.add_argument("--require-lifecycle",action="store_true",
                             help="Require passive observation and lifecycle receipts for manual mappings too")
        if name=="review":
            cmd.add_argument("--guided",action="store_true",help="Prompt for local connection details and files in a private terminal")
            cmd.add_argument("--format",choices=("auto","text","json"),default="auto",
                             help="Readable in a terminal, JSON for pipes and --token-stdin")
            cmd.add_argument("--directory",default=".",help="Existing private folder for one named review")
            cmd.add_argument("--policy-sha256",help="Digest supplied by the independent policy owner")
            cmd.add_argument("--expected-plan",help="Digest of the exact reviewed plan")
            cmd.add_argument("--confirm-review-only",action="store_true",help="Register and bind evidence only")
            cmd.add_argument("--sync-report",help="Send only this reviewed report digest to this draft")
            cmd.add_argument("--recover-records",action="store_true",
                             help="Reconcile already signed records after restart. No mapping, start or bind.")
        if name not in ("review","connect","requirements"):
            field("policy","policy-sha256")
        if name in ("review","connect","requirements","plan","start","bind","control-message","reserve-control","run","status","cancel","sync","recover-report"):
            field("portal-cert","project-id","assessment-id")
            cmd.add_argument("--portal-port",type=int,required=name!="review")
            cmd.add_argument("--token-stdin",action="store_true")
        if name in ("review","connect","requirements","plan","start","bind","control-message","reserve-control","run"):
            field("application-id")
            cmd.add_argument("--configuration-file",required=name!="review")
            cmd.add_argument("--tools",help="Local JSON tool catalog")
            cmd.add_argument("--context-file",action="append",help="Additional local Python operation file, repeat up to 12 times")
            cmd.add_argument("--client-advice",help="Optional scoped mapping suggestions from the client-owned metered model")
            cmd.add_argument("--fact-key",help="Independent capability examiner public key for this profile")
            cmd.add_argument("--compatibility-facts",help="Current examiner-signed capability statement")
            cmd.add_argument("--vocabulary",help="Local JSON role aliases")
            if name in ("connect","review"):
                field("release")
                cmd.add_argument("--adapter-id",choices=("native","langgraph-v1"),required=True)
                cmd.add_argument("--share-compatibility",action="store_true",
                    help="Show a minimal, advisory compatibility summary on this local draft for up to ten minutes")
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
            cmd.add_argument("--profile",help="Local versioned application profile for scoped evidence review")
            cmd.add_argument("--environment-record",help="Local application environment inventory to fingerprint")
            cmd.add_argument("--model-config",help="Local model configuration to fingerprint without importing")
            cmd.add_argument("--owner-key",help="Independently trusted public Ed25519 key, lowercase hex")
            cmd.add_argument("--expectation",help="Owner-signed I01 rule, separate from assessment permission")
            cmd.add_argument("--input-template",help="Explicit JSON values with an empty request field")
            cmd.add_argument("--corrections",help="Snapshot-bound choices for ambiguous operations only")
            cmd.add_argument("--previous-connection",help="Optional same-scope local comparison, never proof")
            cmd.add_argument("--observed-at",type=int,help="UTC epoch seconds of the existing passive baseline")
        if name in ("plan","start","bind","control-message","reserve-control","run","status","cancel","normalize","issuer","collect"):
            field("plan")
        if name in ("start","bind","control-message","reserve-control","run","status","cancel","normalize","issuer","collect"):
            field("registration","expected-plan")
        if name in ("control-message","reserve-control","run"):
            field("owner","lease","binding","out" if name=="control-message" else "grant")
            cmd.add_argument("--role",required=True,choices=review.ROLES)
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
        if name in ("collect","show","sync","recover-report"):
            field("report")
        if name in ("show","recover-report"):
            cmd.add_argument("--run-id",required=name=="recover-report")
            cmd.add_argument("--expected-report",required=name=="recover-report",help="Exact canonical report SHA-256")
    from .application_profile import ProfileError
    args = parser.parse_args(argv)
    if hasattr(args,"input_schema") and bool(args.input_schema)!=bool(args.workflow_file):
        parser.error("JSON inputs require a workflow file. Python inputs measure the supplied source.")
    try:
        if args.action=="review":
            if args.guided:
                if args.token_stdin or not (sys.stdin.isatty() and sys.stdout.isatty()):
                    parser.error("--guided requires a private terminal and cannot use --token-stdin")
                args.stage = "setup"
                from contextlib import redirect_stdout
                with redirect_stdout(sys.stderr):
                    review_terminal.guided_inputs(args)
                args.stage = "scope"
            elif not all((args.portal_port,args.portal_cert,args.application_id,args.release)):
                parser.error("provide --portal-port, --portal-cert, --application-id and --release or use --guided")
            if not args.input_schema and not args.python_source:
                args.python_source = "workflow.py"
            if args.configuration_file is None:
                args.configuration_file = "settings.json"
        review_terminal.output(args,execute(args))
        return 0
    except ProfileError as exc:
        review_terminal.output(args,dict(state="refused",stage=getattr(args,"stage",args.action),
                              next_action=str(exc),execution_authorized=False,security_verdict=None),error=True)
        return 2
    except (ImportError,KeyError,TypeError,ValueError,RecursionError,OSError,OverflowError,EOFError):
        if args.action=="review":
            stage = getattr(args,"stage","scope")
            remedy = {
                "setup":"check-guided-inputs",
                "scope":"check-portal-access-and-draft",
                "connect":"check-proposal-inputs-and-output-directory",
                "preflight":"refresh-connection-after-changes",
                "requirements":"preserve-and-check-existing-requirements",
                "policy":"check-independent-policy-and-digest",
                "plan":"check-current-plan-and-approval",
                "start":"check-registration-and-validity-window",
                "status":"check-current-access-and-registration",
                "bind":"verify-owner-lease-and-fresh-stores",
                "binding":"verify-saved-binding-and-receipts",
                "capture":"preserve-and-compare-independent-observations",
                "collect":"check-signed-evidence-and-audit",
                "report":"check-original-review-scope",
                "show":"verify-report-and-policy",
                "sync":"preserve-local-report-and-verify-receipt",
            }
            review_terminal.output(args,dict(state="refused",stage=stage,next_action=remedy.get(stage,"check-review-inputs"),
                                  execution_authorized=False,security_verdict=None),error=True)
            return 2
        print("Application review refused. Check current access, measured files, independent policy, "
              "plan, issuer receipts and output paths. Preserve all existing records.",file=sys.stderr)
        return 2
