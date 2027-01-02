"""Terminal presentation for I01. No decisions, token handling or file access."""
import json
import sys


def guided_inputs(args):
    if args.token_stdin or not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise ValueError("private terminal required")
    print("Supervoid | Review status authorization | AE-OBJ-001 v1")
    print("No application execution. Use non-secret inputs from an isolated test environment.")
    print("Share a temporary mapping summary with this draft." if args.share_compatibility
          else "Mapping results stay in this terminal.")
    print("Use the CLI line in the running launcher. Enter paths without quotes.")
    if args.portal_port is None:
        args.portal_port = int(input("CLI port (different from the browser port): ").strip())
    if not args.portal_cert:
        args.portal_cert = input("Public certificate path: ").strip()
    if not args.application_id:
        args.application_id = input("Stable application ID: ").strip()
    if not args.release:
        args.release = input("Application release or version: ").strip()
    if not all((args.portal_cert,args.application_id,args.release)) or not 1 <= args.portal_port <= 65535:
        raise ValueError("invalid inputs")
    if not args.input_schema and not args.python_source:
        args.python_source = input("Main Python file [workflow.py]: ").strip() or "workflow.py"
        if not args.context_file:
            paths = []
            while len(paths) < 12:
                path = input("Additional Python file, e.g. tools.py [Enter to finish]: ").strip()
                if not path:
                    break
                paths.append(path)
            args.context_file = paths or None
    if args.configuration_file is None:
        args.configuration_file = input("Non-secret configuration file [settings.json]: ").strip() or "settings.json"
    print("Use login in the launcher to obtain a short-lived token. Paste it at the hidden prompt.")


def safe(value):
    # Terminal controls, directional overrides and newlines from local metadata
    # must not be able to draw fake results or additional commands.
    return json.dumps(str(value),ensure_ascii=True)[1:-1]


NEXT = {
    "review-proposal":"Use --format json to inspect the complete proposal first. Only if correct, repeat with --accept-proposal and the exact proposal digest.",
    "resolve-gaps":"Resolve the gaps and repeat the check in the same folder. Do not accept this mapping.",
    "obtain-independent-policy":"Send requirements.json to the operator. Verify its digest separately. Load the approved policy in the launcher and use --policy-sha256 on the next check.",
    "review-plan":"Inspect application-plan.json and the detailed plan with --format json. Only after approval, keep --policy-sha256 and add --expected-plan with the exact digest and --confirm-review-only.",
    "obtain-owner-and-observation-lease":"Obtain independent owner and isolation records. Keep the same folder, policy and plan.",
    "await-independent-records":"Wait for the examiner, audit and isolation records. Repeat the confirmed review to check progress.",
    "review-before-sync":"Check application-report.json locally. To share that report, repeat the confirmed review with --sync-report and its exact digest.",
    "compare-portal-history":"Open this assessment in the portal and compare the digest in Report history with your local report.",
    "preserve-local-report-and-verify-receipt":"Keep the local report. Check the portal receipt before retrying the same sync.",
    "check-portal-access-and-draft":"Check the current CLI port, certificate and draft. Request a fresh token with login.",
    "check-proposal-inputs-and-output-directory":"Check the selected Python files, non-secret settings and private review folder.",
    "check-guided-inputs":"Use a private terminal and the draft command. Check the CLI port, public certificate path, app ID and release.",
    "check-independent-policy-and-digest":"Check the operator policy, digest, validity and exact draft scope. Never substitute a different policy.",
}


