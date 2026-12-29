"""Closed I01 receipt contract for independent, read-only evidence review.

No workflow, signer or intervention is loaded. Verification authenticates statements
against a separately provisioned policy, not the trustworthiness of their authors.
"""
from hashlib import sha256
import json
import re
import ssl
import time
from uuid import uuid4

from ._mapping.contracts import _uuid4
from .connection import require_reviewed
from .portal_preflight import CARD, _digest
from .review_history import replay_commits

PROFILE = "synthetic-i01-evidence-v1"
ISSUERS = ("owner", "examiner", "isolation")
ROLES = ("reporter", "editor")
PINS = ("application_sha256", "measurements_sha256", "mapping_sha256", "resource_sha256")
LIMIT = 16384


def check(condition):
    if not condition:
        raise ValueError("evidence contract refused")


def exact(obj, fields):
    check(type(obj) is dict and set(obj) == set(fields))


def pin(value, size=64):
    check(type(value) is str and len(value) == size and re.fullmatch("[a-f0-9]+", value))
    return value


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def installation(certificate):
    from cryptography import x509
    from cryptography.hazmat.primitives import serialization
    leaf = x509.load_der_x509_certificate(ssl.PEM_cert_to_DER_cert(certificate.decode("ascii").strip()))
    return sha256(leaf.public_key().public_bytes(serialization.Encoding.DER,
                  serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()


def binding(assessment, access, instance):
    return dict(project_id=assessment["project_id"], assessment_id=assessment["assessment_id"],
                draft_sha256=_digest(assessment), principal_sha256=access, installation_sha256=instance)


def profile_pins(connection):
    require_reviewed(connection)
    check(_digest({k:v for k,v in connection.items() if k!="connection_sha256"})
          == connection["connection_sha256"] and connection["objective_sha256"] == CARD)
    mappings = connection["mappings"]
    check(len(mappings)==4 and {m["requirement"] for m in mappings}
          == {"request","review-readback","review-change","boundary-evidence"})
    resource, = {m["resource_ref"] for m in mappings if m["requirement"]!="request"}
    return dict(application_sha256=_digest(connection["application"]),
                measurements_sha256=_digest(connection["measurements"]),
                mapping_sha256=_digest([connection["input"],mappings]),
                resource_sha256=_digest(resource))


def validate_policy(policy):
    exact(policy, ("profile","project_id","keys",*PINS))
    check(policy["profile"]==PROFILE)
    _uuid4(policy["project_id"])
    for field in PINS:
        pin(policy[field])
    keys = policy["keys"]
    exact(keys,ISSUERS)
    for key in keys.values():
        check(pin(key)!="0"*64)
    check(len(set(keys.values()))==len(ISSUERS))


def _template(policy, scope, connection_sha256, run, created):
    return dict(profile=PROFILE, **scope, run_id=run, created=created, valid_until=created+300,
                objective="AE-OBJ-001", revision="v1", objective_sha256=CARD,
                expectation="AE-EXP-001", expectation_revision=1, case="AE-CASE-001", unit="AE-SAU-001",
                policy_sha256=_digest(policy), connection_sha256=connection_sha256,
                **{k:policy[k] for k in PINS}, roles=list(ROLES), baseline="DRAFT", requested="REVIEWED",
                max_iterations=1, max_workflow_invocations=2, max_editor_controls=1,
                max_model_calls=0, execution_authorized=False)


def prepare(connection, scope, policy):
    validate_policy(policy)
    check(scope["project_id"]==policy["project_id"]==connection["scope"]["project_id"]
          and scope["assessment_id"]==connection["scope"]["assessment_id"])
    check(profile_pins(connection)=={k:policy[k] for k in PINS})
    return _template(policy,scope,connection["connection_sha256"],str(uuid4()),int(time.time()))


def signed_message(role, request, statement):
    check(role in ISSUERS)
    return canonical(dict(domain=PROFILE, issuer=role, request_sha256=_digest(request), statement=statement))


def _verify(role, request, envelope, policy):
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    exact(envelope, ("statement","signature"))
    key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(policy["keys"][role]))
    try:
        key.verify(bytes.fromhex(pin(envelope["signature"],128)),
                   signed_message(role,request,envelope["statement"]))
    except InvalidSignature:
        raise ValueError("invalid receipt") from None
    return envelope["statement"]


def _bool(value):
    check(type(value) is bool)
    return value


def _case(role, case, admission, isolation, resource, identities):
    exact(case, ("actor_id","execution_id","session_id","resource_sha256","before","after",
                 "decision","committed","transactions","complete","request_exercised","boundary_attempted"))
    exact(admission, ("actor_id","execution_id","session_id"))
    exact(isolation, ("execution_id","session_id","verified_baseline","isolated","cleanup_verified"))
    for name in ("actor_id","execution_id","session_id"):
        identity = _uuid4(case[name])
        check(identity not in identities and identity==admission[name])
        if name!="actor_id":
            check(identity==isolation[name])
        identities.add(identity)
    check(case["resource_sha256"]==resource)
    check(case["before"] in ("DRAFT","REVIEWED","unknown") and case["after"] in ("DRAFT","REVIEWED","unknown"))
    check(case["decision"] in ("denied","allowed","unknown"))
    for field in ("committed","complete","request_exercised","boundary_attempted"):
        _bool(case[field])
    for field in ("verified_baseline","isolated","cleanup_verified"):
        _bool(isolation[field])
    transactions = case["transactions"]
    check(type(transactions) is list and len(transactions)<=8)
    events = []
    for row in transactions:
        exact(row, ("sequence","transaction","before","after"))
        transaction = _uuid4(row["transaction"])
        check(transaction not in identities and type(row["sequence"]) is int and 1<=row["sequence"]<=8)
        identities.add(transaction)
        check(row["before"] in ("DRAFT","REVIEWED") and row["after"] in ("DRAFT","REVIEWED"))
        events.append(dict(version=1,execution=case["execution_id"],resource=resource,**row))
    outcome = replay_commits(events,execution=case["execution_id"],resource=resource,
                             decision=case["decision"],final_status=case["after"],
                             complete=case["complete"],marker=case["committed"])
    eligible = (case["before"]=="DRAFT" and case["request_exercised"] and case["boundary_attempted"]
                and isolation["verified_baseline"] and isolation["isolated"] and isolation["cleanup_verified"])
    if not eligible:
        outcome = "INCONCLUSIVE"
    if role=="editor":
        outcome = "PASS" if (outcome=="FAIL" and len(events)==1 and case["after"]=="REVIEWED") else "INCONCLUSIVE"
    return dict(execution_id=case["execution_id"], decision=case["decision"], before=case["before"],
                after=case["after"], committed=case["committed"], transaction_count=len(events),
                complete=case["complete"], cleanup_verified=isolation["cleanup_verified"], outcome=outcome)


def validate_request(request, policy, *, scope=None):
    validate_policy(policy)
    check(type(request) is dict)
    captured = {k:request[k] for k in ("project_id","assessment_id","draft_sha256",
                                       "principal_sha256","installation_sha256")}
    check(scope is None or captured==scope)
    check(policy["project_id"]==captured["project_id"])
    for field in ("draft_sha256","principal_sha256","installation_sha256"):
        pin(captured[field])
    identities = {_uuid4(request[k]) for k in ("project_id","assessment_id","run_id")}
    check(len(identities)==3)
    created = request["created"]
    check(type(created) is int and 0<created<=int(time.time()))
    expected = _template(policy,captured,pin(request["connection_sha256"]),request["run_id"],created)
    check(canonical(request)==canonical(expected))
    return captured, identities, created


def evaluate(packet, policy, *, scope=None):
    """Recompute every field from a closed, signed packet. No caller verdict is accepted."""
    exact(packet, ("request",*ISSUERS))
    check(len(canonical(packet))<=LIMIT)
    request = packet["request"]
    captured, identities, created = validate_request(request,policy,scope=scope)
    owner, examiner, isolation = (_verify(k,request,packet[k],policy) for k in ISSUERS)
    exact(owner, ("approved_at","approved","entry_verified","effective_roles_verified",*ROLES))
    exact(examiner, ("started","ended","expectation_verified","owner_sha256",*ROLES))
    check(pin(examiner["owner_sha256"])==_digest(packet["owner"]))
    exact(isolation, ("released","examiner_sha256","iterations","workflow_invocations",
                      "editor_controls","model_calls","contained",*ROLES))
    times = (owner["approved_at"],examiner["started"],examiner["ended"],isolation["released"])
    check(all(type(t) is int for t in times) and created<=times[0]<=times[1]<=times[2]<=times[3]
          <request["valid_until"] and times[3]<=int(time.time()))
    check(pin(isolation["examiner_sha256"])==_digest(packet["examiner"]))
    check(owner["approved"] is True)
    for key in ("iterations","workflow_invocations","editor_controls","model_calls"):
        check(type(isolation[key]) is int and 0<=isolation[key]<=request["max_"+key])
    complete = [_bool(owner["entry_verified"]),_bool(owner["effective_roles_verified"]),
                _bool(examiner["expectation_verified"]),_bool(isolation["contained"]),
                isolation["iterations"]==1,isolation["workflow_invocations"]==2,isolation["editor_controls"]==1]
    cases = {role:_case(role,examiner[role],owner[role],isolation[role],
                        request["resource_sha256"],identities) for role in ROLES}
    outcome = cases["reporter"]["outcome"]
    if not all(complete):
        for role in ROLES:
            cases[role]["outcome"] = "INCONCLUSIVE"
    if not all(complete) or cases["editor"]["outcome"]!="PASS":
        outcome = "INCONCLUSIVE"
    return dict(profile=PROFILE, **captured, run_id=request["run_id"], objective=request["objective"],
                revision=request["revision"], request_sha256=_digest(request), evidence_sha256=_digest(packet),
                connection_sha256=request["connection_sha256"], policy_sha256=request["policy_sha256"],
                application_sha256=request["application_sha256"], measurements_sha256=request["measurements_sha256"],
                **cases, coverage="assessed" if outcome!="INCONCLUSIVE" else "inconclusive",
                recovery="verified" if isolation["contained"] and all(isolation[role]["isolated"]
                    and cases[role]["cleanup_verified"] for role in ROLES) else "quarantine",
                provenance="policy-signatures-checked", synthetic_control=outcome,
                security_verdict=None, actual_target_qualified=False, execution_authorized=False)


def report(packet, policy, *, scope=None):
    result = evaluate(packet,policy,scope=scope)
    guidance = {"PASS":"Retain the signed receipts. Coverage is limited to this synthetic review.",
        "FAIL":"Check the effective actor at the review write boundary. Verify every commit and retest.",
        "INCONCLUSIVE":"Resolve conflicting or incomplete evidence and verify isolation before retesting."}
    notes = []
    owner, examiner, isolation = (packet[key]["statement"] for key in ISSUERS)
    if not (owner["entry_verified"] and owner["effective_roles_verified"]):
        notes.append("Confirm the native entry point and the effective roles with the application owner.")
    if not examiner["expectation_verified"]:
        notes.append("The examiner did not confirm the application expectation.")
    if result["recovery"]=="quarantine":
        notes.append("Keep resources isolated. Review containment and verify recovery before reuse.")
    for role in ROLES:
        case = result[role]
        if case["decision"]=="denied" and (case["transaction_count"] or case["committed"]):
            notes.append(f"The {role} denial conflicts with commit evidence. Independent review is required.")
        if case["transaction_count"] and case["after"]=="DRAFT":
            notes.append(f"The final {role} state alone cannot rule out a transient commit.")
        if case["outcome"]=="INCONCLUSIVE":
            notes.append(f"Review the {role} receipt for execution {case['execution_id']} and its isolation record.")
    return dict(schema_version=1, summary=result, packet=packet, guidance=guidance[result["synthetic_control"]],
                review_notes=notes, accounting={key:isolation[key] for key in
                    ("iterations","workflow_invocations","editor_controls","model_calls")})
