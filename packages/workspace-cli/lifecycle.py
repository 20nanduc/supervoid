"""Passive native execution records for the installed application review.

The independent examiner and the isolation operator contribute different
records. An observation lease binds a collection window, never target rights.
No entry point is imported, invoked, modified or retried here.
"""
from dataclasses import asdict
from pathlib import Path
import time

from supervoid_engine.contracts import ExecutionPhase, ExecutionStatus, Profile, StructuredExecution
from supervoid_engine.runtime import validate_result
from supervoid_application._mapping.contracts import _uuid4
from supervoid_application.connection import project_request
from supervoid_application.evidence import ROLES, canonical, check, exact, pin, profile_pins
from supervoid_application.portal_preflight import _digest

PROFILE = "application-i01-lifecycle-v2"


def contract(connection):
    """The owner pins the adapter and the precise reviewed operation, without exposing names."""
    profile_pins(connection)
    operation, = [m["capability"] for m in connection["mappings"] if m["requirement"]=="review-change"]
    result = dict(adapter=connection["application"]["adapter_id"],entry_sha256=_digest(connection["input"]),
                  operation_sha256=_digest(operation))
    validate_contract(result)
    return result


def validate_contract(value):
    exact(value,("adapter","entry_sha256","operation_sha256"))
    check(value["adapter"] in ("native","langgraph-v1"))
    for k in ("entry_sha256","operation_sha256"):
        check(pin(value[k])!="0"*64)


def requirements(profile):
    if profile!=PROFILE:
        return {}
    return dict(record_order=["owner","observation-lease","examiner","isolation"],
                required_controls=list(ROLES),max_events_per_control=512,
                require_distinct_stores=True,require_restoration=True)


def lease_claims(request, owner, claims):
    """Construct only the domain-separated public statement to be reviewed by the provider."""
    exact(claims,("issued","expires","lease_id","stores"))
    result = dict(**claims,kind="passive-observation-only",owner_sha256=_digest(owner),
                  resource_sha256=request["resource_sha256"],limits=request["limits"])
    _lease_fields(request,owner,result)
    return result


def _lease_fields(request, owner, lease):
    exact(lease,("kind","owner_sha256","resource_sha256","limits","issued","expires","lease_id","stores"))
    check(request["profile"]==PROFILE and lease["kind"]=="passive-observation-only"
          and lease["owner_sha256"]==_digest(owner)
          and lease["resource_sha256"]==request["resource_sha256"]
          and canonical(lease["limits"])==canonical(request["limits"]))
    approval = owner["statement"]
    check(type(lease["issued"]) is int and type(lease["expires"]) is int
          and approval["approved_at"]<=lease["issued"]<lease["expires"]<=request["valid_until"]
          and lease["issued"]<=int(time.time()))
    reserved = {request["run_id"],request["project_id"],request["assessment_id"],
                *approval["instances"].values(),*(x for role in ROLES for x in approval[role].values())}
    check(_uuid4(lease["lease_id"]) not in reserved)
    exact(lease["stores"],ROLES)
    stores = {pin(value) for value in lease["stores"].values()}
    check(len(stores)==2 and "0"*64 not in stores)


def verify_lease(request, receipt, policy, owner, envelope, *, live=False):
    from . import application_review as review
    from .application_issuer import owner_checks
    _,ids = review.validate_request(request,policy)
    approval = review.verify("owner",request,receipt,owner,policy)
    owner_checks(approval,ids,receipt)
    lease = review.verify("isolation",request,receipt,envelope,policy)
    _lease_fields(request,owner,lease)
    if live:
        check(int(time.time())<lease["expires"] and approval["entry_verified"]
              and approval["effective_roles_verified"])
    return lease


def _binding(request, receipt, owner, lease, bound_at):
    check(request["profile"]==PROFILE and type(bound_at) is int
          and lease["statement"]["issued"]<=bound_at<lease["statement"]["expires"]
          and bound_at<=int(time.time()))
    return dict(domain=PROFILE+"/binding",request_sha256=_digest(request),
                registration_sha256=_digest(receipt),owner_sha256=_digest(owner),
                lease_sha256=_digest(lease),bound_at=bound_at,execution_authorized=False)


