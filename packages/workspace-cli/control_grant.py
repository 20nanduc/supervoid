"""One-use synthetic control reservations. No launch, signing or observer privileges."""
import time
from uuid import uuid4

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from supervoid_application._mapping.contracts import _uuid4
from supervoid_application.evidence import ROLES, canonical, check, exact, pin
from supervoid_application.portal_preflight import _digest

from . import lifecycle, review_plan


def statement(request, receipt, policy, owner, lease, binding, role, *, issued=None, nonce=None):
    """Reconstruct every claim from the registered review and independent operator settings."""
    check(role in ROLES and "authority_key" in policy)
    details = lifecycle.verify_lease(request,receipt,policy,owner,lease,live=True)
    lifecycle.validate_binding(request,receipt,owner,lease,binding)
    review_plan.current_inventory(policy)
    now = int(time.time())
    if issued is None and nonce is None:
        issued,nonce = now,str(uuid4())
    check(type(issued) is int and binding["bound_at"]<=issued<=now)
    expires = min(issued+60,details["expires"])
    check(now<expires)
    approval = owner["statement"]
    check(_uuid4(nonce) not in {request["run_id"],request["project_id"],request["assessment_id"],
          details["lease_id"],*approval["instances"].values(),*(approval[r]["execution_id"] for r in ROLES)})
    domain = ("supervoid/i01/hosted-test-request/v1" if "runtime_keys" in policy
              else "supervoid/i01/synthetic-control-reservation/v1")
    return dict(domain=domain,nonce=nonce,
                issued=issued,expires=expires,issuer_sha256=_digest(policy["authority_key"]),
                plan_sha256=_digest(request),binding_sha256=_digest(binding),role=role,
                subject_sha256=_digest(approval[role]),attempt=approval[role]["execution_id"],
                instance=approval["instances"][role],store_sha256=details["stores"][role],
                profile_sha256=policy["planning"]["profile_sha256"],**request["contract"],
                **{k:request[k] for k in ("project_id","assessment_id","principal_sha256",
                  "installation_sha256","run_id","policy_sha256","sequence_sha256","objective",
                  "revision","measurements_sha256","mapping_sha256","resource_sha256","limits")})


def verify(grant, request, receipt, policy, owner, lease, binding, role):
    exact(grant,("statement","signature"))
    claims = grant["statement"]
    check(type(claims) is dict and type(claims.get("issued")) is int and type(claims.get("nonce")) is str)
    expected = statement(request,receipt,policy,owner,lease,binding,role,
                         issued=claims["issued"],nonce=claims["nonce"])
    check(canonical(claims)==canonical(expected))
    public = Ed25519PublicKey.from_public_bytes(bytes.fromhex(policy["authority_key"]))
    try:
        public.verify(bytes.fromhex(pin(grant["signature"],128)),canonical(expected))
    except InvalidSignature:
        raise ValueError("invalid control approval") from None
    return expected


def result(request, role, digest, claimed_at, expires):
    check(type(claimed_at) is int and request["created"]<=claimed_at<expires<=request["valid_until"])
    return dict(state="consumed",run_id=request["run_id"],role=role,grant_sha256=pin(digest),
                claimed_at=claimed_at,expires=expires,execution_authorized=False,security_verdict=None)
