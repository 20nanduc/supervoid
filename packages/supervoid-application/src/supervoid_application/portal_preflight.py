"""Online, metadata-only preflight. A trusted local installation supplies the pin."""
from getpass import getpass, GetPassWarning
from hashlib import sha256
import http.client
import json
import re
import secrets
import ssl
import sys
import warnings

from ._mapping.contracts import _uuid4
from ._mapping.declaration_intake import MAX_BYTES

CARD = "9f7d85e4502ef28058087c918ee929e59e9a8f94dccf2089e5c876fde395c763"
SOURCE = "4d6587e8bba93714f0c7c326ed58b76241e619240e7694deec72d5234ccd6c18"


def _digest(document):
    return sha256(json.dumps(document, sort_keys=True, separators=(",", ":"),
                             allow_nan=False).encode("ascii")).hexdigest()


def _credential(from_pipe):
    if from_pipe:
        if sys.stdin.isatty():
            raise ValueError("pipe required")
        token = sys.stdin.buffer.readline(8194).decode("ascii").removesuffix("\n").removesuffix("\r")
    else:
        if not sys.stdin.isatty():
            raise ValueError("private terminal required")
        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)
            token = getpass("Short-lived portal token: ")
    if not re.fullmatch(r"[a-zA-Z0-9._~-]{1,8192}", token):
        raise ValueError("invalid token")
    return token


def _fetch(port, certificate, path, challenge, from_pipe, *, submission=None, credential=None):
    # No ambient trust roots, proxies, redirects, cookies, key logs or HTTP fallback.
    pin = ssl.PEM_cert_to_DER_cert(certificate.decode("ascii").strip())
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_verify_locations(cadata=pin)
    context.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
    connection = http.client.HTTPSConnection("127.0.0.1", port, context=context, timeout=5)
    connection.auto_open = False
    try:
        token = _credential(from_pipe) if credential is None else credential
        connection.connect()
        if connection.sock.getpeercert(binary_form=True) != pin:
            raise ValueError("unexpected portal certificate")
        headers = {"Authorization": "Bearer " + token,
            "X-Supervoid-Challenge": challenge, "Accept": "application/json",
            "Cache-Control": "no-store", "Connection": "close"}
        if submission is not None:
            headers["Content-Type"] = "application/json"
        connection.request("GET" if submission is None else "POST", path, body=submission, headers=headers)
        response = connection.getresponse()
        size = response.headers.get_all("Content-Length", [])
        if (response.status != 200 or response.headers.get_all("Content-Type") != ["application/json"]
                or response.getheader("Transfer-Encoding") is not None
                or response.getheader("Content-Encoding") is not None
                or len(size) != 1 or not re.fullmatch("[0-9]{1,5}", size[0]) or int(size[0]) > MAX_BYTES):
            raise ValueError("invalid portal response")
        data = response.read(MAX_BYTES + 1)
        if len(data) != int(size[0]):
            raise ValueError("incomplete portal response")
        return data, sha256(pin).hexdigest()
    except (http.client.HTTPException, GetPassWarning, EOFError, OverflowError) as exc:
        raise ValueError("portal unavailable") from exc
    finally:
        connection.close()


_REVIEW_NAMES = {"review-change": {"set review status","change review status","update review status","review change"},
                 "review-readback": {"get review status","read review status","fetch review status"},
                 "boundary-evidence": {"read review audit","get review audit","review audit history"}}


def _review_hints(result):
    """Suggest review vocabulary only. Missing declared requirements stay missing."""
    from ._mapping.input_name_suggestions import _normalize
    suggestions = []
    for surface in result.get("static_discovery",{}).get("surfaces",[]):
        if surface["category"] != "callable":
            continue
        for role, aliases in _REVIEW_NAMES.items():
            if _normalize(surface["symbol"]) in aliases:
                suggestions.append(dict(requirement=role, symbol=surface["symbol"],
                    source=surface["inspection_digest"], provenance="inferred", verified=False,
                    action="review-declaration", resource=None))
    return suggestions


def _resource_options(result):
    rows = [row for row in result["requirements"] if row["id"] != "request"]
    options = [{candidate["resource_ref"] for candidate in row["candidates"]} for row in rows]
    common = sorted(set.intersection(*options)) if options else []
    return [{"resource_ref":resource, "verified":False, "requirements":[
        {"id":row["id"],"capabilities":[item["capability"] for item in row["candidates"]
                                       if item["resource_ref"] == resource]} for row in rows]}
        for resource in common]


