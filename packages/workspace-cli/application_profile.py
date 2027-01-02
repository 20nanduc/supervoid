"""Optional local application profile for the installed I01 review.

All inputs are explicit local data. No application module, credential, network
endpoint or model is resolved. An owner's signature attests a scoped expectation,
not execution permission, the contents of a store or a current observation.
"""
import json
import platform
from decimal import Decimal
import time
from importlib.metadata import version
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from supervoid_engine.intervention import input_snapshot
from supervoid_application._mapping.contracts import _label, _release
from supervoid_application._mapping.declaration_intake import MAX_BYTES, read_manifest
from supervoid_application._mapping.input_schema_mapping import read_input_shape
from supervoid_application.connection import project_request, read_local, require_reviewed, review_template
from supervoid_application.evidence import canonical, check, exact, pin, profile_pins
from supervoid_application.langgraph_input import KIND, message_snapshot
from supervoid_application.portal_preflight import CARD, _digest, _preview_retrieved, _REVIEW_NAMES
from supervoid_application.preflight import _json_document
from .auto_connect import PREFIX, _candidate_manifest, _hash, _profile, metadata

DOMAIN = "supervoid.i01.application-expectation.v1"
STAMP = PREFIX + "profile-"
OPTIONS = ("fact_key","compatibility_facts","owner_key","expectation","corrections","previous_connection","environment_record",
           "model_config","input_template","observed_at")


class ProfileError(ValueError):
    """Only fixed, public repair instructions may cross the CLI boundary."""