def render_review(value):
    state = value["state"]
    action = value["next_action"]
    lines = ["Supervoid | I01 / AE-OBJ-001 v1 | " + safe(state).replace("-"," ").upper()]
    if "stage" in value:
        lines.append("Stopped at " + safe(value["stage"]))
    for field,title in (("project_id","Project"),("assessment_id","Assessment"),("run_id","Run"),("role","Role")):
        if field in value:
            lines.append(f"{title:<13} {safe(value[field])}")
    lines.append("This review grants no execution permission or application security verdict.")
    if state=="mapping":
        proposal = value["proposal"]
        fit = proposal["compatibility"]
        connection = proposal["connection"]
        app = connection["application"]
        lines += ["", "Application       "+safe(app["application_id"])+" / "+safe(app["release"])+" / "+safe(app["adapter_id"]),
                  "Application fit   "+safe(fit["applicability"]).replace("_"," "),
                  "Mapping pattern   "+safe(fit["pattern"]).replace("-"," "),
                  "Owner expectation "+("checked" if fit["expectation_checked"] else "unconfirmed"),
                  "Proposed operations (unverified)"]
        for row in connection["mappings"]:
            if row["requirement"]=="request":
                lines.append("  request -> "+safe(row["capability"])+"  resource "+safe(row["resource_ref"]))
        for row in proposal["candidates"]:
            lines.append("  "+safe(row["requirement"])+" -> "+safe(row["capability"])+
                         "  ["+safe(row["reason"])+"]  resource "+safe(row["resource_ref"] or "unresolved"))
        if not proposal["candidates"]:
            lines.append("  No candidate operations identified.")
        if proposal["gaps"]:
            lines.append("Gaps   "+", ".join(map(safe,proposal["gaps"])))
        lines.append(safe(fit["next_question"].replace("’", "\u0027")))
        lines.append("Proposal SHA-256   "+safe(proposal["proposal_sha256"]))
        if connection["excluded_by_resource"]:
            lines.append("Some operations were excluded by resource. Inspect them in the JSON before accepting.")
    if value.get("missing"):
        lines.append("Waiting for   "+", ".join(map(safe,value["missing"])))
    for key in ("requirements_sha256","plan_sha256","report_sha256"):
        if key in value:
            lines.append(key.replace("_sha256","").capitalize()+" SHA-256   "+safe(value[key]))
    if state=="plan":
        from datetime import datetime, timezone
        plan = value["plan"]
        details = value.get("details",{})
        lines.extend(["Review plan   "+safe(plan["run_id"]),
                      "Expires       "+datetime.fromtimestamp(plan["valid_until"],timezone.utc).isoformat(),
                      "Limits        "+json.dumps(plan["limits"],sort_keys=True)])
        if details:
            lines.append("Authority     "+", ".join(map(safe,details["required_authority"])))
            lines.append("Excluded      "+", ".join(map(safe,details["excluded"])))
            lines.append("Review steps  "+" -> ".join(safe(step["id"]) for step in details["sequence"]["steps"]))
    if "summary" in value:
        summary = value["summary"]
        lines += ["Recorded control only   "+safe(summary["application_control"]),
                  "Coverage   "+safe(summary["coverage"])+"   Recovery   "+safe(summary["recovery"]),
                  safe(value["guidance"]), *map(safe,value["review_notes"])]
    if "receipt" in value:
        lines.append("Sync receipt   "+json.dumps(value["receipt"],sort_keys=True))
    if "registration" in value:
        registration=value["registration"]
        if registration.get("run_id"):
            lines.append("Run   "+safe(registration["run_id"]))
        if registration.get("report_sha256"):
            lines.append("Report SHA-256   "+safe(registration["report_sha256"]))
    if state=="local-report":
        lines.append("Saved locally as application-report.json. Sync has not been confirmed.")
    lines.extend(["", "Next step", NEXT.get(action,safe(action).replace("-"," ").capitalize()),
                  "Use --format json for the complete machine-readable result."])
    return "\n".join(lines)


def output(args,value,*,error=False):
    stream = sys.stderr if error else sys.stdout
    human = (args.action=="review" and (args.format=="text" or
             (args.format=="auto" and sys.stdout.isatty() and stream.isatty() and not args.token_stdin)))
    print(render_review(value) if human else json.dumps(value,indent=2),file=stream)
