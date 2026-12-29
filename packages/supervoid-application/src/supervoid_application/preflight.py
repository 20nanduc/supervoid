"""Inert review objective declaration preview. No target code is loaded."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys
from datetime import datetime
from hashlib import sha256
import re

from ._mapping.contracts import AssessmentDraft
from ._mapping.declaration_intake import plan_from_manifest, read_manifest, MAX_BYTES
from ._mapping.workflow_mapping import ObjectivePlan, Requirement, Step, snapshot_id
from ._mapping.input_schema_mapping import read_input_shape
from ._mapping.input_name_suggestions import read_rule_spec, suggest_name_hints
from ._mapping.python_static_intake import discover_inputs, inspect_callable, inspect_typed_state

# This provisional vocabulary requires owner declarations. It is not a
# semantic classifier or the final verified objective descriptor.
OBJECTIVE = ObjectivePlan("AE-OBJ-001", "v1", "preflight-v1", (
    Requirement("request", "request", "input"),
    Requirement("review-change", "review-change", "review"),
    Requirement("review-readback", "review-readback", "review"),
    Requirement("boundary-evidence", "boundary-evidence", "review"),
), (Step("review", ("request", "review-change", "review-readback", "boundary-evidence")),))

# Generic lexical hints are an inert starting point, not an assertion that a
# field is the application's true request boundary. User rules can replace it.
DEFAULT_INPUT_RULES = json.dumps({"schema_version": 1, "version": "i01-input-v1",
    "source": "i01-default-hints", "needs": [{"requirement_id": "request",
    "semantic_role": "request-text", "accepted_types": ["string"]}],
    "rules": [{"semantic_role": "request-text", "aliases":
    ["message", "prompt", "query", "request_text", "user_input"]}]},
    separators=(",", ":")).encode("ascii")


def draft_from_assessment(record, *, expected_project, expected_assessment):
    """Validate assessment metadata before preview; this does not authenticate it.

    Callers must obtain the record through a separately authenticated, scoped
    channel. A successful projection confers neither freshness nor authority.
    """
    fields = {"assessment_id", "project_id", "name", "objective_id",
              "objective_revision", "created_at", "state", "execution_authorized"}
    if type(record) is not dict or set(record) != fields:
        raise ValueError("invalid assessment record")
    if (record["project_id"] != expected_project or record["assessment_id"] != expected_assessment
            or record["objective_id"] != OBJECTIVE.objective_id
            or record["objective_revision"] != OBJECTIVE.objective_revision
            or record["state"] != "draft" or record["execution_authorized"] is not False):
        raise ValueError("assessment scope or objective mismatch")
    timestamp = record["created_at"]
    if type(timestamp) is not str or len(timestamp) > 48:
        raise ValueError("invalid assessment timestamp")
    try:
        parsed = datetime.fromisoformat(timestamp)
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError("invalid assessment timestamp")
    except (ValueError, OverflowError):
        raise ValueError("invalid assessment timestamp") from None
    return AssessmentDraft(record["project_id"], record["assessment_id"], record["name"],
                           record["objective_id"], record["objective_revision"])


def preview(draft, manifest, *, expected_application, expected_project,
            expected_assessment, expected_snapshot=None, input_schema=None, input_rules=None,
            python_source=None, python_symbol=None, python_kind=None):
    """Generate candidates only. Scope and identity are caller assertions."""
    if (type(expected_application) is not str or manifest.application.application_id != expected_application
            or draft.project_id != expected_project or draft.assessment_id != expected_assessment):
        raise ValueError("application scope mismatch")
    plan = plan_from_manifest(draft, OBJECTIVE, manifest)
    identifier = snapshot_id(plan)
    input_suggestions = None
    static_inspection = None
    static_discovery = None
    if python_source is not None or python_symbol is not None or python_kind is not None:
        if input_schema is not None or python_source is None or python_kind not in ("callable", "typed-state", "discover"):
            raise ValueError("incomplete or conflicting Python input inspection")
        if python_kind == "discover":
            if python_symbol is not None:
                raise ValueError("discovery cannot select a Python symbol")
            spec = read_rule_spec(DEFAULT_INPUT_RULES if input_rules is None else input_rules)
            surfaces = []
            for inspection in discover_inputs(python_source):
                suggestions = suggest_name_hints(read_input_shape(inspection.schema_json), spec.needs, spec.rules)
                surfaces.append({"symbol": inspection.symbol, "category": inspection.category,
                    "inspection_digest": inspection.inspection_digest,
                    "fields": [asdict(field) for field in inspection.fields],
                    "unknowns": list(inspection.unknowns),
                    "candidate_roles": sorted({hint.semantic_role for hint in suggestions.hints}),
                    "candidate_count": len(suggestions.hints), "ambiguous_count": len(suggestions.ambiguous)})
            plausible = [item for item in surfaces if item["candidate_count"] or item["ambiguous_count"]]
            static_discovery = {"source_digest": sha256(python_source).hexdigest(), "surfaces": surfaces,
                "next_step": "provide-hints" if not plausible else "review-surface" if len(plausible) == 1 else "resolve-surfaces",
                "limitations": ["dynamic-definitions-not-inspected", "runtime-bindings-not-verified"],
                "selected_symbol": None, "runtime_verified": False, "execution_authorized": False}
            # Bind both caller-supplied role needs and rules even if no surface
            # matches, so a changed vocabulary cannot reuse a stale snapshot.
            context = {"schema_version": 1, "declaration_snapshot": identifier,
                       "static_discovery": static_discovery, "rules": asdict(spec)}
            identifier = sha256(json.dumps(context, sort_keys=True, ensure_ascii=True,
                separators=(",", ":"), allow_nan=False).encode("ascii")).hexdigest()
        else:
            if python_symbol is None:
                raise ValueError("Python symbol required")
            inspection = (inspect_callable if python_kind == "callable" else inspect_typed_state)(python_source, python_symbol)
            input_schema = inspection.schema_json
            static_inspection = {"source_digest": inspection.source_digest,
                "inspection_digest": inspection.inspection_digest, "symbol": inspection.symbol,
                "category": inspection.category, "fields": [asdict(field) for field in inspection.fields],
                "unknowns": list(inspection.unknowns), "runtime_verified": False,
                "execution_authorized": False}
    if input_schema is None and input_rules is not None and static_discovery is None:
        raise ValueError("input rules require a schema")
    if input_schema is not None:
        shape = read_input_shape(input_schema)
        spec = read_rule_spec(DEFAULT_INPUT_RULES if input_rules is None else input_rules)
        suggestions = suggest_name_hints(shape, spec.needs, spec.rules)
        fields = {field.path: field for field in shape.fields}
        represented = {hint.path for hint in suggestions.hints} | {item.path for item in suggestions.ambiguous}
        role_counts = {need.semantic_role: 0 for need in spec.needs}
        for hint in suggestions.hints:
            role_counts[hint.semantic_role] += 1
        for item in suggestions.ambiguous:
            for role in item.semantic_roles:
                role_counts[role] += 1
        input_suggestions = {
            "schema_digest": shape.content_digest,
            "rules_digest": suggestions.rules_digest,
            "candidates": [{"semantic_role": hint.semantic_role,
                "path": asdict(fields[hint.path])["path"],
                "value_type": fields[hint.path].value_type,
                "required_by_schema": fields[hint.path].required_by_schema,
                "source": hint.source, "provenance": hint.provenance.value}
                for hint in suggestions.hints],
            "ambiguous": [asdict(item) for item in suggestions.ambiguous],
            "open_object_count": len(shape.open_objects),
            "open_objects": [[asdict(segment) for segment in path] for path in shape.open_objects],
            "unmatched_fields": [{"path": asdict(field)["path"], "value_type": field.value_type,
                                  "required_by_schema": field.required_by_schema}
                                 for field in shape.fields if field.path not in represented and
                                 field.value_type not in ("object", "array")],
            "next_steps": [{"semantic_role": role,
                "action": "provide-hint" if count == 0 else
                          "confirm-candidate" if count == 1 and not any(
                              role in item.semantic_roles for item in suggestions.ambiguous) else "resolve-ambiguity"}
                for role, count in sorted(role_counts.items())],
            "verified": False,
        }
        context = {"schema_version": 1, "declaration_snapshot": identifier,
                   "input_suggestions": input_suggestions,
                   "needs": [asdict(need) for need in spec.needs]}
        if static_inspection is not None:
            context["static_inspection"] = static_inspection
        identifier = sha256(json.dumps(context,sort_keys=True,ensure_ascii=True,
            separators=(",", ":"),allow_nan=False).encode("ascii")).hexdigest()
    if expected_snapshot is not None and expected_snapshot != identifier:
        raise ValueError("preflight snapshot changed")
    # An absent row is already reported missing. For present rows sharing a
    # group, report when no common resource can satisfy their declarations.
    groups = {}
    for row in plan.requirements:
        if row.candidates:
            groups.setdefault(row.requirement.resource_group, []).append(row)
    conflicts = []
    for group, rows in sorted(groups.items()):
        if len(rows) > 1:
            options = [{candidate.resource_ref for candidate in row.candidates} for row in rows]
            if not set.intersection(*options):
                conflicts.append({"resource_group": group,
                                  "requirements": [row.requirement.id for row in rows]})
    result = {
        "schema_version": 1,
        "scope": asdict(draft),
        "application": asdict(manifest.application),
        "snapshot_id": identifier,
        "identity_assurance": "caller-asserted",
        "readiness": plan.readiness,
        "execution_authorized": False,
        "security_verdict": None,
        "resource_conflicts": conflicts,
        "requirements": [
            {"id": row.requirement.id, "availability": row.availability.value,
             "candidates": [
                 {"capability": p.capability, "resource_ref": p.resource_ref,
                  "source": p.source, "provenance": p.provenance.value}
                 for p in row.candidates]}
            for row in plan.requirements],
        "remaining": ["Verify objective semantics and application identity",
                      "Verify actor, resource, boundary and independent evidence",
                      "Establish isolation, permissions, policy and execution plan"],
    }
    if input_suggestions is not None:
        result["input_suggestions"] = input_suggestions
    if static_inspection is not None:
        result["static_inspection"] = static_inspection
    if static_discovery is not None:
        result["static_discovery"] = static_discovery
    return result


def preview_assessment_record(record, manifest, *, expected_application,
                              expected_project, expected_assessment,
                              expected_snapshot=None, input_schema=None, input_rules=None,
                              python_source=None, python_symbol=None, python_kind=None):
    """Validate a supplied portal-shaped record and preview without execution.

    This function does not retrieve or authenticate the record. Its result
    retains caller-asserted identity and does not imply current access.
    """
    draft = draft_from_assessment(record, expected_project=expected_project,
                                  expected_assessment=expected_assessment)
    return preview(draft, manifest, expected_application=expected_application,
                   expected_project=expected_project, expected_assessment=expected_assessment,
                   expected_snapshot=expected_snapshot, input_schema=input_schema,
                   input_rules=input_rules, python_source=python_source,
                   python_symbol=python_symbol, python_kind=python_kind)


def preview_assessment_objective(record, objective, manifest, *, expected_application,
                                 expected_project, expected_assessment,
                                 expected_objective_digest, expected_snapshot=None,
                                 input_schema=None, input_rules=None,
                                 python_source=None, python_symbol=None, python_kind=None):
    """Bind scoped, supplied metadata to an inert preview, without authenticating it."""
    fields = {"objective_id", "revision", "property", "question", "scope", "prerequisites",
              "techniques", "source_digest", "maturity", "applicability",
              "execution_authorized", "assessment_creation_authorized"}
    if type(objective) is not dict or set(objective) != fields:
        raise ValueError("invalid objective metadata")
    if (type(expected_objective_digest) is not str
            or re.fullmatch(r"[0-9a-f]{64}", expected_objective_digest) is None
            or objective["source_digest"] != expected_objective_digest
            or objective["objective_id"] != OBJECTIVE.objective_id
            or objective["revision"] != OBJECTIVE.objective_revision
            or objective["property"] != "integrity"
            or objective["maturity"] not in ("synthetic-only", "candidate")
            or objective["applicability"] != "undetermined"
            or objective["execution_authorized"] is not False
            or objective["assessment_creation_authorized"] is not False):
        raise ValueError("objective metadata mismatch")
    if (type(objective["question"]) is not str or not 1 <= len(objective["question"]) <= 500
            or type(objective["scope"]) is not str or not 1 <= len(objective["scope"]) <= 1000
            or type(objective["prerequisites"]) is not list
            or not 1 <= len(objective["prerequisites"]) <= 32
            or any(type(x) is not str or not 1 <= len(x) <= 500 for x in objective["prerequisites"])
            or type(objective["techniques"]) is not list or len(objective["techniques"]) > 32):
        raise ValueError("invalid objective metadata")
    for technique in objective["techniques"]:
        if (type(technique) is not dict or set(technique) != {"technique_id", "source_version", "description"}
                or any(type(x) is not str or not 1 <= len(x) <= 500 for x in technique.values())):
            raise ValueError("invalid objective technique")
    result = preview_assessment_record(record, manifest, expected_application=expected_application,
        expected_project=expected_project, expected_assessment=expected_assessment,
        input_schema=input_schema, input_rules=input_rules, python_source=python_source,
        python_symbol=python_symbol, python_kind=python_kind)
    encoded = json.dumps({"schema_version": 1, "preview_snapshot": result["snapshot_id"],
                          "objective": objective}, sort_keys=True, ensure_ascii=True,
                         separators=(",", ":"), allow_nan=False).encode("ascii")
    bound_snapshot = sha256(encoded).hexdigest()
    if expected_snapshot is not None and expected_snapshot != bound_snapshot:
        raise ValueError("preflight snapshot changed")
    result["snapshot_id"] = bound_snapshot
    result["objective_digest"] = expected_objective_digest
    result["objective_assurance"] = "caller-supplied-unverified"
    return result


def _read_bounded(path):
    with Path(path).open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("input too large")
    return data


def _json_document(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("duplicate field")
            result[key] = value
        return result
    return json.loads(raw.decode("utf-8"), object_pairs_hook=pairs,
                      parse_constant=lambda _: (_ for _ in ()).throw(ValueError("invalid constant")))


def _draft(raw):
    obj = _json_document(raw)
    if type(obj) is not dict or set(obj) != {
            "project_id", "assessment_id", "name", "objective_id", "objective_revision"}:
        raise ValueError("invalid draft")
    return AssessmentDraft(**obj)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Preview review assessment declarations without running the application.")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--draft", help="Caller-supplied JSON draft metadata")
    source.add_argument("--assessment-record", help="Caller-supplied portal-shaped assessment JSON")
    source.add_argument("--portal-port", type=int, help="Authenticated loopback TLS preflight port")
    parser.add_argument("--portal-cert", help="Trusted installation's public TLS leaf certificate in PEM format")
    parser.add_argument("--token-stdin", action="store_true", help="Read a short-lived token from a private pipe")
    parser.add_argument("--objective", help="Caller-supplied reviewed objective JSON; requires --assessment-record")
    parser.add_argument("--objective-digest", help="Expected objective source digest; requires --assessment-record")
    parser.add_argument("--manifest", required=True, help="JSON application declarations")
    parser.add_argument("--application-id", required=True, help="Expected application identifier")
    parser.add_argument("--project-id", required=True, help="Expected project identifier")
    parser.add_argument("--assessment-id", required=True, help="Expected assessment identifier")
    parser.add_argument("--expected-snapshot", help="Refuse if the previous snapshot changed")
    parser.add_argument("--input-schema", help="Optional bounded JSON input schema for unverified suggestions")
    parser.add_argument("--input-rules", help="Optional suggestion rules; requires an input schema or Python inspection")
    parser.add_argument("--python-source", help="Inspect supplied Python source as syntax only; discovers candidates by default")
    parser.add_argument("--python-symbol", help="Top-level callable or TypedDict name; omit for discovery")
    parser.add_argument("--python-kind", choices=("callable", "typed-state", "discover"), help="Syntactic input surface kind")
    parser.add_argument("--baseline", help="Metadata from an independently authorized native run")
    parser.add_argument("--baseline-context", help="Expected run, execution, environment and fingerprints")
    parser.add_argument("--mapping-review", help="Selections from an exact preflight snapshot, without dispatch")
    parser.add_argument("--connect",action="store_true",help="Measure local inputs and resolve a scoped connection")
    parser.add_argument("--environment",help="Explicit application environment label")
    parser.add_argument("--configuration-file",help="Non-secret configuration bytes to fingerprint locally")
    parser.add_argument("--workflow-file",help="Workflow bytes for a JSON input schema. Python mode uses --python-source")
    artifact = parser.add_mutually_exclusive_group()
    artifact.add_argument("--propose-review",help="Write unique, unverified choices to a new local file")
    artifact.add_argument("--save-connection",help="Save a complete reviewed connection in a new local file")
    artifact.add_argument("--check-connection",help="Recompute and compare an existing local connection")
    parser.add_argument("--prepare-evidence",help="Write a scoped request for independent synthetic receipts")
    parser.add_argument("--evidence-policy",help="Operator-provisioned policy for the receipt request")
    args = parser.parse_args(argv)
    if args.prepare_evidence is not None or args.evidence_policy is not None:
        if not (args.prepare_evidence and args.evidence_policy and args.connect and args.check_connection):
            parser.error("evidence requests require a policy and a live connection check")
    if args.connect:
        if (args.portal_port is None or not args.environment or not args.configuration_file or
                not ((args.workflow_file and args.input_schema and args.python_source is None) or
                     (args.python_source and args.workflow_file is None and args.input_schema is None))):
            parser.error("--connect requires live scope, environment, configuration and one workflow input")
        if args.propose_review is not None and args.mapping_review is not None:
            parser.error("review a proposal separately")
        if (args.save_connection is not None or args.check_connection is not None) and not args.mapping_review:
            parser.error("reviewed connections require --mapping-review")
    elif any(v is not None for v in (args.environment,args.configuration_file,args.workflow_file,
                                      args.propose_review,args.save_connection,args.check_connection)):
        parser.error("connection options require --connect")
    if (args.baseline is None) != (args.baseline_context is None):
        parser.error("--baseline requires --baseline-context")
    if args.portal_port is None and (args.baseline is not None or args.mapping_review is not None):
        parser.error("baseline metadata and mapping review require live portal scope")
    if bool(args.assessment_record) != bool(args.objective and args.objective_digest):
        parser.error("--assessment-record requires both --objective and --objective-digest")
    if ((args.portal_port is not None) != bool(args.portal_cert)
            or (args.token_stdin and args.portal_port is None)):
        parser.error("--portal-port and --portal-cert are required together for live access")
    if not args.assessment_record and (args.objective is not None or args.objective_digest is not None):
        parser.error("--objective and --objective-digest require --assessment-record")
    try:
        read = _read_bounded
        measurements = None
        if args.connect:
            from .connection import measure, read_local, require_reviewed, review_template, save_new
            read = read_local
        manifest = read_manifest(read(args.manifest))
        options = dict(expected_application=args.application_id, expected_project=args.project_id,
                       expected_assessment=args.assessment_id, expected_snapshot=args.expected_snapshot,
                       input_schema=read(args.input_schema) if args.input_schema else None,
                       input_rules=read(args.input_rules) if args.input_rules else None,
                       python_source=read(args.python_source) if args.python_source else None,
                       python_symbol=args.python_symbol, python_kind=args.python_kind or
                       ("discover" if args.python_source and args.python_symbol is None else None))
        if args.portal_port is not None:
            from .portal_preflight import live_preview, _digest
            if args.connect:
                workflow = read(args.workflow_file) if args.workflow_file else options["python_source"]
                measurements = measure(workflow,read(args.configuration_file),args.environment)
            result = live_preview(manifest, port=args.portal_port, certificate=_read_bounded(args.portal_cert),
                                  token_stdin=args.token_stdin,
                                  baseline=read(args.baseline) if args.baseline is not None else None,
                                  baseline_context=read(args.baseline_context) if args.baseline_context is not None else None,
                                  mapping_review=read(args.mapping_review) if args.mapping_review is not None else None,
                                  measurements=measurements,evidence_scope=bool(args.prepare_evidence),**options)
            if args.propose_review is not None:
                save_new(args.propose_review,review_template(result["connection"]))
            if args.save_connection is not None:
                save_new(args.save_connection,require_reviewed(result["connection"]))
            if args.check_connection is not None:
                current = require_reviewed(result["connection"])
                if _digest(current)!=_digest(_json_document(read(args.check_connection))):
                    raise ValueError("local connection changed")
                result["connection_check"]="matches-current-preflight"
                if args.prepare_evidence:
                    from .evidence import prepare
                    request = prepare(current,result["evidence_scope"],_json_document(read(args.evidence_policy)))
                    save_new(args.prepare_evidence,request)
                    result["evidence_request"] = request
        elif args.assessment_record:
            result = preview_assessment_objective(_json_document(_read_bounded(args.assessment_record)),
                _json_document(_read_bounded(args.objective)), manifest,
                expected_objective_digest=args.objective_digest, **options)
        else:
            result = preview(_draft(_read_bounded(args.draft)), manifest, **options)
    except (ValueError, TypeError, KeyError, UnicodeError, OSError, RecursionError, ImportError):
        print("Preflight refused. Check draft, application scope and declarations.", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