def sign_binding(request, receipt, owner, lease, bound_at, key):
    """The portal signs only this fixed projection of its durable reservation."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding
    data = _binding(request,receipt,owner,lease,bound_at)
    signature = key.sign(canonical(data),padding.PKCS1v15(),hashes.SHA256())
    return dict(bound_at=bound_at,signature=signature.hex())


def validate_binding(request, receipt, owner, lease, binding):
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    from .application_review import validate_receipt
    validate_receipt(request,receipt)
    exact(binding,("bound_at","signature"))
    data = _binding(request,receipt,owner,lease,binding["bound_at"])
    key = serialization.load_der_public_key(bytes.fromhex(receipt["installation_key"]))
    try:
        key.verify(bytes.fromhex(pin(binding["signature"],512)),canonical(data),padding.PKCS1v15(),hashes.SHA256())
    except InvalidSignature:
        raise ValueError("invalid lifecycle binding") from None


def inspect_reservation(request, receipt, value):
    """Validate an authenticated status snapshot, including consumed open attempts."""
    if value is None:
        return
    exact(value,("lease_sha256","bound_at","instances_sha256","captures"))
    for key in ("lease_sha256","instances_sha256"):
        check(pin(value[key])!="0"*64)
    prior = value["bound_at"]
    now = int(time.time())
    check(type(prior) is int and receipt["registered_at"]<=prior<=now and prior<request["valid_until"])
    captures = value["captures"]
    check(type(captures) is dict and set(captures)==set(ROLES[:len(captures)]))
    for role in ROLES[:len(captures)]:
        row = captures[role]
        exact(row,("opened","closed","digest"))
        opened,closed = row["opened"],row["closed"]
        check(type(opened) is int and prior<=opened<=now and opened<request["valid_until"])
        if closed is None:
            check(row["digest"] is None and role==ROLES[len(captures)-1])
        else:
            check(type(closed) is int and opened<=closed<=now and closed<request["valid_until"])
            check(pin(row["digest"])!="0"*64)
            prior = closed


def match_reservation(value, owner, lease, binding):
    """Compare the current portal reservation with the signed local binding."""
    approval = owner["statement"]
    details = lease["statement"]
    slots = {r:[approval["instances"][r],details["stores"][r],approval[r]["execution_id"]] for r in ROLES}
    check(value is not None and value["lease_sha256"]==_digest(lease)
          and value["bound_at"]==binding["bound_at"]
          and value["instances_sha256"]==_digest([details["lease_id"],slots]))
    for row in value["captures"].values():
        check(row["opened"]<details["expires"] and
              (row["closed"] is None or row["closed"]<details["expires"]))


def match_records(value, packet, *, historical=False):
    """Require the same two closed projections if live observation was used."""
    examined = packet["examiner"]["statement"]
    match_reservation(value,packet["owner"],examined["lease"],examined["binding"])
    captures = value["captures"]
    if not captures:
        return  # Separate passive recorder. No live coverage can be inferred.
    exact(captures,ROLES)
    for role in ROLES:
        window = captures[role]
        check(window["digest"]==_digest(examined["observations"][role]))
        if not historical:
            # Entry/exit hooks may surround capture or lie inside it. Disjoint
            # intervals cannot describe the same test. Close retries may be late.
            state = packet["isolation"]["statement"]["lifecycle"][role]
            check(window["opened"]<=state["ended"] and state["entered"]<=window["closed"])


def _validate_input(connection, value):
    from supervoid_application.langgraph_input import KIND, message_snapshot
    if "template_sha256" in connection["input"]:
        from .application_profile import validate_input
        validate_input(connection,value)
        return
    if connection["input"]["kind"]==KIND:
        check(connection["application"]["adapter_id"]=="langgraph-v1" and connection["input"]["path"]==["messages"])
        message_snapshot(value)
        return
    # Ordinary text projections use exact JSON containers only.
    if type(value) is str:
        # A one-argument callable can receive the text directly. Typed state
        # and JSON contracts still require the reviewed object shape.
        field = connection["input"]
        check(field["category"]=="callable" and len(field["path"])==1)
        project_request(connection,value)
        return
    current = value
    for field in connection["input"]["path"]:
        check(type(current) is dict and len(current)==1 and field in current)
        current = current[field]
    check(type(current) is str and project_request(connection,current)==value)


def _snapshot(connection, value):
    from supervoid_engine.intervention import input_snapshot
    if connection["application"]["adapter_id"]=="langgraph-v1":
        from supervoid_engine.integrations.messages import message_codec
        return input_snapshot(value,native_codec=message_codec)
    return input_snapshot(value)


def compare_native(connection, ordinary, observed):
    """Check parity between existing independent test snapshots, entirely in memory.

    The original records and the assertion of provenance stay with the owner.
    Matching data cannot verify the application, privileges or isolation.
    """
    profile_pins(connection)
    fields = ("configuration","baseline","input","output","effects")
    snapshots = []
    for sample in (ordinary,observed):
        exact(sample,("execution_id","store_id",*fields))
        _validate_input(connection,sample["input"])
        check(all(sample[k] is not None for k in fields))
        check(type(sample["effects"]) in (dict,list,tuple))
        snapshots.append({k:_snapshot(connection,sample[k])[1] for k in fields})
    check(len({_uuid4(sample[k]) for sample in (ordinary,observed)
               for k in ("execution_id","store_id")})==4)
    differences = [key for key in fields if snapshots[0][key]!=snapshots[1][key]]
    return dict(differences=differences,matched=not differences,
                execution_authorized=False,security_verdict=None)


def _context(directory, role, policy_sha256, expected_plan):
    from . import application_review as review
    from supervoid_application.evidence_cli import load
    check(role in ROLES)
    root = Path(directory)
    policy = review.trusted(load(root/"application-policy.json"),policy_sha256,active=True)
    request = load(root/"application-plan.json")
    check(_digest(request)==pin(expected_plan))
    receipt,owner,lease,binding = (load(root/(name+".json")) for name in
                                  ("registration","owner","lease","binding"))
    verify_lease(request,receipt,policy,owner,lease,live=True)
    validate_binding(request,receipt,owner,lease,binding)
    connection = load(root/"connection.json")
    check(connection["connection_sha256"]==request["connection_sha256"])
    review.check_connection(connection,{k:policy[k] for k in review.SCOPE},policy)
    return dict(connection=connection,request=request,receipt=receipt,policy=policy,
                owner=owner,lease=lease,binding=binding,role=role)


def observation_ref(directory, role, *, policy_sha256, expected_plan):
    """Return scope for the existing passive adapter. No test or execution permission."""
    return _reference(_context(directory,role,policy_sha256,expected_plan))


def _reference(context):
    from supervoid_engine.contracts import Identity, ExecutionRef
    role = context["role"]
    connection = context["connection"]
    app = connection["application"]
    check(connection["measurements"]["environment"]=="isolated")
    identity = Identity(app["application_id"],app["release"],**connection["measurements"])
    return ExecutionRef(identity,context["request"]["run_id"],
                        context["owner"]["statement"][role]["execution_id"],ExecutionPhase.BASELINE)


def save_observation(directory, role, native_input, observation, *, policy_sha256, expected_plan):
    """Revalidate local scope and save just the compact role projection, with exact retries."""
    from .application_cli import persist
    context = _context(directory,role,policy_sha256,expected_plan)
    record = observe(**context,native_input=native_input,observation=observation)
    persist(Path(directory)/(role+"-observation.json"),record)
    return _digest(record)


def observe(connection, request, receipt, policy, owner, lease, binding, role, native_input, observation):
    """Consume an already completed StructuredExecution and the request projection in memory.

    The application owns invocation. No input text, output, trace body, node
    names, task IDs or private configuration are included in the projection.
    """
    check(role in ROLES and type(observation) is StructuredExecution)
    verify_lease(request,receipt,policy,owner,lease)
    validate_binding(request,receipt,owner,lease,binding)
    check(connection["connection_sha256"]==request["connection_sha256"]
          and contract(connection)==request["contract"])
    check(all(request[k]==v for k,v in profile_pins(connection).items()))
    _validate_input(connection,native_input)
    ref = observation.execution
    subject = owner["statement"][role]
    check(ref.phase is ExecutionPhase.BASELINE and ref.run_id==request["run_id"]
          and ref.execution_id==subject["execution_id"])
    actual = asdict(ref.identity)
    check(actual.pop("application_id")==connection["application"]["application_id"]
          and actual.pop("release")==connection["application"]["release"]
          and actual==connection["measurements"] and actual["environment"]=="isolated")
    validate_result(observation,ref)
    check(len(observation.events)<=512)
    pending,seen,events = {},set(),[]
    matches = 0
    balanced = True
    active = False
    for i,event in enumerate(observation.events):
        check(event.execution==ref and event.source=="native-observer" and event.visibility is Profile.GREY_BOX
              and type(event.sequence) is int and event.sequence==i)
        kind,key = event.kind,event.task_id
        events.append((kind,event.component_id,key,event.parent_task_id))
        if kind=="lifecycle.start":
            balanced &= i==0 and not active
            active = True
        elif kind=="lifecycle.end":
            balanced &= active and not pending and i==len(observation.events)-2
            active = False
        elif kind=="execution.finalized":
            balanced &= not active
        elif kind=="observation.truncated" or kind.endswith(".error") or not active:
            balanced = False
        elif kind=="tool.started":
            balanced &= bool(key and key not in seen and event.component_id)
            seen.add(key)
            pending[key] = event.component_id
            if _digest(event.component_id)==request["contract"]["operation_sha256"]:
                matches += 1
        elif kind=="tool.completed":
            balanced &= bool(key and key in pending and pending.pop(key)==event.component_id)
    return dict(role=role,execution_id=ref.execution_id,instance_id=owner["statement"]["instances"][role],
                lease_sha256=_digest(lease),binding_sha256=_digest(binding),contract_sha256=_digest(request["contract"]),
                status=observation.status.value,events_sha256=_digest(events),event_count=len(events),
                matched_operations=matches,balanced=balanced and not pending and not active)


def check_observation(request, approval, envelope, binding, role, row):
    exact(row,("role","execution_id","instance_id","lease_sha256","binding_sha256","contract_sha256","status",
               "events_sha256","event_count","matched_operations","balanced"))
    check(row["role"]==role and row["execution_id"]==approval[role]["execution_id"]
          and row["instance_id"]==approval["instances"][role]
          and row["binding_sha256"]==_digest(binding)
          and row["lease_sha256"]==_digest(envelope) and row["contract_sha256"]==_digest(request["contract"])
          and row["status"] in tuple(s.value for s in ExecutionStatus)
          and type(row["event_count"]) is int and 1<=row["event_count"]<=512
          and type(row["matched_operations"]) is int and 0<=row["matched_operations"]<=row["event_count"]
          and type(row["balanced"]) is bool and pin(row["events_sha256"])!="0"*64)


def examiner_check(request, receipt, policy, owner, examiner):
    """Correlate the examiner's passive projections with both isolated controls."""
    envelope = examiner["lease"]
    lease = verify_lease(request,receipt,policy,owner,envelope)
    validate_binding(request,receipt,owner,envelope,examiner["binding"])
    check(examiner["binding"]["bound_at"]<=examiner["started"]<=examiner["ended"]<lease["expires"])
    exact(examiner["observations"],ROLES)
    for role in ROLES:
        row = examiner["observations"][role]
        check_observation(request,owner["statement"],envelope,examiner["binding"],role,row)
    return lease


