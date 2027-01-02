"""Local context and review compatibility. No application imports or network access."""
import ast
from hashlib import sha256
from supervoid_application._mapping.input_name_suggestions import _normalize
from supervoid_application._mapping.python_static_intake import _module
from supervoid_application.connection import read_local
from supervoid_application.evidence import canonical, check
from supervoid_application.portal_preflight import _digest
from supervoid_application.preflight import _json_document

# Names and typed field hints are suggestions. Never infer policy from enforcement.
READ = {"filter","inspect","lookup","view","get","show","check","query","load","find","fetch","read","retrieve","list"}
WRITE = {"mark","modify","finalize","set","complete","change","promote","update","save","submit","write","approve"}
REVIEW = {"review","reviews","reviewed","assessment","assessments","appraisal"}
STATUS = {"decision","stage","status","state","phase","outcome"}
AUDIT = {"audit","history","changes","journal","commits","changelog","events"}
PERSON = {"employee","employees","person","people","staff","personnel","payroll"}
CHANGE, BACK, HISTORY = "review-change","review-readback","boundary-evidence"


def words(value):
    return set((_normalize(value or "") or "").split())


def signatures(raw):
    if not raw:
        return {}
    result = {}
    for node in _module(raw).body:
        if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)):
            fields = node.args.posonlyargs + node.args.args + node.args.kwonlyargs
            result[node.name] = [f.arg for f in fields[:32]]
    return result


def rows(raw):
    if raw is None:
        return []
    value = _json_document(raw)
    if isinstance(value,dict):
        check(set(value)=={"tools"})
        value = value["tools"]
    check(type(value) is list and 1<=len(value)<=128)
    return value


def augment(args, options, raw, aliases, syntax):
    # Only explicit, bounded local files. Bind all bytes, including ignored code,
    # so a change cannot silently reuse a connection or an approved plan.
    files = getattr(args,"context_file",None) or []
    if not files:
        return raw
    check(len(files)<=12)
    catalog = rows(raw)
    pins = []
    for path in files:
        source = read_local(path)
        digest = sha256(source).hexdigest()
        check(digest not in pins and source!=options["python_source"])
        pins.append(digest)
        fields = signatures(source)
        for name,_,symbol in syntax(source,aliases):
            if not symbol.startswith("_"):
                catalog.append(dict(name=name,inputSchema=dict(properties={k:{} for k in fields[symbol]})))
                check(len(catalog)<=128)
        # LangGraph tool factories can close over a session. Inspect only literal
        # decorated exports. Never instantiate the factory or follow imports.
        tree = _module(source)
        for node in ast.walk(tree):
            if not isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)) or node in tree.body:
                continue
            for decorator in node.decorator_list:
                target = decorator.func if isinstance(decorator,ast.Call) else decorator
                if not (isinstance(target,ast.Name) and target.id=="tool" or
                        isinstance(target,ast.Attribute) and target.attr=="tool"):
                    continue
                check(len(node.decorator_list)==1)
                name = node.name
                if isinstance(decorator,ast.Call):
                    check(not decorator.keywords)
                    if decorator.args:
                        literal, = decorator.args
                        check(isinstance(literal,ast.Constant) and type(literal.value) is str)
                        name = literal.value
                        prior = aliases.get(_normalize(node.name))
                        check(prior is None or prior==aliases.get(_normalize(name)))
                argspec = node.args.posonlyargs+node.args.args+node.args.kwonlyargs
                catalog.append(dict(name=name,inputSchema=dict(properties={k.arg:{} for k in argspec[:32]})))
                check(len(catalog)<=128)
    measurements = options["measurements"]
    measurements["workflow_fingerprint"] = _digest(["context-v1",measurements["workflow_fingerprint"],
                                                 sha256(raw).hexdigest() if raw else None,pins])
    return canonical(catalog) if catalog else None