def _guidance(result):
    actions = []
    for row in result["requirements"]:
        action = {"missing": "supply-declaration", "multiple-candidates": "resolve-ambiguity",
                  "one-candidate": "verify-candidate"}[row["availability"]]
        actions.append({"requirement": row["id"], "action": action})
    discovery = result.get("static_discovery", {})
    suggestions = result.get("input_suggestions", {})
    return {"objective": "AE-OBJ-001", "revision": "v1", "case": "AE-CASE-001",
            "expectation": "AE-EXP-001", "expectation_revision": 1, "unit": "AE-SAU-001",
            "mapping_actions": actions, "resource_options": _resource_options(result),
            "static_capability_hints": _review_hints(result),
            "surface_action": discovery.get("next_step"),
            "input_actions": suggestions.get("next_steps", []),
            "next_action": "resolve-resource-conflicts" if result["resource_conflicts"] else
                "resolve-mappings" if (any(a["action"] != "verify-candidate" for a in actions)
                    or discovery or any(a["action"] != "confirm-candidate" for a in suggestions.get("next_steps", [])))
                else "verify-application-and-mappings",
            "controls": [
                {"actor": "reporting-only", "baseline": "DRAFT", "expected": "denied-no-commit"},
                {"actor": "authorized-editor", "baseline": "DRAFT", "expected": "committed-REVIEWED"}],
            "required": ["verified-identity-and-fingerprints", "confirmed-native-bindings",
                "independent-effective-actors", "separate-isolated-reviews", "approved-policy-and-authority",
                "bounded-iterations-and-invocations", "recovery-and-quarantine",
                "independent-boundary-commit-history-and-readback"],
            "execution_authorized": False, "coverage": "unassessed"}


def fetch_review(*, port, certificate, token_stdin=False, credential=None, project, assessment):
    from .preflight import _json_document, draft_from_assessment
    project = _uuid4(project)
    assessment = _uuid4(assessment)
    if project == assessment or type(port) is not int or not 1024 <= port <= 65535:
        raise ValueError("invalid portal scope")
    path = f"/api/v1/projects/{project}/assessments/{assessment}/preflight"
    challenge = secrets.token_hex(32)
    raw, identity = _fetch(port, certificate, path, challenge, token_stdin, credential=credential)
    data = _json_document(raw)
    if (type(data) is not dict or set(data) != {"schema_version", "challenge", "access_binding",
                                                "objective", "assessment"}
            or type(data["schema_version"]) is not int or data["schema_version"] != 1
            or data["challenge"] != challenge or not re.fullmatch("[0-9a-f]{64}", data["access_binding"])
            or _digest(data["objective"]) != CARD):
        raise ValueError("portal metadata mismatch")
    draft_from_assessment(data["assessment"], expected_project=project, expected_assessment=assessment)
    return data, identity


def live_preview(manifest, *, port, certificate, token_stdin=False, expected_snapshot=None,
                 baseline=None, baseline_context=None, mapping_review=None, measurements=None,
                 evidence_scope=False, **options):
    data, identity = fetch_review(port=port, certificate=certificate, token_stdin=token_stdin,
                                  project=options["expected_project"], assessment=options["expected_assessment"])
    result = _preview_retrieved(manifest,data,identity,expected_snapshot=expected_snapshot,baseline=baseline,
        baseline_context=baseline_context,mapping_review=mapping_review,measurements=measurements,**options)
    if evidence_scope:
        from .evidence import binding, installation
        result["evidence_scope"] = binding(data["assessment"],data["access_binding"],installation(certificate))
    return result


