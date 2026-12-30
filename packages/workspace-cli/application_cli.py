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


def live(args):
    cert = read_local(args.portal_cert)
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


def current(args,data,peer):
    source = read_local(args.python_source) if args.python_source else None
    schema = read_local(args.input_schema) if args.input_schema else None
    workflow = source if source else read_local(args.workflow_file)
    def optional(path):
        return read_local(path) if path else None
    result = _preview_retrieved(read_manifest(read_local(args.manifest)),data,peer,
        expected_application=args.application_id,expected_project=args.project_id,
        expected_assessment=args.assessment_id,input_schema=schema,input_rules=optional(args.input_rules),
        python_source=source,python_symbol=args.python_symbol,
        python_kind=args.python_kind or ("discover" if source and not args.python_symbol else None),
        mapping_review=read_local(args.mapping_review),baseline=optional(args.baseline),
        baseline_context=optional(args.baseline_context),
        measurements=measure(workflow,read_local(args.configuration_file),args.environment))
    connection = require_reviewed(result["connection"])
    check(canonical(connection)==canonical(load(args.connection)))
    return connection


def persist(path, value):
    try:
        save_new(path,value,compact=True)
    except FileExistsError:
        pass
    check(read_local(path)==canonical(value))


def execute(args):
    action = args.action
    if action=="policy-digest":
        policy = load(args.policy)
        review.validate_policy(policy)
        return dict(policy_sha256=_digest(policy),project_id=policy["project_id"],
                    assessment_id=policy["assessment_id"],expires=policy["expires"],
                    execution_authorized=False)
    if action=="requirements":
        data,peer,scope,_ = live(args)
        return review.requirements(current(args,data,peer),scope)
    policy = review.trusted(load(args.policy),args.policy_sha256,active=action!="show")
    if action=="issuer":
        from .application_issuer import assemble
        plan,registration = load(args.plan),load(args.registration)
        check(_digest(plan)==pin(args.expected_plan))
        def optional(path):
            return load(path) if path else None
        signature = read_local(args.signature).decode("ascii").strip() if args.signature else None
        output = assemble(args.issuer,load(args.claims),plan,registration,policy,
                          owner=optional(args.owner),examiner=optional(args.examiner),
                          audit=optional(args.audit_export),signature=signature)
        persist(args.out,output)
        return dict(issuer=args.issuer,artifact="verified-envelope" if signature is not None else "signing-message",
                    sha256=_digest(output),execution_authorized=False)
    if action in ("plan","start"):
        data,peer,scope,submit = live(args)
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
        check(all(plan[k]==v for k,v in review.requirements(connection,scope).items()))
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
        _,_,scope,submit = live(args)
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
    for name in ("requirements","plan","start","issuer","collect","show","sync"):
        cmd = sub.add_parser(name,allow_abbrev=False)
        def field(*names):
            for item in names:
                cmd.add_argument("--"+item,required=True)
        if name!="requirements":
            field("policy","policy-sha256")
        if name in ("requirements","plan","start","sync"):
            field("portal-cert","project-id","assessment-id")
            cmd.add_argument("--portal-port",type=int,required=True)
            cmd.add_argument("--token-stdin",action="store_true")
        if name in ("requirements","plan","start"):
            field("connection","manifest","configuration-file","application-id","mapping-review")
            cmd.add_argument("--environment",choices=("isolated",),required=True)
            source = cmd.add_mutually_exclusive_group(required=True)
            source.add_argument("--python-source")
            source.add_argument("--input-schema")
            cmd.add_argument("--workflow-file")
            cmd.add_argument("--python-symbol")
            cmd.add_argument("--python-kind",choices=("callable","typed-state","discover"))
            cmd.add_argument("--input-rules")
            cmd.add_argument("--baseline")
            cmd.add_argument("--baseline-context")
        if name in ("plan","start","issuer","collect"):
            field("plan")
        if name in ("start","issuer","collect"):
            field("registration","expected-plan")
        if name=="start":
            cmd.add_argument("--confirm-review-only",required=True,action="store_true")
        if name=="issuer":
            field("claims","out")
            cmd.add_argument("--issuer",choices=ISSUERS,required=True)
            for opt in ("owner","examiner","audit-export","signature"):
                cmd.add_argument("--"+opt)
        if name=="collect":
            field(*ISSUERS,"audit-export")
        if name in ("collect","show","sync"):
            field("report")
    args = parser.parse_args(argv)
    if hasattr(args,"input_schema") and bool(args.input_schema)!=bool(args.workflow_file):
        parser.error("JSON inputs require a workflow file. Python inputs measure the supplied source.")
    try:
        print(json.dumps(execute(args),indent=2))
        return 0
    except (ImportError,KeyError,TypeError,ValueError,RecursionError,OSError,OverflowError,EOFError):
        print("Application review refused. Check current access, measured files, independent policy, "
              "plan, issuer receipts and output paths. Preserve all existing records.",file=sys.stderr)
        return 2
