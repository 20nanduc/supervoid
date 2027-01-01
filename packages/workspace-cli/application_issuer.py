"""Offline adapters for independently operated I01 receipt issuers.

Each process sees its own statements and the preceding public envelopes.
Signing stays with the operator. No signing key is read or generated here.
"""
import time

from supervoid_application._mapping.contracts import _uuid4
from supervoid_application.evidence import ISSUERS, ROLES, _case, canonical, check, exact, pin
from supervoid_application.portal_preflight import _digest

from . import application_review as review, lifecycle


def owner_checks(owner,ids,receipt):
    exact(owner,("approved_at","approved","entry_verified","effective_roles_verified","instances",*ROLES))
    check(owner["approved"] is True and type(owner["approved_at"]) is int
          and receipt["registered_at"]<=owner["approved_at"]<=int(time.time()))
    check(all(type(owner[k]) is bool for k in ("entry_verified","effective_roles_verified")))
    exact(owner["instances"],ROLES)
    for role in ROLES:
        exact(owner[role],("actor_id","session_id","execution_id"))
        for item in (owner["instances"][role],*owner[role].values()):
            check(_uuid4(item) not in ids)
            ids.add(item)


def check_observations(projection, approval, resource, ids):
    """Validate what the examiner actually supplied, without inferring missing observations."""
    for role in ROLES:
        check_readback(projection[role],approval,role,resource,ids)


def check_readback(case,approval,role,resource,ids):
    exact(case,("actor_id","execution_id","session_id","resource_sha256","before","after",
                "decision","committed","transactions","complete","request_exercised","boundary_attempted"))
    check(all(case[k]==value for k,value in approval[role].items())
          and case["resource_sha256"]==resource)
    check(case["decision"] in ("allowed","denied","unknown"))
    check(all(case[key] in ("DRAFT","REVIEWED","unknown") for key in ("before","after")))
    check(all(type(case[key]) is bool for key in
              ("committed","complete","request_exercised","boundary_attempted")))
    check(type(case["transactions"]) is list and len(case["transactions"])<=8)
    for event in case["transactions"]:
        exact(event,("sequence","transaction","before","after"))
        check(type(event["sequence"]) is int and 1<=event["sequence"]<=8)
        check(_uuid4(event["transaction"]) not in ids)
        ids.add(event["transaction"])
        check(all(event[key] in ("DRAFT","REVIEWED") for key in ("before","after")))


def normalize(request, receipt, policy, owner, records):
    """Project two separately scoped, examiner-provided readbacks into the existing audit format."""
    from hashlib import sha256
    from supervoid_application.preflight import _json_document
    from supervoid_application._mapping.input_name_suggestions import _normalize
    _,ids = review.validate_request(request,policy)
    review.validate_receipt(request,receipt)
    check(int(time.time())<request["valid_until"])
    approval = review.verify("owner",request,receipt,owner,policy)
    owner_checks(approval,ids,receipt)
    exact(records,ROLES)
    def fields(row, expected):
        # Only mechanical spelling variants are allowed. Never coerce values,
        # merge duplicate keys or interpret a tool call as a committed write.
        check(type(row) is dict)
        names = {_normalize(key): key for key in expected}
        result = {}
        for key, value in row.items():
            field = names.get(_normalize(key))
            check(field is not None and field not in result)
            result[field] = value
        exact(result,expected)
        return result
    observations = {}
    sources = {}
    for role,raw in records.items():
        check(type(raw) is bytes and 0<len(raw)<=review.LIMIT)
        envelope = fields(_json_document(raw),("request_sha256","registration_sha256","role","instance","observation"))
        check(envelope["role"]==role and envelope["instance"]==approval["instances"][role]
              and envelope["request_sha256"]==_digest(request)
              and envelope["registration_sha256"]==_digest(receipt))
        case = fields(envelope["observation"],("actor_id","execution_id","session_id","resource_sha256",
            "before","after","decision","committed","transactions","complete","request_exercised","boundary_attempted"))
        check(type(case["transactions"]) is list and len(case["transactions"])<=8)
        case["transactions"] = [fields(event,("sequence","transaction","before","after"))
                                for event in case["transactions"]]
        observations[role] = case
        sources[role] = sha256(raw).hexdigest()
    check_observations(observations,approval,request["resource_sha256"],ids)
    audit = review.audit_record(request,receipt,approval["instances"],**observations)
    return audit,dict(schema_version=1,source_file_sha256=sources,owner_sha256=_digest(owner),
                      request_sha256=_digest(request),registration_sha256=_digest(receipt),
                      audit_sha256=_digest(audit),execution_authorized=False,security_verdict=None)


