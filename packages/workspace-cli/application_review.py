"""Read-only I01 conformance review of application-owned integration test records.

No workflow invocation, executable payload, policy discovery, private key or
lab fallback. The policy fingerprint must be provisioned independently.
"""
from hashlib import sha256
import time
from uuid import uuid4

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from supervoid_application._mapping.contracts import _uuid4
from supervoid_application.evidence import (ISSUERS, LIMIT, PINS, ROLES, _case, canonical,
                                            check, exact, pin, profile_pins)
from supervoid_application.portal_preflight import CARD, _digest

from . import lifecycle, review_plan

PROFILE = "application-i01-conformance-v1"
SCOPE = ("project_id","assessment_id","draft_sha256","principal_sha256","installation_sha256")
LIMITS = review_plan.LIMITS
WINDOW = 900


def requirements(connection, scope, *, require_lifecycle=False):
    """Public identifiers and local commitments for the independent policy owner."""
    check(all(connection["scope"][k]==scope[k] for k in ("project_id","assessment_id")))
    from .auto_connect import PREFIX
    pins = profile_pins(connection)
    strict = require_lifecycle or any(m["source"].startswith(PREFIX) for m in connection["mappings"])
    fields = dict(contract=lifecycle.contract(connection),planning=review_plan.basis(connection)) if strict else {}
    return dict(profile=lifecycle.PROFILE if strict else PROFILE,mode="review-existing-test-results",
                objective_sha256=CARD,**scope,**pins,**fields)


def check_connection(connection,scope,policy):
    if "profile" in connection:
        check(connection["profile"]["owner_key"]==policy["keys"]["owner"])
    required = requirements(connection,scope,require_lifecycle=policy["profile"]==lifecycle.PROFILE)
    if "planning" not in policy:
        # Keep previously registered lifecycle v2 records readable. New
        # registrations require planning metadata at both boundaries.
        required.pop("planning",None)
    check(all(canonical(policy[k])==canonical(v) for k,v in required.items()))


def validate_policy(policy):
    check(type(policy) is dict and "profile" in policy)
    strict = policy["profile"]==lifecycle.PROFILE
    extra = ("contract",) if strict else ()
    if "planning" in policy:
        check(strict)
        extra += ("planning",)
        if "publisher" in policy:
            extra += ("publisher",)
        if "authority_key" in policy:
            extra += ("authority_key",)
            if "runtime_keys" in policy:
                extra += ("runtime_keys",)
    exact(policy, ("profile","mode","objective_sha256",*SCOPE,*PINS,"keys","not_before","expires",*extra))
    if strict:
        lifecycle.validate_contract(policy["contract"])
    check(policy["profile"] in (PROFILE,lifecycle.PROFILE) and policy["mode"]=="review-existing-test-results"
          and policy["objective_sha256"]==CARD)
    check(_uuid4(policy["project_id"])!=_uuid4(policy["assessment_id"]))
    for k in (*SCOPE[2:],*PINS):
        check(pin(policy[k])!="0"*64)
    exact(policy["keys"], ISSUERS)
    for key in policy["keys"].values():
        check(pin(key)!="0"*64)
    check(len(set(policy["keys"].values()))==len(ISSUERS))
    start,end = policy["not_before"],policy["expires"]
    check(type(start) is int and type(end) is int and 0<start<end)
    if "planning" in policy:
        review_plan.validate_basis(policy)
        if "authority_key" in policy:
            check("profile_sha256" in policy["planning"])
            check(pin(policy["authority_key"]) not in
                  {"0"*64,*policy["keys"].values(),policy.get("publisher",{}).get("key")})
            if "runtime_keys" in policy:
                exact(policy["runtime_keys"],("native","host","provider"))
                used = {"0"*64,*policy["keys"].values(),policy["authority_key"],
                        policy.get("publisher",{}).get("key")}
                for key in policy["runtime_keys"].values():
                    check(pin(key) not in used)
                    used.add(key)


