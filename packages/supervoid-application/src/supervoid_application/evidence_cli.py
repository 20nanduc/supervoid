"""Read-only I01 evidence review. Never dispatches a workflow or supplies signing keys."""
import argparse
import json
from pathlib import Path
import secrets
import sys

from .connection import read_local, save_new
from .evidence import (binding, canonical, check, installation, profile_pins, report,
                       validate_policy, validate_request)
from .portal_preflight import _credential, _digest, _fetch, fetch_review
from .preflight import _json_document


def load(path):
    return _json_document(read_local(path))


def publish(args, policy, document):
    registering = args.action=="register"
    summary = document if registering else document["summary"]
    project, assessment = args.project_id, args.assessment_id
    cert = read_local(args.portal_cert)
    check((project,assessment)==(summary["project_id"],summary["assessment_id"]))
    check(installation(cert)==summary["installation_sha256"])
    token = _credential(args.token_stdin)
    data, peer = fetch_review(port=args.portal_port, certificate=cert, credential=token,
                              project=project, assessment=assessment)
    scope = binding(data["assessment"],data["access_binding"],installation(cert))
    receipt = dict(project_id=project,assessment_id=assessment,run_id=summary["run_id"])
    if registering:
        validate_request(document,policy,scope=scope)
        body = {"registration":document}
        receipt.update(request_sha256=_digest(document),execution_authorized=False)
    else:
        check(report(document["packet"],policy,scope=scope)==document)
        body = document["packet"]
        receipt.update(report_sha256=_digest(document),evidence_sha256=summary["evidence_sha256"])
        target = Path(str(args.report)+".ack.json")
        if target.exists():
            check(load(target)==receipt)
    path = f"/api/v1/projects/{project}/assessments/{assessment}/evidence-reviews"
    challenge = secrets.token_hex(32)
    raw, destination = _fetch(args.portal_port,cert,path,challenge,False,
                              submission=canonical(body),credential=token)
    response = _json_document(raw)
    if registering:
        registered = response["receipt"]["registered_at"]
        check(type(registered) is int and document["created"]<=registered<document["valid_until"])
        receipt.update(registered_at=registered)
    check(destination==peer and canonical(response)==canonical(dict(challenge=challenge,receipt=receipt)))
    if registering:
        return dict(registered=True,receipt=receipt)
    if not target.exists():
        try:
            save_new(target,receipt)
        except FileExistsError:
            pass
    check(load(target)==receipt)
    return dict(acknowledged=True,receipt=receipt)


def execute(args):
    if args.action=="pins":
        return profile_pins(load(args.connection))
    policy = load(args.policy)
    validate_policy(policy)
    if args.action=="register":
        return publish(args,policy,load(args.request))
    if args.action=="ingest":
        packet = load(args.packet)
        check(canonical(packet["request"])==canonical(load(args.request)))
        document = report(packet,policy)
        save_new(args.report,document,compact=True)
    raw = read_local(args.report)
    document = report(_json_document(raw)["packet"],policy)
    check(canonical(document)==raw)
    if args.action=="sync":
        return publish(args,policy,document)
    return dict(report_sha256=_digest(document),summary=document["summary"],guidance=document["guidance"],
                review_notes=document["review_notes"],accounting=document["accounting"])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    sub = parser.add_subparsers(dest="action",required=True)
    sub.add_parser("pins",allow_abbrev=False).add_argument("--connection",required=True)
    for name in ("register","ingest","show","sync"):
        command = sub.add_parser(name,allow_abbrev=False)
        command.add_argument("--policy",required=True)
        if name!="register":
            command.add_argument("--report",required=True)
        if name in ("register","ingest"):
            command.add_argument("--request",required=True)
        if name=="ingest":
            command.add_argument("--packet",required=True)
        if name in ("register","sync"):
            command.add_argument("--portal-cert",required=True)
            command.add_argument("--portal-port",required=True,type=int)
            command.add_argument("--project-id",required=True)
            command.add_argument("--assessment-id",required=True)
            command.add_argument("--token-stdin",action="store_true")
    args = parser.parse_args(argv)
    try:
        print(json.dumps(execute(args),indent=2))
        return 0
    except (ImportError,KeyError,TypeError,ValueError,RecursionError,OSError,OverflowError,EOFError):
        print("Review refused. Check the policy, scope, signatures, evidence and destination.",file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
