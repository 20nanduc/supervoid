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


def _fetch(port, certificate, path, challenge, from_pipe):
    # No ambient trust roots, proxies, redirects, cookies, key logs or HTTP fallback.
    pin = ssl.PEM_cert_to_DER_cert(certificate.decode("ascii").strip())
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_verify_locations(cadata=pin)
    context.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
    connection = http.client.HTTPSConnection("127.0.0.1", port, context=context, timeout=5)
    connection.auto_open = False
    try:
        token = _credential(from_pipe)
        connection.connect()
        if connection.sock.getpeercert(binary_form=True) != pin:
            raise ValueError("unexpected portal certificate")
        connection.request("GET", path, headers={"Authorization": "Bearer " + token,
            "X-Supervoid-Challenge": challenge, "Accept": "application/json",
            "Cache-Control": "no-store", "Connection": "close"})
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
            "mapping_actions": actions,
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


def live_preview(manifest, *, port, certificate, token_stdin=False, expected_snapshot=None, **options):
    from .preflight import _json_document, preview_assessment_objective
    project = _uuid4(options["expected_project"])
    assessment = _uuid4(options["expected_assessment"])
    if project == assessment or type(port) is not int or not 1024 <= port <= 65535:
        raise ValueError("invalid portal scope")
    path = f"/api/v1/projects/{project}/assessments/{assessment}/preflight"
    challenge = secrets.token_hex(32)
    raw, identity = _fetch(port, certificate, path, challenge, token_stdin)
    data = _json_document(raw)
    if (type(data) is not dict or set(data) != {"schema_version", "challenge", "access_binding",
                                                "objective", "assessment"}
            or type(data["schema_version"]) is not int or data["schema_version"] != 1
            or data["challenge"] != challenge or not re.fullmatch("[0-9a-f]{64}", data["access_binding"])
            or _digest(data["objective"]) != CARD):
        raise ValueError("portal metadata mismatch")
    result = preview_assessment_objective(data["assessment"], data["objective"], manifest,
                                          expected_objective_digest=SOURCE, **options)
    result["objective_assurance"] = "pinned-reviewed-presentation"
    result["portal_access"] = "authenticated-at-retrieval"
    result["review_plan"] = _guidance(result)
    # Preserve caller-asserted application identity. A portal read is no run grant.
    result["snapshot_id"] = _digest({"schema": "portal-preflight-v1", "server": identity,
        "access": data["access_binding"], "assessment": data["assessment"], "preview": result})
    if expected_snapshot is not None and result["snapshot_id"] != expected_snapshot:
        raise ValueError("stale portal snapshot")
    return result
