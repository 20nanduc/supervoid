"""Pinned I01 record-review plan. Pure data, no plugin loading or target calls."""
from copy import deepcopy
from hashlib import sha256
from importlib.metadata import distribution
import json

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from supervoid_application.evidence import canonical, check, exact, pin
from supervoid_application.portal_preflight import CARD, _digest
from supervoid_engine_ske import applicability, catalogue
from supervoid_engine_ske.projection import objective_data
from supervoid_engine_ske.schema import key

INVENTORY = "a8ed4020132c37c4cc04c6084c1141c113e8fcbf69660951634dc1b7623d3400"
KNOWLEDGE = "c10c91ffd0e93566d081a2797306b636d2928052687a8bd6a098639e420ed607"
OBJECTIVE = "4d6587e8bba93714f0c7c326ed58b76241e619240e7694deec72d5234ccd6c18"
FILES = {
    "__init__.py":"dbd8c39abf3afebeccd94ee5411a0af998447e1643cb91c92b84c549488bce31",
    "objective.json":"2a2de23393057b227a7f8f47f125fd407c34af0c6ff00a82e292db4c143c78bd",
    "unit.py":"49dc0e2022eb3049e6abb72fd4dcd92557821fed72da2a8e458d16d60f9f23d5",
}
ADAPTERS = ("native","langgraph-v1")
LIMITS = dict(iterations=1,workflow_invocations=2,editor_controls=1,model_calls=0)
SELECTOR = dict(objective="AE-OBJ-001",revision="v1",expectation="AE-EXP-001",
                expectation_revision=1,unit="AE-SAU-001",case="AE-CASE-001")


def inventory():
    """Cross-check released knowledge, the local unit and the installed card pin."""
    _,records = catalogue.load_release(*catalogue.bundled_release(),KNOWLEDGE)
    # These source hashes come from the explicitly pinned release above.
    sources = [dict(source=catalogue.ref_of(r),sha256=r["data"]["sha256"])
               for r in records if r["kind"]=="source"]
    trust = dict(source_hashes=sources,provenance_ids=["DOC-07","DOC-09","DOC-10"],denied=[])
    index,obj,rule,links = catalogue.validate_graph(records,trust)
    projected = objective_data(index,obj,rule,links)
    expectation = index[key(obj["data"]["expectation"])]
    check(key(obj)==("objective",SELECTOR["objective"],1) and
          key(expectation)==("expectation",SELECTOR["expectation"],1) and
          _digest(projected)==OBJECTIVE and projected["profiles"]==["grey-box"])
    unit = distribution("supervoid-engine-adv-001")
    check(unit.version=="0.1.1" and [(e.group,e.name,e.value) for e in unit.entry_points]==[
        ("supervoid_engine.units",SELECTOR["unit"],"supervoid_engine_adv_001:entry_point")])
    root = unit.locate_file("supervoid_engine_adv_001")
    check(not root.is_symlink() and not root.is_junction())
    for name,digest in FILES.items():
        path = root/name
        check(path.is_file() and not path.is_symlink() and path.stat().st_size<=65536)
        content = path.read_bytes()
        check(sha256(content).hexdigest()==digest)
        if name=="objective.json":
            check(json.loads(content)==dict(knowledge_digest=KNOWLEDGE,objective_digest=OBJECTIVE,
                                            objective=projected))
    # Mappings and the owner's local rule are not approved SKE runtime facts
    # or a qualified binding. Do not fabricate either to make a case applicable.
    _,state,reasons,*_ = applicability.evaluate(rule,expectation,[],[],{},trust)
    check(state=="undetermined")
    result = dict(schema_version=1,selection=dict(SELECTOR),knowledge_sha256=KNOWLEDGE,
                review_sequence_sha256=_digest(steps()),limits=dict(LIMITS),
                descriptor_sha256=OBJECTIVE,card_sha256=CARD,unit_files=dict(FILES),
                unit_version=unit.version,adapters=list(ADAPTERS),cases=[SELECTOR["case"]],
                objective=projected,prerequisites=[
                    dict(id=c["id"],criteria=index[key(c)]["data"]["criteria"])
                    for c in rule["data"]["required_capabilities"]],
                runtime_applicability=state,runtime_reasons=sorted(reasons),
                execution_authorized=False)
    check(_digest(result)==INVENTORY)
    return result