def _checked(remedy, fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except (KeyError,ValueError,TypeError,RecursionError,OSError,OverflowError):
        raise ProfileError(remedy) from None


def enabled(args):
    if getattr(args,"profile",None) is not None:
        return True
    check(all(getattr(args,k,None) is None for k in OPTIONS))
    return False


def _object(path):
    value = _json_document(read_local(path))
    check(type(value) is dict)
    return value


def _nonzero(value):
    check(pin(value)!="0"*64)
    return value


def _read(args, options):
    doc = _object(args.profile)
    exact(doc,("schema_version","application_id","release","adapter_id","framework_version","entry",
               "state","credential_refs","observation_level","providers","model","recorded_at","valid_until"))
    check(type(doc["schema_version"]) is int and doc["schema_version"]==1)
    check(doc["application_id"]==args.application_id and doc["adapter_id"] in ("native","langgraph-v1"))
    check(all(doc[k]==getattr(args,k,doc[k]) for k in ("release","adapter_id")))
    _label(doc["application_id"])
    _release(doc["release"])
    _release(doc["framework_version"])
    check(type(doc["recorded_at"]) is int and type(doc["valid_until"]) is int
          and 0<doc["recorded_at"]<=int(time.time())<doc["valid_until"])
    entry = doc["entry"]
    exact(entry,("kind","symbol"))
    if options["python_source"] is not None:
        check(entry["kind"] in ("callable","typed-state") and _label(entry["symbol"]))
        check(options["python_symbol"] in (None,entry["symbol"]) and
              options["python_kind"] in (None,"discover",entry["kind"]))
        options.update(python_kind=entry["kind"],python_symbol=entry["symbol"])
    else:
        check(entry==dict(kind="json-object",symbol=None))
    state = doc["state"]
    exact(state,("kind","resource_ref","store_sha256"))
    check(state["kind"] in ("disposable-sqlite","isolated-persistent","stateless"))
    check(getattr(args,"review_resource",None) in (None,_label(state["resource_ref"])))
    _nonzero(state["store_sha256"])
    check(doc["observation_level"] in ("grey-box","black-box"))
    refs = doc["credential_refs"]
    check(type(refs) is list and len(refs)<=16 and len({_label(v) for v in refs})==len(refs))
    providers = doc["providers"]
    exact(providers,("identity","examiner","controller"))
    for name in providers.values():
        if name is not None:
            _label(name)
    check(args.environment_record is not None)
    model = doc["model"]
    if model is not None:
        exact(model,("id","revision"))
        _label(model["id"])
        _release(model["revision"])
    check((model is None)==(args.model_config is None))
    check((options["baseline"] is None)==(args.observed_at is None))
    if args.observed_at is not None:
        check(doc["recorded_at"]<=args.observed_at<=int(time.time()))
    return doc


def _measure(doc, args, options, tools, vocabulary):
    # Only the supplied application records and installed reviewer are measured.
    # Never import a declared adapter or infer an application's environment from ours.
    values = options["measurements"]
    modules = {name:_hash(read_local(Path(__file__).with_name(name+".py")))
               for name in ("application_profile","application_cli","application_review","auto_connect","lifecycle","capture","compatibility","client_advice")}
    return dict(workflow=values["workflow_fingerprint"],configuration=values["configuration_fingerprint"],
        application=_digest(doc["application_id"]),release=_digest(doc["release"]),
        model=_digest([doc["model"],_hash(read_local(args.model_config)) if args.model_config else None]),
        adapter=_digest([doc["adapter_id"],doc["framework_version"],version("supervoid-application"),modules]),
        environment=_digest([values["environment"],_hash(read_local(args.environment_record)),
                             platform.python_implementation(),platform.python_version(),platform.system(),platform.machine()]),
        binding=_digest([doc,_hash(tools),_hash(vocabulary),_hash(options["input_rules"]),
                         _hash(options["input_schema"]),_hash(options["python_source"])]))


def _typed(spec, value):
    """Closed, bounded JSON shapes only. No coercion, default inference or extra keys."""
    kind = spec["type"]
    if kind=="object":
        props = spec.get("properties",{})
        check(type(value) is dict and set(spec.get("required",()))<=value.keys()<=props.keys())
        for k,v in value.items():
            _typed(props[k],v)
    elif kind=="array":
        check(type(value) is list)
        for v in value:
            _typed(spec["items"],v)
    else:
        types = {"string":(str,), "integer":(int,), "boolean":(bool,), "null":(type(None),),
                 "number":(int,float)}
        check(type(value) in types[kind])
        if type(value) is int:
            check(abs(value)<2**53)
        if type(value) is str:
            value.encode("utf-8")


def _masked(value, path):
    check(type(value) is dict and all(type(k) is str for k in value))
    key = path[0]
    check(key in value)
    if len(path)==1:
        text = value[key]
        check(type(text) is str)
        return value | {key:""},text
    nested,text = _masked(value[key],path[1:])
    return value | {key:nested},text


def _input_pin(raw, options, field):
    if raw is None:
        return None
    check(field and field["kind"]=="string" and options["input_schema"] is not None)
    schema = options["input_schema"]
    read_input_shape(schema)
    template = _json_document(raw)
    # Reject decimal text that changes numeric value on JSON float round-trip.
    def number(token):
        check(Decimal(str(float(token)))==Decimal(token))
    json.loads(raw.decode("utf-8"),parse_float=number)
    _typed(_json_document(schema),template)
    _,placeholder = _masked(template,field["path"])
    check(placeholder=="" and len(canonical(template))<=MAX_BYTES)
    return input_snapshot(template)[1]


def validate_input(connection, value):
    """Verify an exact JSON projection, including typed non-request defaults."""
    input_snapshot(value)
    masked,text = _masked(value,connection["input"]["path"])
    check(0<len(text.encode("utf-8"))<=MAX_BYTES and len(canonical(value))<=MAX_BYTES)
    check(input_snapshot(masked)[1]==connection["input"]["template_sha256"])
    return text


def project_input(connection, text, *, template=None):
    """Build an inert input value for an explicitly reviewed connection."""
    profile_pins(connection)
    field = connection["input"]
    if "template_sha256" not in field:
        check(template is None)
        result = project_request(connection,text)
        if field["kind"]==KIND:
            message_snapshot(result)
        return result
    result,digest = input_snapshot(template)
    check(type(text) is str and _masked(result,field["path"])[1]=="")
    check(digest==field["template_sha256"])
    node = result
    for part in field["path"][:-1]:
        node = node[part]
    node[field["path"][-1]] = text
    check(validate_input(connection,result)==text)
    return result


def _catalog(raw, state, gaps, aliases):
    """Keep the original bytes pinned. Reject contradictory physical bindings."""
    if raw is None:
        return
    parsed = _json_document(raw)
    rows = parsed["tools"] if type(parsed) is dict else parsed
    check(type(rows) is list)
    for row in rows:
        check(type(row) is dict)
        if "store_sha256" in row:
            if _nonzero(row.pop("store_sha256"))!=state["store_sha256"]:
                gaps.append("resource-conflict")
            elif "resource_ref" in row and row["resource_ref"]!=state["resource_ref"]:
                # Only an explicit common store and signed alias list may unify labels.
                name = row.get("function",row)["name"]
                aliases[_label(name)] = _label(row["resource_ref"])
                row["resource_ref"] = state["resource_ref"]
    return canonical(parsed)


def _corrections(path, candidates, snapshot, manifest):
    ambiguous = {}
    for role in sorted(_REVIEW_NAMES):
        possible = [r["capability"] for r in candidates if r["requirement"]==role]
        if len(possible)>1:
            ambiguous[role] = possible
    if path is None:
        return ambiguous,None
    decision = _object(path)
    exact(decision,("snapshot_sha256","select"))
    selected = decision["select"]
    check(decision["snapshot_sha256"]==snapshot and ambiguous)
    exact(selected,ambiguous)
    for role,name in selected.items():
        check(name in ambiguous[role])
    manifest["declarations"] = [row for row in manifest["declarations"]
        if row["kind"] not in selected or selected[row["kind"]]==row["capability"]]
    return ambiguous,decision


def _expectation(args, request, preview):
    """Only an independently pinned public key authenticates this precise rule."""
    if args.expectation is None:
        return None,[]
    check(args.owner_key is not None)
    env = _object(args.expectation)
    exact(env,("statement","signature"))
    body = env["statement"]
    exact(body,("request","absent"))
    check(canonical(body["request"])==canonical(request))
    absent = body["absent"]
    check(type(absent) is list and len(absent)<=4 and all(type(x) is str for x in absent))
    known = {r["id"] for r in preview["requirements"] if not r["candidates"]}
    observed = {r for t in preview.get("baseline",{}).get("tools",[]) for r in t["roles"]}
    check(len(set(absent))==len(absent) and set(absent)<=known-observed)
    key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(_nonzero(args.owner_key)))
    try:
        key.verify(bytes.fromhex(pin(env["signature"],128)),canonical(dict(domain=DOMAIN,statement=body)))
    except InvalidSignature:
        raise ValueError("owner expectation refused") from None
    return _digest(env),absent