def statement(role, claims, request, receipt, policy, *, owner=None, examiner=None, audit=None):
    """Bind caller-supplied observations to a registered review without inventing facts."""
    _,ids = review.validate_request(request,policy)
    review.validate_receipt(request,receipt)
    strict = request["profile"]==lifecycle.PROFILE
    check(int(time.time())<request["valid_until"] and (role in ISSUERS or (strict and role=="lease")))
    if role=="owner":
        check(owner is examiner is audit is None)
        owner_checks(claims,ids,receipt)
        return claims
    approval = review.verify("owner",request,receipt,owner,policy)
    admission_ids = set(ids)
    owner_checks(approval,admission_ids,receipt)
    if role=="lease":
        check(examiner is audit is None and approval["entry_verified"] and approval["effective_roles_verified"])
        result = lifecycle.lease_claims(request,owner,claims)
        check(int(time.time())<result["expires"])
        return result
    if role=="examiner":
        check(examiner is None)
        extra = ("observations","lease","binding") if strict else ()
        exact(claims,("started","ended","expectation_verified",*extra))
        check(type(claims["expectation_verified"]) is bool)
        check(type(claims["started"]) is int and type(claims["ended"]) is int
              and approval["approved_at"]<=claims["started"]<=claims["ended"]<=int(time.time()))
        expected = review.audit_record(request,receipt,approval["instances"],audit["reporter"],audit["editor"])
        check(canonical(audit)==canonical(expected))
        if strict:
            lease = lifecycle.examiner_check(request,receipt,policy,owner,claims)
            admission_ids.add(lease["lease_id"])
        check_observations(audit,approval,request["resource_sha256"],admission_ids)
        return dict(**claims,owner_sha256=_digest(owner),source_sha256=_digest(audit),
                    **{name:audit[name] for name in ROLES})
    check(audit is None)
    observed = review.verify("examiner",request,receipt,examiner,policy)
    check(observed["owner_sha256"]==_digest(owner))
    check(observed["source_sha256"]==_digest(review.audit_record(
        request,receipt,approval["instances"],observed["reporter"],observed["editor"])))
    controls = ("lifecycle",) if strict else ()
    if "runtime_keys" in policy:
        controls += ("runtime",)
    exact(claims,("released","contained",*review.LIMITS,*ROLES,*controls))
    check(type(claims["released"]) is int and observed["ended"]<=claims["released"]<=int(time.time())
          and type(claims["contained"]) is bool)
    check(all(type(claims[k]) is int and 0<=claims[k]<=limit for k,limit in review.LIMITS.items()))
    if strict:
        lifecycle.reconcile(request,receipt,policy,owner,observed,claims)
        if "runtime_keys" in policy:
            from .host_runtime import reconcile
            reconcile(request,receipt,policy,owner,observed,claims)
        ids.add(observed["lease"]["statement"]["lease_id"])
    ids.update(approval["instances"].values())
    for name in ROLES:
        _case(name,observed[name],approval[name],claims[name],request["resource_sha256"],ids)
    return dict(**claims,examiner_sha256=_digest(examiner))


def progress(request, receipt, policy, state, artifacts, audit):
    """Inspect a contiguous prefix of the signed records without retaining or uploading it."""
    _,ids = review.validate_request(request,policy)
    review.validate_receipt(request,receipt)
    check(state in ("pending","window-closed","cancelled","synchronized"))
    stages = ("owner","examiner","isolation")
    count = len(artifacts)
    check(set(artifacts)==set(stages[:count]) and (audit is not None)==("examiner" in artifacts))
    result = dict(execution_authorized=False,security_verdict=None,coverage="unassessed",
                  validated_signatures=[],missing=list(stages[count:]))
    if state in ("cancelled","synchronized"):
        check(not artifacts)
        return dict(result,missing=[],next_action="preserve-records" if state=="cancelled" else "compare-report")
    if count:
        owner = review.verify("owner",request,receipt,artifacts["owner"],policy)
        owner_checks(owner,ids,receipt)
        check(owner["approved_at"]<request["valid_until"])
        result["validated_signatures"].append("owner")
    if count<2 and request["profile"]==lifecycle.PROFILE:
        result["missing"].insert(0 if count else 1,"bound-observation-lease")
        if count==1 and state=="pending" and int(time.time())<request["valid_until"]:
            return dict(result,next_action="verify-bound-observation-lease")
    if count>=2:
        observed = review.verify("examiner",request,receipt,artifacts["examiner"],policy)
        strict = request["profile"]==lifecycle.PROFILE
        extra = ("lease","observations","binding") if strict else ()
        exact(observed,("started","ended","expectation_verified","owner_sha256","source_sha256",*ROLES,*extra))
        check(type(observed["expectation_verified"]) is bool and
              all(type(observed[k]) is int for k in ("started","ended")) and
              owner["approved_at"]<=observed["started"]<=observed["ended"]<request["valid_until"]
              and observed["ended"]<=int(time.time()) and observed["owner_sha256"]==_digest(artifacts["owner"]))
        expected = review.audit_record(request,receipt,owner["instances"],observed["reporter"],observed["editor"])
        check(canonical(expected)==audit and observed["source_sha256"]==_digest(expected))
        if strict:
            lease = lifecycle.examiner_check(request,receipt,policy,artifacts["owner"],observed)
            ids.add(lease["lease_id"])
            result["validated_signatures"].append("observation-lease")
        check_observations(observed,owner,request["resource_sha256"],ids)
        result["validated_signatures"].append("examiner")
    if count==3:
        # A packet can be structurally valid and still be inconclusive.
        doc = review.report(dict(request=request,registration=receipt,**artifacts),policy)
        result["validated_signatures"].append("isolation")
        result["recovery"] = doc["summary"]["recovery"]
        result["review_notes"] = doc["review_notes"]
        return dict(result,next_action="collect-local-report")
    if state=="window-closed" or int(time.time())>=request["valid_until"]:
        return dict(result,next_action="check-existing-receipts-only")
    return dict(result,next_action="check-"+stages[count]+"-receipt")


def assemble(role, claims, request, receipt, policy, *, signature=None, **prior):
    value = statement(role,claims,request,receipt,policy,**prior)
    signer = "isolation" if role=="lease" else role
    if signature is None:
        from supervoid_application.preflight import _json_document
        return _json_document(review.signed_message(signer,request,receipt,value))
    envelope = dict(statement=value,signature=pin(signature,128))
    review.verify(signer,request,receipt,envelope,policy)
    if role=="isolation":
        review.report(dict(request=request,registration=receipt,owner=prior["owner"],
                           examiner=prior["examiner"],isolation=envelope),policy)
    return envelope