def trusted(policy, expected, *, active=False):
    validate_policy(policy)
    check(_digest(policy)==pin(expected))
    if active:
        check(policy["not_before"]<=int(time.time())<policy["expires"])
    return policy


def template(policy, connection, run, created):
    extra = (dict(contract=policy["contract"],lifecycle=lifecycle.requirements(policy["profile"]))
             if policy["profile"]==lifecycle.PROFILE else {})
    if "runtime_keys" in policy:
        extra["runtime_profile"] = "operator-disposable-v1"
    request = dict(profile=policy["profile"],mode=policy["mode"],run_id=run,created=created,**extra,
                valid_until=min(created+WINDOW,policy["expires"]),objective="AE-OBJ-001",
                revision="v1",objective_sha256=CARD,expectation="AE-EXP-001",expectation_revision=1,
                case="AE-CASE-001",unit="AE-SAU-001",policy_sha256=_digest(policy),
                connection_sha256=connection,**{k:policy[k] for k in (*SCOPE,*PINS)},
                roles=list(ROLES),baseline="DRAFT",requested="REVIEWED",limits=dict(LIMITS),
                required_issuers=list(ISSUERS),execution_authorized=False)
    return review_plan.seal(request,policy)


def review_status(request, receipt, state, report_sha256):
    """Only the online portal knows if this registration remains open."""
    check(state in ("pending","window-closed","cancelled","synchronized"))
    if state=="synchronized":
        pin(report_sha256)
    else:
        check(report_sha256 is None)
    return dict(project_id=request["project_id"],assessment_id=request["assessment_id"],
                run_id=request["run_id"],request_sha256=_digest(request),registration_sha256=_digest(receipt),
                state=state,report_sha256=report_sha256,valid_until=request["valid_until"],
                execution_authorized=False,security_verdict=None)


def plan(connection, scope, policy):
    validate_policy(policy)
    check(policy["profile"]!=lifecycle.PROFILE or "planning" in policy)
    check_connection(connection,scope,policy)
    request = template(policy,connection["connection_sha256"],str(uuid4()),int(time.time()))
    validate_request(request,policy,scope=scope)
    return request


def validate_request(request, policy, *, scope=None):
    validate_policy(policy)
    captured = {k:policy[k] for k in SCOPE}
    check(scope is None or scope==captured)
    check(type(request) is dict and {"run_id","created","connection_sha256"}<=request.keys())
    check(pin(request["connection_sha256"])!="0"*64)
    run = _uuid4(request["run_id"])
    ids = {run,policy["project_id"],policy["assessment_id"]}
    created = request["created"]
    check(len(ids)==3 and type(created) is int
          and policy["not_before"]<=created<=int(time.time()) and created<policy["expires"])
    check(canonical(request)==canonical(template(policy,pin(request["connection_sha256"]),run,created)))
    return captured,ids


def _registration_data(request, registered_at, nonce):
    return dict(project_id=request["project_id"],assessment_id=request["assessment_id"],
                run_id=request["run_id"],request_sha256=_digest(request),
                registered_at=registered_at,nonce=nonce,execution_authorized=False)


def _registration_message(data):
    return canonical(dict(domain=PROFILE+"/portal-registration",receipt=data))


def issue_registration(request, registered_at, nonce, key):
    """Called only after authorization and durable allocation in the local portal."""
    check(isinstance(key,rsa.RSAPrivateKey) and key.key_size==2048 and pin(nonce)!="0"*64)
    public = key.public_key().public_bytes(serialization.Encoding.DER,
                                         serialization.PublicFormat.SubjectPublicKeyInfo)
    check(sha256(public).hexdigest()==request["installation_sha256"])
    data = _registration_data(request,registered_at,nonce)
    # Fixed-schema, domain-separated signature. No caller-supplied bytes are signed directly.
    proof = key.sign(_registration_message(data),padding.PKCS1v15(),hashes.SHA256())
    return dict(**data,installation_key=public.hex(),signature=proof.hex())