def _prior(path, connection, pins, scope):
    if not path:
        return None
    previous = _object(path)
    profile_pins(previous)
    check(previous["profile"]["scope_sha256"]==scope and previous["scope"]==connection["scope"] and
          previous["application"]["application_id"]==connection["application"]["application_id"])
    prior = previous["profile"]["fingerprints"]
    exact(prior,pins)
    return dict(connection_sha256=previous["connection_sha256"],source="historical-hint",
                changes=sorted(k for k,v in pins.items() if pin(prior[k])!=v),used_as_evidence=False)


def _status(gaps, absent, baseline):
    issues = []
    remedies = {
        "missing-identity":"Supply the independent identity provider reference.",
        "missing-examiner":"Supply an independent read-only examiner reference.",
        "missing-controller":"Supply the isolation controller reference.",
        "missing-owner-key":"Obtain the application owner’s public key independently.",
        "missing-expectation":"Have the application owner verify and sign this request.",
        "resource-conflict":"Reconcile the physical store and logical resource with the owner.",
        "unsupported-state":"Select a supported isolated persistent review store.",
        "restricted-visibility":"Use an approved grey-box profile or keep this scope restricted.",
        "incomplete-observation":"Obtain complete authorized passive records for this snapshot.",
        "additional-required-input":"Supply an explicit input template matching all required fields.",
        "observation-choice-conflict":"Reconcile the observed operation with the reviewed binding.",
        "unmatched-observation":"Reconcile the observed read operation against the declared resource.",
        "shared-provider":"Separate identity, examiner and isolation provider references.",
    }
    for gap in gaps:
        if gap.startswith("missing-") and gap[8:] in absent:
            state,fix = "trusted-absence","Keep this requirement inapplicable for this signed profile."
        elif gap.startswith("ambiguous-"):
            state,fix = "ambiguous","Review only the conflicting candidates for "+gap[10:]+"."
        else:
            state = ("restricted" if gap.startswith("restricted-") else
                     "unsupported" if gap.startswith("unsupported-") else
                     "conflict" if "conflict" in gap or "mismatch" in gap else "unknown")
            fix = remedies.get(gap,"Review the declaration and mapping for "+gap+".")
        issues.append(dict(code=gap,state=state,remedy=fix))
    if not baseline:
        issues.append(dict(code="missing-passive-baseline",state="unknown",
                           remedy="Supply existing authorized baseline metadata and its original context."))
    issues.append(dict(code="no-execution-grant",state="restricted",
                       remedy="Keep execution disabled. A mapping review grants no authority."))
    return issues