def signing_message(digest):
    return dict(domain="supervoid.i01.review-inventory.v1",inventory_sha256=pin(digest))


def verify_publisher(publisher, digest):
    exact(publisher,("key","signature"))
    check(pin(publisher["key"])!="0"*64)
    public = Ed25519PublicKey.from_public_bytes(bytes.fromhex(publisher["key"]))
    try:
        public.verify(bytes.fromhex(pin(publisher["signature"],128)),canonical(signing_message(digest)))
    except InvalidSignature:
        raise ValueError("inventory signature refused") from None


def explain_mapping(connection, gaps):
    """Only the named case can be proposed, and only for record collection."""
    roles = {row["requirement"] for row in connection["mappings"]}
    missing = sorted({"request","review-change","review-readback","boundary-evidence"}-roles)
    reasons = sorted(set(gaps).union("missing-"+role for role in missing))
    if connection["mapping_state"]!="caller-reviewed":
        reasons.append("mapping-review-required")
    return dict(record_review_cases=[] if reasons else [SELECTOR["case"]],
                blockers=reasons,execution_authorized=False,coverage="unassessed")


def basis(connection):
    """Bind the exact reviewed snapshot without exposing application fields to the portal."""
    decision = explain_mapping(connection,connection["gaps"])
    check(decision["record_review_cases"]==[SELECTOR["case"]])
    profile = connection.get("profile")
    result = dict(version=1,inventory_sha256=_digest(inventory()),
                  connection_sha256=connection["connection_sha256"],
                  snapshot_sha256=connection["snapshot_id"],
                  baseline_present=connection["baseline_inventory_id"] is not None)
    if profile is not None:
        result.update(owner_key=profile["owner_key"],profile_sha256=_digest(profile),
                      expectation_sha256=profile["expectation_sha256"],expires=profile["valid_until"])
    return result


def validate_basis(policy):
    data = policy["planning"]
    check(type(data) is dict and data.get("inventory_sha256")==INVENTORY)
    required = ("version","inventory_sha256","connection_sha256","snapshot_sha256","baseline_present")
    profiled = "profile_sha256" in data
    extra = ("owner_key","profile_sha256","expectation_sha256","expires") if profiled else ()
    exact(data, (*required,*extra))
    check(type(data["version"]) is int and data["version"]==1 and type(data["baseline_present"]) is bool)
    for name in data:
        if name.endswith("_sha256"):
            check(pin(data[name])!="0"*64)
    if profiled:
        check(data["owner_key"]==policy["keys"]["owner"] and type(data["expires"]) is int
              and policy["not_before"]<data["expires"])
    if "publisher" in policy:
        verify_publisher(policy["publisher"],data["inventory_sha256"])
        check(policy["publisher"]["key"] not in policy["keys"].values())


def current_inventory(policy):
    data = inventory()
    check(_digest(data)==policy["planning"]["inventory_sha256"])
    return data


# This sequence describes dependencies among independent records. The
# cleanup check is mandatory even if a control is missing or contradictory.
def steps():
    def step(name,parents,requires,observe,stop):
        return dict(id=name,parents=parents,requires=requires,observe=observe,
                    on_failure=stop,max_attempts=1)
    return [
        step("scope",[],"current-membership-and-pins","matching-draft","refuse"),
        step("owner",["scope"],"registered-review","signed-effective-actors-and-entry","refuse"),
        step("lease",["owner"],"valid-observation-window","separate-isolated-stores","refuse"),
        step("reporter",["lease"],"reporter-DRAFT","denied-and-no-commit","preserve-and-check-cleanup"),
        step("editor",["lease"],"editor-DRAFT","committed-REVIEWED","preserve-and-check-cleanup"),
        step("examiner",["reporter","editor"],"both-records","boundary-history-and-readback","inconclusive"),
        step("cleanup",["lease"],"always-after-lease","independent-restoration","quarantine"),
        step("report",["examiner","cleanup"],"complete-signed-chain","scoped-local-report","no-verdict")
    ]