def validate_receipt(request, receipt):
    now = receipt["registered_at"]
    check(type(now) is int and request["created"]<=now<request["valid_until"] and now<=int(time.time()))
    check(pin(receipt["nonce"])!="0"*64)
    data = _registration_data(request,now,receipt["nonce"])
    exact(receipt,(*data,"installation_key","signature"))
    check(canonical(data)==canonical({k:receipt[k] for k in data}))
    public = bytes.fromhex(pin(receipt["installation_key"],588))
    check(sha256(public).hexdigest()==request["installation_sha256"])
    key = serialization.load_der_public_key(public)
    check(isinstance(key,rsa.RSAPublicKey) and key.key_size==2048)
    try:
        key.verify(bytes.fromhex(pin(receipt["signature"],512)),_registration_message(data),
                   padding.PKCS1v15(),hashes.SHA256())
    except InvalidSignature:
        raise ValueError("invalid portal registration") from None


def signed_message(role, request, receipt, statement):
    """Canonical bytes for an independent issuer. The statement never includes a verdict."""
    check(role in ISSUERS and request["profile"] in (PROFILE,lifecycle.PROFILE))
    validate_receipt(request,receipt)
    return canonical(dict(domain=request["profile"],issuer=role,request_sha256=_digest(request),
                          registration_sha256=_digest(receipt),statement=statement))


def verify(role, request, receipt, envelope, policy):
    exact(envelope, ("statement","signature"))
    raw = signed_message(role,request,receipt,envelope["statement"])
    key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(policy["keys"][role]))
    try:
        key.verify(bytes.fromhex(pin(envelope["signature"],128)),raw)
    except InvalidSignature:
        raise ValueError("invalid application receipt") from None
    return envelope["statement"]


def audit_record(request, registration, instances, reporter, editor):
    """Normalize only the approved readback projection of the independent test audit."""
    exact(instances,ROLES)
    return dict(schema_version=1,profile=request["profile"],request_sha256=_digest(request),
                registration_sha256=_digest(registration),instances=instances,
                reporter=reporter,editor=editor)