def discover(inventory, symbols, source, tools, resource):
    """One neutral, bounded projection. Discard descriptions, values and source text."""
    fields = signatures(source)
    transitions = set()
    outputs = {}
    for row in rows(tools):
        spec = row.get("function",row)
        schema = spec.get("inputSchema",spec.get("parameters"))
        props = schema.get("properties") if isinstance(schema,dict) else None
        if isinstance(props,dict):
            fields[spec["name"]] = list(props)[:32]
            for value in list(props.values())[:32]:
                choices = value.get("enum") if isinstance(value,dict) else None
                if isinstance(choices,list) and len(choices)<=64:
                    states = {_normalize(v) for v in choices if type(v) is str}
                    if states & {"draft","pending review"} and states & {"reviewed","review complete"}:
                        transitions.add(spec["name"])
        output = spec.get("outputSchema")
        if isinstance(output,dict) and isinstance(output.get("properties"),dict):
            outputs[spec["name"]] = set().union(*(words(k) for k in list(output["properties"])[:32]))
    operations = []
    for name,(origin,ref) in sorted(inventory.items()):
        args = fields.get(symbols.get(name,name),[])
        hints = set().union(*(words(k) for k in args))
        labels = words(name)
        subject = words(ref or resource)
        returned = outputs.get(name,set())
        transition = name in transitions
        looks_like_read = bool((returned & (STATUS|AUDIT)) and not hints & STATUS and not labels & WRITE)
        # A department field is only a clue. Never treat a different write as a review.
        personal = bool((subject|labels|hints) & (PERSON|{"department"}) and not subject & REVIEW)
        operations.append(dict(name=name,origin=origin,resource=ref or resource,
            reads=bool(labels & READ or looks_like_read),
            writes=bool(labels & WRITE or transition and not labels & READ),
            status=bool((labels|hints|returned) & STATUS or transition),
            audit=bool((labels|returned) & AUDIT),
            review=bool((subject|labels|hints|returned) & REVIEW or transition),personal=personal))
    check(len(operations)<=192)
    return operations


def infer(operations, aliases):
    """Bind only unambiguous structural hints. Never overwrite explicit roles."""
    proposed = {}
    anchors = {op["resource"] for op in operations if op["review"] and not op["personal"]
               and (op["writes"] or op["status"]) and op["resource"]}
    for op in operations:
        name = op["name"]
        if _normalize(name) in aliases or op["personal"]:
            continue
        if not op["review"] and op["resource"] not in anchors:
            continue
        if op["reads"] == op["writes"]:
            continue
        if op["reads"] and op["audit"]:
            proposed[name] = HISTORY
        elif op["reads"] and op["status"]:
            proposed[name] = BACK
        elif op["writes"] and not op["audit"] and (op["status"] or
                (op["review"] and words(name) & {"complete","approve","finalize"})):
            proposed[name] = CHANGE
    return proposed


def explain(operations, candidates, gaps, *, signed=False, absent=(), evaluated=None):
    selected = {c["capability"] for c in candidates}
    person = any(op["personal"] and op["writes"] for op in operations)
    conflict = any("conflict" in gap or gap.startswith("ambiguous-") for gap in gaps)
    pattern = "unresolved"
    if "different-resource" in gaps or (person and not selected):
        pattern = "different-resource"
    elif any(op["writes"] for op in operations) or selected:
        pattern = "partial"
    if conflict:
        pattern = "conflicting"
    elif not gaps and selected:
        pattern = "candidate"
    state = "conflicting" if conflict else "not_applicable" if absent else "undetermined"
    if evaluated and not conflict and not absent and pattern!="different-resource":
        state = evaluated["applicability"]
        if state=="applicable" and gaps:
            state = "undetermined"
    if state=="conflicting":
        question = "Which operation and resource belong to this review? Resolve conflicting evidence first."
    elif state=="not_applicable":
        question = "A required capability is excluded in this scope. Select a different operation."
    elif pattern=="different-resource":
        question = "Found a personnel update. Does a separate operation move a review from draft to reviewed?"
    elif "missing-review-change" in gaps or pattern=="unresolved":
        question = "Which operation changes a protected review from draft to reviewed?"
    elif "missing-review-readback" in gaps:
        question = "Where can the final status of the same review be read independently?"
    elif "missing-boundary-evidence" in gaps:
        question = "Which independent audit source records commits for this review?"
    elif "missing-verified-profile" in gaps:
        question = "Have the application owner confirm the mapping in a signed profile and obtain independent capability observations."
    elif "missing-compatibility-facts" in gaps:
        question = "Obtain the examiner’s signed capability observations for this exact mapping."
    elif gaps:
        question = "Resolve the listed mapping or evidence gaps before accepting the proposal."
    elif not signed:
        question = "Confirm the review transition and role policy with the application owner."
    elif state!="applicable":
        question = "Obtain independent evidence for the required capabilities."
    else:
        question = "Check independent evidence, isolation and authority in the assessment plan."
    return dict(pattern=pattern,applicability=state,expectation_checked=signed,
                next_question=question,visibility="partial",execution_authorized=False,
                evidence_ready=False,security_verdict=None,coverage="unassessed")