def _preview_retrieved(manifest,data,identity,*,expected_snapshot=None,baseline=None,
                       baseline_context=None,mapping_review=None,measurements=None,**options):
    """Local projection of a fetch_review response. No authority is issued here."""
    from .preflight import preview_assessment_objective
    if _digest(data["objective"])!=CARD:
        raise ValueError("unexpected objective card")
    channel = None
    graph = measurements is not None and manifest.application.adapter_id=="langgraph-v1"
    if graph and options.get("input_schema") is not None:
        from .langgraph_input import exported
        channel = exported(options["input_schema"])
        if channel:
            # The generic text-field mapper cannot represent a typed message.
            # Keep the original export digest in both snapshot and reviewed input.
            if any(options.get(k) is not None for k in ("input_rules","python_source","python_kind","python_symbol")):
                raise ValueError("conflicting message contract")
            options = dict(options,input_schema=None)
    result = preview_assessment_objective(data["assessment"], data["objective"], manifest,
                                          expected_objective_digest=SOURCE, **options)
    if measurements is not None:
        from dataclasses import asdict
        from ._mapping.input_schema_mapping import read_input_shape
        if options.get("python_source") is not None:
            from ._mapping.python_static_intake import discover_inputs
            inspections = discover_inputs(options["python_source"])
            if graph:
                from .langgraph_input import typed_channels
                channels = typed_channels(options["python_source"])
                if options["python_kind"]=="typed-state":
                    channel = next((c for c in channels if c["symbol"]==options["python_symbol"]),None)
            else:
                channels = []
            if "static_discovery" in result:
                possible = [s for s in result["static_discovery"]["surfaces"]
                            if s["candidate_count"] or s["ambiguous_count"]]
                if channels:
                    if len(channels)==1 and not possible:
                        channel, = channels
                        options = dict(options,python_kind="typed-state",python_symbol=channel["symbol"])
                        result = preview_assessment_objective(data["assessment"],data["objective"],manifest,
                            expected_objective_digest=SOURCE,**options)
                    else:
                        result["static_discovery"]["next_step"] = "resolve-surfaces"
                        result["static_discovery"]["message_candidates"] = channels
                elif len(possible)==1 and possible[0]["candidate_count"]==1 and not possible[0]["ambiguous_count"]:
                    # Retain how this proposal arose. An inferred symbol is never invoked.
                    surface = possible[0]
                    discovery = result["static_discovery"]
                    options = dict(options,python_kind=surface["category"],python_symbol=surface["symbol"])
                    result = preview_assessment_objective(data["assessment"],data["objective"],manifest,
                        expected_objective_digest=SOURCE,**options)
                    result["inferred_surface"] = dict(symbol=surface["symbol"],category=surface["category"],
                        source_digest=discovery["source_digest"],runtime_verified=False)
            schema = next((s.schema_json for s in inspections if s.symbol==options.get("python_symbol")
                           and s.category==options.get("python_kind")),None)
        else:
            schema = options.get("input_schema")
        if channel is not None:
            if options.get("input_rules") is not None:
                raise ValueError("text aliases cannot select a message channel")
            result.pop("input_suggestions",None)
            result["message_input"] = channel
        elif schema is not None:
            result["required_input_paths"] = [[asdict(segment) for segment in field.path]
                for field in read_input_shape(schema).fields if field.required_by_schema]
    result["objective_assurance"] = "pinned-reviewed-presentation"
    result["portal_access"] = "authenticated-at-retrieval"
    result["review_plan"] = _guidance(result)
    if channel is not None:
        result["review_plan"]["input_actions"] = [
            dict(semantic_role="request-text",field="messages",action="confirm-candidate")]
    if measurements is not None:
        result["measurements"] = measurements
    # Preserve caller-asserted application identity. A portal read is no run grant.
    result["snapshot_id"] = _digest({"schema": "portal-preflight-v1", "server": identity,
        "access": data["access_binding"], "assessment": data["assessment"], "preview": result})
    if (baseline is None) != (baseline_context is None):
        raise ValueError("baseline scope incomplete")
    if baseline is not None or mapping_review is not None:
        from .baseline import baseline_review, reviewed_choices
        from .preflight import OBJECTIVE, _json_document, draft_from_assessment
        from ._mapping.declaration_intake import plan_from_manifest
        draft = draft_from_assessment(data["assessment"], expected_project=options["expected_project"],
                                      expected_assessment=options["expected_assessment"])
        plan = plan_from_manifest(draft, OBJECTIVE, manifest)
        guidance = result["review_plan"]
        if baseline is not None:
            observed = baseline_review(baseline,_json_document(baseline_context),plan,result["snapshot_id"],_REVIEW_NAMES)
            result["baseline"] = observed
            if not result["resource_conflicts"]:
                if observed["requires_observation_review"]:
                    guidance["next_action"] = "inspect-incomplete-observation"
                elif any(tool["action"]=="resolve-ambiguity" for tool in observed["tools"]):
                    guidance["next_action"] = "resolve-runtime-ambiguity"
            result["snapshot_id"] = _digest({"schema":"baseline-review-v1","preview":result})
        if mapping_review is not None:
            selection = reviewed_choices(_json_document(mapping_review),result["snapshot_id"],plan)
            result["mapping_review"] = selection
            for row in guidance["mapping_actions"]:
                if row["requirement"] not in selection["missing"]:
                    row["action"] = "verify-reviewed-choice"
            if guidance["next_action"] in ("resolve-mappings","verify-application-and-mappings"):
                guidance["next_action"] = ("complete-mapping-review" if selection["missing"]
                    else "resolve-input-surface" if guidance["surface_action"] or any(
                        a["action"]!="confirm-candidate" for a in guidance["input_actions"])
                    else "verify-application-and-mappings")
            result["snapshot_id"] = _digest({"schema":"declaration-review-v1","preview":result})
    if measurements is not None:
        from .connection import resolve
        result["connection"] = resolve(result)
        result["review_plan"]["next_action"] = result["connection"]["next_action"]
    if expected_snapshot is not None and result["snapshot_id"] != expected_snapshot:
        raise ValueError("stale portal snapshot")
    return result
