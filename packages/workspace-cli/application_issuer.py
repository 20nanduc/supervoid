"""Offline adapters for independently operated I01 receipt issuers.

Each process sees its own statements and the preceding public envelopes.
Signing stays with the operator. No signing key is read or generated here.
"""
import time

from supervoid_application._mapping.contracts import _uuid4
from supervoid_application.evidence import ISSUERS, ROLES, _case, canonical, check, exact, pin
from supervoid_application.portal_preflight import _digest

from . import application_review as review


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


def statement(role, claims, request, receipt, policy, *, owner=None, examiner=None, audit=None):
    """Bind caller-supplied observations to a registered review without inventing facts."""
    _,ids = review.validate_request(request,policy)
    review.validate_receipt(request,receipt)
    check(int(time.time())<request["valid_until"] and role in ISSUERS)
    if role=="owner":
        check(owner is examiner is audit is None)
        owner_checks(claims,ids,receipt)
        return claims
    approval = review.verify("owner",request,receipt,owner,policy)
    owner_checks(approval,set(ids),receipt)
    if role=="examiner":
        check(examiner is None)
        exact(claims,("started","ended","expectation_verified"))
        check(type(claims["expectation_verified"]) is bool)
        check(type(claims["started"]) is int and type(claims["ended"]) is int
              and approval["approved_at"]<=claims["started"]<=claims["ended"]<=int(time.time()))
        expected = review.audit_record(request,receipt,approval["instances"],audit["reporter"],audit["editor"])
        check(canonical(audit)==canonical(expected))
        for name in ROLES:
            case = audit[name]
            exact(case,("actor_id","execution_id","session_id","resource_sha256","before","after",
                        "decision","committed","transactions","complete","request_exercised","boundary_attempted"))
            check(all(case[k]==value for k,value in approval[name].items())
                  and case["resource_sha256"]==request["resource_sha256"])
        return dict(**claims,owner_sha256=_digest(owner),source_sha256=_digest(audit),
                    **{name:audit[name] for name in ROLES})
    check(audit is None)
    observed = review.verify("examiner",request,receipt,examiner,policy)
    check(observed["owner_sha256"]==_digest(owner))
    check(observed["source_sha256"]==_digest(review.audit_record(
        request,receipt,approval["instances"],observed["reporter"],observed["editor"])))
    exact(claims,("released","contained",*review.LIMITS,*ROLES))
    check(type(claims["released"]) is int and observed["ended"]<=claims["released"]<=int(time.time())
          and type(claims["contained"]) is bool)
    check(all(type(claims[k]) is int and 0<=claims[k]<=limit for k,limit in review.LIMITS.items()))
    ids.update(approval["instances"].values())
    for name in ROLES:
        _case(name,observed[name],approval[name],claims[name],request["resource_sha256"],ids)
    return dict(**claims,examiner_sha256=_digest(examiner))


def assemble(role, claims, request, receipt, policy, *, signature=None, **prior):
    value = statement(role,claims,request,receipt,policy,**prior)
    if signature is None:
        from supervoid_application.preflight import _json_document
        return _json_document(review.signed_message(role,request,receipt,value))
    envelope = dict(statement=value,signature=pin(signature,128))
    review.verify(role,request,receipt,envelope,policy)
    if role=="isolation":
        review.report(dict(request=request,registration=receipt,owner=prior["owner"],
                           examiner=prior["examiner"],isolation=envelope),policy)
    return envelope