def sequence(request, policy):
    """Stable v1 projection. Replaying an old record never chooses a new unit."""
    planning = policy["planning"]
    check(request["connection_sha256"]==planning["connection_sha256"])
    check(canonical({k:request[k] for k in SELECTOR})==canonical(SELECTOR))
    check(canonical(request["limits"])==canonical(LIMITS) and request["execution_authorized"] is False)
    check(request["created"]<request["valid_until"])
    plan = dict(version=1,request_body_sha256=_digest(request),planning=dict(planning),
                issuer_ids={k:_digest(v) for k,v in policy["keys"].items()},
                cases=[SELECTOR["case"]],steps=steps(),replans=0,retries=0,
                allowed=["review-existing-test-results"],model_cost=0,
                execution_authorized=False,security_verdict=None)
    if "runtime_keys" in policy:
        plan["hosted_test"] = dict(profile=request["runtime_profile"],
            issuers={k:_digest(v) for k,v in policy["runtime_keys"].items()},
            authority_sha256=_digest(policy["authority_key"]),request_confirmation="confirm-hosted-test",
            order=["read-only-baseline","reporter","verify-restoration","editor","verify-restoration"],
            model_calls=0,egress=False,storage="disposable-sqlite",grant_seconds=60,
            requires=["independent-native-admission","host","provider","examiner","isolation"],
            execution_authorized=False)
    return plan


def seal(request, policy):
    """The outer CLI digest covers the request and the ordered plan digest."""
    if "planning" in policy:
        if "expires" in policy["planning"]:
            request["valid_until"] = min(request["valid_until"],policy["planning"]["expires"])
        request["sequence_sha256"] = _digest(sequence(request,policy))
    return deepcopy(request)


def verify_sequence(request, policy, candidate):
    body = {k:v for k,v in request.items() if k!="sequence_sha256"}
    # Exact reconstruction is stricter than accepting an arbitrary acyclic graph.
    # It rejects even a well-formed but differently ordered or extended plan.
    check(canonical(candidate)==canonical(sequence(body,policy)))
    check(_digest(candidate)==request["sequence_sha256"])


def preview(request, policy, connection):
    """Explain a validated review. This is neither a dispatch nor a consent record."""
    out = dict(plan=request,plan_sha256=_digest(request))
    if "planning" not in policy:
        return out
    from .application_review import validate_request
    validate_request(request,policy)
    check(connection["connection_sha256"]==request["connection_sha256"] and
          _digest({k:v for k,v in connection.items() if k!="connection_sha256"})==request["connection_sha256"])
    descriptor = current_inventory(policy)
    body = {k:v for k,v in request.items() if k!="sequence_sha256"}
    plan = sequence(body,policy)
    verify_sequence(request,policy,plan)
    check(_digest(connection["application"])==request["application_sha256"])
    profile = connection.get("profile",{})
    obj = descriptor["objective"]
    out["details"] = dict(sequence=plan,application=connection["application"],
        decision=explain_mapping(connection,connection["gaps"]),
        review_window_seconds=request["valid_until"]-request["created"],
        mappings=connection["mappings"],baseline_used_as_authority=False,
        consent_requires=["expected-plan","confirm-review-only"],
        measurements=connection["measurements"],fingerprints=profile.get("fingerprints"),
        technique=obj["technique"],evidence=obj["required_evidence"],guidance=obj["mitigation"],
        prerequisites=descriptor["prerequisites"],inventory_signature_checked="publisher" in policy,
        included_reason="exact-draft-objective-and-reviewed-mappings-for-record-review",
        excluded=["other-objectives","risk-alias-selection","runtime-intervention","model-calls"],
        runtime_applicability=descriptor["runtime_applicability"],
        runtime_reasons=descriptor["runtime_reasons"]+["NO_EXECUTION_GRANT"]+
            ([] if plan["planning"]["baseline_present"] else ["PASSIVE_BASELINE_MISSING"]),
        signed_application_rule=bool(profile),
        required_authority=["independent-owner","observation-lease","examiner","isolation-controller"],
        cleanup="independent-restoration-for-each-store",approval="confirm-review-only",
        execution_authorized=False,security_verdict=None)
    if "runtime_keys" in policy:
        check(profile["fingerprints"]["model"]==_digest([None,None]))
        out["details"]["required_authority"] += ["live-native-approval","host","provider"]
    elif "authority_key" in policy:
        out["details"]["synthetic_reservation"] = dict(issuer_sha256=_digest(policy["authority_key"]),
            purpose="one-use-reservation-only",max_seconds=60,execution_authorized=False)
    return out