def _facts(doc, candidates, preview, signed, observed_at):
    # Time, scope and release apply to the whole ledger. A local observation
    # can support a candidate but cannot establish the operation's semantics.
    facts = []
    def add(kind, value, source, confidence):
        facts.append(dict(kind=kind,value=value,source=source,confidence=confidence,verified=False))
    add("entry",doc["entry"]["kind"],"profile","declared")
    add("resource",doc["state"]["resource_ref"],"profile","declared")
    add("subject","reporting-only","owner" if signed else "objective","signed-rule" if signed else "required")
    add("subject","authorized-editor","owner" if signed else "objective","signed-rule" if signed else "required")
    for role,value in doc["providers"].items():
        if value is not None:
            add("provider",role,"profile","declared")
    field = preview["connection"]["input"]
    if field:
        add("request",field["path"],field["category"],"inferred")
    for row in candidates:
        add("tool",row["capability"],row["origin"],"declared" if row["origin"]=="catalog" else "inferred")
        add(row["requirement"],row["capability"],"vocabulary","inferred")
    baseline = preview.get("baseline")
    if baseline:
        for row in baseline["tools"]:
            add("tool",row["component"],"passive-metadata","observed-unverified")
    return dict(schema_version=1,recorded_at=doc["recorded_at"],valid_until=doc["valid_until"],
                scope=preview["scope"],application_id=doc["application_id"],release=doc["release"],facts=facts,
                observed_at=observed_at,observation=baseline,
                topology="supplied surfaces only",refresh="on expiry or any dependency change")


def _finish(connection, profile, entry_pin, extra=()):
    field = connection["input"]
    gaps = list(connection["gaps"])
    if field:
        field = dict(field,profile_sha256=_digest(profile))
        if entry_pin:
            field.update(kind="typed-object-v1",template_sha256=entry_pin)
            gaps = [g for g in gaps if g!="additional-required-input"]
    gaps = sorted(set(gaps).union(extra))
    result = dict(connection,input=field,profile=profile,gaps=gaps,next_action="resolve-connection-gaps")
    if not gaps:
        result["next_action"] = ("review-mappings" if result["mapping_state"]=="proposed"
                                 else "verify-authority-and-isolation")
    result.pop("connection_sha256")
    return dict(result,connection_sha256=_digest(result))