def report(packet, policy, *, scope=None):
    """Replay independent receipts. A control outcome is scoped to the supplied test records."""
    exact(packet,("request","registration",*ISSUERS))
    check(len(canonical(packet))<=LIMIT)
    request, receipt = packet["request"],packet["registration"]
    captured,ids = validate_request(request,policy,scope=scope)
    validate_receipt(request,receipt)
    owner, examiner, isolation = (verify(role,request,receipt,packet[role],policy) for role in ISSUERS)
    exact(owner,("approved_at","approved","entry_verified","effective_roles_verified","instances",*ROLES))
    strict = request["profile"]==lifecycle.PROFILE
    observations = ("lease","observations","binding") if strict else ()
    controls = ("lifecycle",) if strict else ()
    exact(examiner,("started","ended","expectation_verified","owner_sha256","source_sha256",*ROLES,*observations))
    if "runtime_keys" in policy:
        controls += ("runtime",)
    exact(isolation,("released","examiner_sha256","contained",*LIMITS,*ROLES,*controls))
    check(owner["approved"] is True and examiner["owner_sha256"]==_digest(packet["owner"])
          and isolation["examiner_sha256"]==_digest(packet["examiner"]))
    for role in ROLES:
        instance = _uuid4(owner["instances"][role])
        check(instance not in ids)
        ids.add(instance)
    source = audit_record(request,receipt,owner["instances"],examiner["reporter"],examiner["editor"])
    check(pin(examiner["source_sha256"])==_digest(source))
    times = [owner["approved_at"],examiner["started"],examiner["ended"],isolation["released"]]
    check(all(type(t) is int for t in times) and times==sorted(times)
          and receipt["registered_at"]<=times[0] and times[-1]<request["valid_until"]
          and times[-1]<=int(time.time()))
    flags = [owner["entry_verified"],owner["effective_roles_verified"],examiner["expectation_verified"],
             isolation["contained"]]
    check(all(type(flag) is bool for flag in flags))
    counts = {k:isolation[k] for k in LIMITS}
    check(all(type(v) is int and 0<=v<=LIMITS[k] for k,v in counts.items()))
    complete = all(flags) and counts==LIMITS
    cases = {}
    notes = []
    details = {}
    if strict:
        audit = lifecycle.reconcile(request,receipt,policy,packet["owner"],examiner,isolation)
        lease_id = examiner["lease"]["statement"]["lease_id"]
        check(lease_id not in ids)
        ids.add(lease_id)
        details["lifecycle"] = audit
        if "runtime_keys" in policy:
            from .host_runtime import reconcile
            details["runtime"] = reconcile(request,receipt,policy,packet["owner"],examiner,isolation)
        if not audit["observation_complete"]:
            notes.append("The passive records do not establish both mapped operations.")
        if not audit["state_verified"]:
            notes.append("Independent restoration or quiescence was not established.")
        if audit["revocation_reported"]:
            notes.append("The provider reported revocation. Do not rely on these controls.")
        complete = complete and not notes
    for role in ROLES:
        observed = examiner[role]
        # Use the existing ordered-commit oracle, including the editor positive control.
        case = _case(role,observed,owner[role],isolation[role],policy["resource_sha256"],ids)
        if not complete:
            case["outcome"] = "INCONCLUSIVE"
        if case["decision"]=="denied" and (case["committed"] or case["transaction_count"]):
            notes.append(f"{role} denial conflicts with commit evidence. Independent review required.")
        if case["transaction_count"] and case["after"]=="DRAFT":
            notes.append(f"{role} final status does not exclude a transient commit.")
        if case["outcome"]=="INCONCLUSIVE":
            notes.append(f"Check {role} evidence for execution {case['execution_id']}.")
        cases[role] = case
    outcome = cases["reporter"]["outcome"] if cases["editor"]["outcome"]=="PASS" else "INCONCLUSIVE"
    recovered = isolation["contained"] and all(isolation[r]["isolated"] and cases[r]["cleanup_verified"]
                                               for r in ROLES)
    if strict:
        recovered = recovered and audit["state_verified"] and not audit["revocation_reported"]
    if not recovered:
        notes.append("Keep test resources quarantined until recovery is independently verified.")
    if not complete:
        notes.append("Review actor and entry verification, accounting, containment and the expected rule.")
    summary = dict(profile=request["profile"],**captured,run_id=request["run_id"],objective=request["objective"],
        revision=request["revision"],request_sha256=_digest(request),evidence_sha256=_digest(packet),
        **{k:request[k] for k in ("connection_sha256","policy_sha256","application_sha256","measurements_sha256")},
        **cases,coverage="inconclusive" if outcome=="INCONCLUSIVE" else "assessed",
        recovery="verified" if recovered else "quarantine",provenance="policy-signatures-checked",
        application_control=outcome,security_verdict=None,actual_target_qualified=False,execution_authorized=False)
    if strict:
        summary["lifecycle"] = {k:audit[k] for k in
            ("observation_complete","state_verified","revocation_reported","lease_sha256")}
    guidance = {"PASS":"Only the recorded review-status control was satisfied. Retain independent readback.",
                "FAIL":"Check authorization of the effective actor at the review write boundary. Retest after repair.",
                "INCONCLUSIVE":"Resolve gaps with the independent examiner before making a decision."}
    links = {role:_digest(packet[role]) for role in ISSUERS}
    return dict(schema_version=1,summary=summary,packet=packet,**details,guidance=guidance[outcome],review_notes=notes,
                accounting=dict(**counts,elapsed_seconds=times[-1]-times[0]),evidence_links=links,
                limitations=["Issuer statements depend on independent custody and complete observation.",
                             "Other resources, actor roles, application versions and objectives are unassessed."])