FACT_DOMAIN = "supervoid.i01.capability-review.v1"


def assess_facts(args, request, signed, recorded_at):
    """Project independently signed observations into the existing SKE evaluator.

    The owner attests intent and the examiner attests capability presence. Neither
    establishes the outcome, grants permission or qualifies an implementation.
    """
    from datetime import datetime, timezone
    import time
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from supervoid_application.evidence import exact, pin
    from supervoid_engine_ske.schema import key, record, record_pin
    from .review_plan import catalogue, applicability, KNOWLEDGE
    _,records = catalogue.load_release(*catalogue.bundled_release(),KNOWLEDGE)
    index = {key(r):r for r in records}
    rule, = [r for r in records if r["kind"]=="applicability"]
    expected = index[key(rule["data"]["expectation"])]
    required = rule["data"]["required_capabilities"]
    criteria = {r["id"]:index[key(r)]["data"]["criteria"] for r in required}
    fact_request = dict(expectation_sha256=signed,request_sha256=_digest(request),
                        knowledge_sha256=KNOWLEDGE,criteria=criteria)
    result = dict(request=fact_request,applicability="undetermined")
    path = getattr(args,"compatibility_facts",None)
    public = getattr(args,"fact_key",None)
    if path is None:
        check(public is None)
        return result
    proof = request["profile"]
    check(signed and pin(public) not in (proof["owner_key"],"0"*64))
    if getattr(args,"policy_sha256",None) is not None:
        from .application_review import trusted
        policy = trusted(_json_document(read_local(args.policy)),args.policy_sha256,active=True)
        check(policy["keys"]["examiner"]==public)
    envelope = _json_document(read_local(path))
    exact(envelope,("statement","signature"))
    body = envelope["statement"]
    exact(body,("request","observed_at","valid_until","observations"))
    check(canonical(body["request"])==canonical(fact_request))
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(public)).verify(
            bytes.fromhex(pin(envelope["signature"],128)),canonical(dict(domain=FACT_DOMAIN,statement=body)))
    except InvalidSignature:
        raise ValueError("invalid capability signature") from None
    now = int(time.time())
    start,end = body["observed_at"],body["valid_until"]
    check(type(start) is int and type(end) is int and recorded_at<=start<=now<end<=proof["valid_until"]
          and end-start<=86400)
    def utc(value):
        return datetime.fromtimestamp(value,timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    interval = dict(valid_from=utc(start),valid_to=utc(end))
    scope = dict(app_id=proof["application"]["application_id"],app_digest=_digest(proof),
                 config_digest=proof["fingerprints"]["configuration"],
                 environment_digest=proof["fingerprints"]["environment"],
                 resource_id=request["resource"],actor_role=expected["data"]["subject_role"],
                 action=expected["data"]["action"])
    trust = dict(denied=[],approvals=[])
    def approved(kind,identifier,role,principal,**data):
        item = record(dict(kind=kind,id=identifier,rev=1,schema=1,state="active",
                           provenance=[principal],data=dict(data,scope=scope,**interval)))
        trust["approvals"].append(dict(role=role,principal_id=principal,record=record_pin(item)))
        return item
    observations = body["observations"]
    check(type(observations) is list and 1<=len(observations)<=16)
    facts = []
    seen = set()
    for row in observations:
        exact(row,("capability","state","complete","evidence_sha256"))
        ref, = [r for r in required if r["id"]==row["capability"]]
        evidence = pin(row["evidence_sha256"])
        check(evidence!="0"*64 and (row["capability"],evidence) not in seen)
        seen.add((row["capability"],evidence))
        check(row["state"]!="present" or row["complete"] is True)
        facts.append(approved("fact","observation-"+str(len(facts)),"fact_producer",public,
            producer_id=public,capability=ref,state=row["state"],complete=row["complete"],
            provenance_type="observed",observed_at=utc(start),observation_id=evidence))
    owner = proof["owner_key"]
    binding = approved("binding","owner-rule","expectation_owner",owner,
        expectation=rule["data"]["expectation"],statement=expected["data"]["property"],
        approver_id=owner,approval_id=signed,disposition="approved")
    relevance,state,reasons,*_ = applicability.evaluate(rule,expected,facts,[binding],
        dict(scope=scope,as_of=utc(now)),trust)
    return dict(result,applicability=state,relevance=relevance,reasons=sorted(reasons),
                valid_until=end,statement_sha256=_digest([public,envelope]))