def build(args, data, peer, options, *, reviewed=False):
    """Rebuild the entire local decision from current inputs before every use."""
    options = dict(options)
    doc = _checked("check-profile-version-entry-environment-and-validity",_read,args,options)
    app = _profile(doc["application_id"],doc["release"],doc["adapter_id"],options)
    tools,vocabulary,advice = metadata(args,options)
    state = doc["state"]
    pins = _measure(doc,args,options,tools,vocabulary)
    if advice:
        pins["binding"] = _digest([pins["binding"],_hash(advice)])
    conflicts,aliases = [],{}
    manifest,candidates,gaps,provenance = _candidate_manifest(app,data,peer,options,
        _catalog(tools,state,conflicts,aliases),vocabulary,state["resource_ref"],advice)
    for candidate in candidates:
        candidate["declared_resource"] = aliases.get(candidate["capability"],candidate["resource_ref"])
    gaps.extend(conflicts)
    scope = _digest([data["assessment"],data["access_binding"],peer,CARD])
    key = _nonzero(args.owner_key) if args.owner_key is not None else None
    template = read_local(args.input_template) if args.input_template else None
    snapshot = _digest([scope,pins,manifest,_hash(template),key])
    ambiguous,decision = _checked("review-ambiguous-choices-against-current-snapshot",
                                  _corrections,args.corrections,candidates,snapshot,manifest)
    if decision:
        gaps = [g for g in gaps if g not in {"ambiguous-"+r for r in ambiguous}]
    stamp = STAMP+_digest([snapshot,decision])
    for row in manifest["declarations"]:
        row["source"] = stamp
    parsed = read_manifest(canonical(manifest))
    preview = _checked("check-current-scope-and-passive-records",
                       _preview_retrieved,parsed,data,peer,**options)
    connection = preview["connection"]
    entry_pin = _checked("check-required-types-and-empty-request-field",
                         _input_pin,template,options,connection["input"])
    if state["kind"]=="stateless":
        gaps.append("unsupported-state")
    if doc["observation_level"]!="grey-box":
        check(options["baseline"] is None)
        gaps.append("restricted-visibility")
    providers = []
    for role,provider in doc["providers"].items():
        if provider is None:
            gaps.append("missing-"+role)
        else:
            providers.append(provider)
    if len(set(providers))!=len(providers):
        gaps.append("shared-provider")
    baseline = preview.get("baseline")
    if baseline and not any(t["action"]=="review-binding" and t["roles"]==["review-readback"]
                            for t in baseline["tools"]):
        gaps.append("unmatched-observation")
    proof = dict(schema_version=1,scope_sha256=scope,snapshot_id=connection["snapshot_id"],
                 application=app,project_id=args.project_id,assessment_id=args.assessment_id,
                 fingerprints=pins,owner_key=key,template_sha256=entry_pin,
                 correction_sha256=_digest(decision),store_sha256=state["store_sha256"],
                 resource_aliases=aliases,
                 observed_at=args.observed_at,valid_until=doc["valid_until"])
    request = dict(profile=proof,objective="AE-OBJ-001",revision="v1",expectation="AE-EXP-001",
                   expectation_revision=1,resource=state["resource_ref"],bindings=connection["mappings"],
                   input=connection["input"],reporter="denied-no-commit",editor="committed-REVIEWED",
                   before="DRAFT",after="REVIEWED",execution_authorized=False)
    signed,absent = _checked("verify-owner-key-and-current-signed-rule",
                             _expectation,args,request,preview)
    if key is None:
        gaps.append("missing-owner-key")
    if not signed:
        gaps.append("missing-expectation")
    from .compatibility import explain, assess_facts
    evaluation = _checked("verify-current-independent-capability-facts",assess_facts,args,request,signed,doc["recorded_at"])
    profile = dict(proof,expectation_sha256=signed,correction=decision)
    if absent and evaluation.get("applicability")=="applicable":
        gaps.append("owner-capability-conflict")
    if advice or any(c["reason"]=="structural-hint" for c in candidates):
        if not evaluation.get("statement_sha256"):
            gaps.append("missing-compatibility-facts")
    if evaluation.get("statement_sha256"):
        profile["valid_until"] = min(profile["valid_until"],evaluation["valid_until"])
        if evaluation["applicability"]!="applicable":
            gaps.append("capabilities-"+evaluation["applicability"])
        profile["fingerprints"] = dict(pins,binding=_digest([pins["binding"],evaluation["statement_sha256"]]))
    proposed = _finish(connection,profile,entry_pin,gaps)
    gaps = proposed["gaps"]
    result = dict(connection=proposed,candidates=candidates,provenance=provenance,
        manifest_sha256=_digest(manifest),gaps=gaps,execution_authorized=False,capabilities_verified=False,
        security_verdict=None,executable=False,next_action="resolve-gaps" if gaps else "review-proposal",
        correction_snapshot=snapshot,ambiguous=ambiguous,correction=decision,
        expectation_request=request,expectation_signature_checked=bool(signed),
        prerequisites=_status(gaps,absent,baseline),
        ledger=_facts(doc,candidates,preview,signed,args.observed_at),
        previous=_checked("use-same-scope-previous-connection",_prior,
                          args.previous_connection,connection,pins,scope))
    from .review_plan import explain_mapping
    result["case_selection"] = explain_mapping(proposed,gaps)
    result["fact_review"] = evaluation
    result["compatibility"] = explain(provenance["operations"],candidates,gaps,signed=bool(signed),
        absent=absent,evaluated=evaluation if evaluation.get("statement_sha256") else None)
    check(len(canonical(result))<=MAX_BYTES)
    if not reviewed and args.accept_proposal is None:
        return dict(result,proposal_sha256=_digest(result))
    check(not gaps)
    if not reviewed:
        check(pin(args.accept_proposal)==_digest(result))
    choices = review_template(proposed)
    reviewed_preview = _preview_retrieved(parsed,data,peer,mapping_review=canonical(choices),**options)
    saved = _finish(reviewed_preview["connection"],profile,entry_pin)
    return manifest,choices,require_reviewed(saved)