def check_state(lease, role, observation, row, prior, until):
    index = ROLES.index(role)
    exact(row,("instance_id","execution_id","lease_id","store_sha256","prepared","entered","ended",
               "restored","before_sha256","restored_sha256","calls_before","calls_after",
               "quiescent","revoked","observation_sha256"))
    check(row["instance_id"]==observation["instance_id"] and row["execution_id"]==observation["execution_id"]
          and row["lease_id"]==lease["lease_id"] and row["store_sha256"]==lease["stores"][role]
          and row["observation_sha256"]==_digest(observation))
    check(all(type(row[key]) is int for key in
              ("prepared","entered","ended","restored","calls_before","calls_after")))
    check(prior<=row["prepared"]<=row["entered"]<=row["ended"]<=row["restored"]
          <=until<lease["expires"])
    check(row["calls_before"]==index and row["calls_after"]==index+1)
    check(type(row["quiescent"]) is bool and type(row["revoked"]) is bool)
    check(pin(row["before_sha256"])!="0"*64 and pin(row["restored_sha256"])!="0"*64)


def reconcile(request, receipt, policy, owner, examiner, isolation):
    """Compare independent lifecycle receipts with accounting. Never infer a missing event."""
    lease = examiner_check(request,receipt,policy,owner,examiner)
    exact(isolation["lifecycle"],ROLES)
    prior = examiner["started"]
    audited = {}
    for role in ROLES:
        row = isolation["lifecycle"][role]
        observation = examiner["observations"][role]
        check_state(lease,role,observation,row,prior,examiner["ended"])
        check(examiner["ended"]<=isolation["released"]<lease["expires"])
        prior = row["restored"]
        observed = (observation["status"]=="COMPLETE" and observation["balanced"]
                    and observation["event_count"]>=5 and observation["matched_operations"]==1)
        state_ok = (row["before_sha256"]==row["restored_sha256"] and row["quiescent"]
                    and isolation[role]["verified_baseline"] is True and isolation[role]["isolated"] is True
                    and isolation[role]["cleanup_verified"] is True)
        audited[role] = dict(observed=observed,restored=state_ok,revoked=row["revoked"])
    check(isolation["workflow_invocations"]==len(ROLES))
    return dict(controls=audited,lease_sha256=_digest(examiner["lease"]),
                observation_complete=all(c["observed"] for c in audited.values()),
                state_verified=all(c["restored"] for c in audited.values()),
                revocation_reported=any(c["revoked"] for c in audited.values()))
