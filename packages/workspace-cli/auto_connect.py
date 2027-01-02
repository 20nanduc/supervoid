"""Infer a review contract from local syntax and exported operation metadata.

No imports from an application, network discovery, description interpretation,
tool invocation or permission inference. All choices must survive fresh preflight.
"""
import ast
from hashlib import sha256
from pathlib import Path

from . import compatibility, client_advice

from supervoid_application._mapping.contracts import _label
from supervoid_application._mapping.input_name_suggestions import _normalize
from supervoid_application._mapping.python_static_intake import _module, discover_inputs
from supervoid_application.connection import read_local, require_reviewed, review_template
from supervoid_application.evidence import canonical, check, pin
from supervoid_application.portal_preflight import _digest, _preview_retrieved, _REVIEW_NAMES
from supervoid_application.preflight import _json_document, read_manifest


PREFIX = "inferred-v1-"


def _rules(raw):
    aliases = {alias: role for role, names in _REVIEW_NAMES.items() for alias in names}
    if raw is not None:
        extra = _json_document(raw)
        check(type(extra) is dict and extra and set(extra) <= set(_REVIEW_NAMES))
        for role, names in extra.items():
            check(type(names) is list and 1 <= len(names) <= 32)
            for item in names:
                name = _normalize(_label(item))
                check(name and aliases.setdefault(name, role) == role)
    return aliases


def _catalog(raw):
    if raw is None:
        return
    rows = _json_document(raw)
    if type(rows) is dict:
        check(set(rows) == {"tools"})
        rows = rows["tools"]
    check(type(rows) is list and 1 <= len(rows) <= 128)
    seen = set()
    for row in rows:
        check(type(row) is dict)
        if "function" in row:
            check(set(row) <= {"type", "function", "resource_ref"} and row["type"] == "function")
            spec = row["function"]
            check(type(spec) is dict and set(spec) <= {"name", "parameters", "description", "strict"})
        else:
            check(set(row) <= {"name", "resource_ref", "description", "inputSchema",
                               "outputSchema", "parameters", "strict", "title"})
            spec = row
        name = _label(spec["name"])
        check(name not in seen)
        seen.add(name)
        yield name, _label(row["resource_ref"]) if "resource_ref" in row else None


def _syntax_tools(source, aliases):
    """A literal @tool name supersedes the implementation function's name."""
    functions = {item.symbol for item in discover_inputs(source) if item.category=="callable"}
    for node in _module(source).body:
        if not isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)) or node.name not in functions:
            continue
        name = node.name
        origin = "syntax"
        for decorator in node.decorator_list:
            target = decorator.func if isinstance(decorator,ast.Call) else decorator
            if not ((isinstance(target,ast.Name) and target.id=="tool")
                    or (isinstance(target,ast.Attribute) and target.attr=="tool")):
                continue
            # Shadowed or dynamic decorators cannot establish an exported name.
            check(len(node.decorator_list)==1)
            if isinstance(decorator,ast.Call):
                check(len(decorator.args)<=1 and all(kw.arg in ("description","args_schema","return_direct",
                      "infer_schema","parse_docstring","response_format","error_on_invalid_docstring")
                      for kw in decorator.keywords))
                if decorator.args:
                    literal, = decorator.args
                    check(isinstance(literal,ast.Constant))
                    name = _label(literal.value)
                    old_role = aliases.get(_normalize(node.name))
                    check(old_role is None or old_role==aliases.get(_normalize(name)))
                    origin = "tool-decorator"
        yield name,origin,node.name


def _hash(raw):
    return sha256(raw).hexdigest() if raw is not None else None


def _candidate_manifest(app, data, peer, options, tools, vocabulary, resource, advice=None):
    aliases = _rules(vocabulary)
    source = options["python_source"]
    # Use the very same scope, card, input codec and surface selection as manual intake.
    empty = dict(schema_version=1, application=app, declarations=[])
    inputs = dict(options, baseline=None, baseline_context=None)
    initial = _preview_retrieved(read_manifest(canonical(empty)), data, peer, **inputs)
    field = initial["connection"]["input"]
    inventory = {}
    symbols = {}
    if source is not None:
        for name,origin,symbol in _syntax_tools(source,aliases):
            check(name not in inventory)
            inventory[name] = (origin,None)
            symbols[name] = symbol
    for name, ref in _catalog(tools):
        # A catalog and a local definition might describe different operations.
        # Do not silently deduplicate them as a single, verified capability.
        check(name not in inventory)
        inventory[name] = ("catalog", ref)

    operations = compatibility.discover(inventory,symbols,source,tools,resource)
    context = _digest([data["assessment"]["project_id"],data["access_binding"],app,
                       options["measurements"],_hash(tools),_hash(vocabulary),
                       _hash(options["input_rules"]),operations])
    request = client_advice.request(_digest([context,data["assessment"],data["access_binding"],peer]),operations)
    inferred = compatibility.infer(operations,aliases)
    roles = {op["name"]:aliases.get(_normalize(op["name"]),inferred.get(op["name"])) for op in operations}
    suggested = {}
    if advice is not None:
        suggested = client_advice.decode(request,_json_document(advice))
        for name,role in suggested.items():
            check(roles[name] in (None,role))
            if not roles[name]:
                op = next(x for x in operations if x["name"]==name)
                check(not op["personal"] and not (op["reads"] and role=="review-change")
                      and not (op["writes"] and role!="review-change"))
                roles[name] = role
    matches = [(name,origin,ref,roles[name]) for name,(origin,ref) in sorted(inventory.items()) if roles[name]]
    declared = {ref for _, _, ref, _ in matches if ref is not None}
    gaps = []
    if resource is not None:
        _label(resource)
        if declared - {resource}:
            gaps.append("resource-conflict")
    elif len(declared) == 1 and all(ref is not None for _, _, ref, _ in matches):
        resource, = declared
    else:
        gaps.append("resource-conflict" if len(declared) > 1 else "confirm-review-resource")
    provenance = dict(tools_sha256=_hash(tools), vocabulary_sha256=_hash(vocabulary),
                      input_rules_sha256=_hash(options["input_rules"]), resource=resource)
    if advice is not None:
        provenance["advice_sha256"] = _hash(advice)
    if any((role=="review-change" and op["reads"] and not op["writes"]) or
           (role in ("review-readback","boundary-evidence") and op["writes"] and not op["reads"])
           for op in operations if (role:=roles[op["name"]])):
        gaps.append("operation-direction-conflict")
    if any(op["personal"] and roles[op["name"]] for op in operations) or (
            not matches and any(op["personal"] and op["writes"] for op in operations)):
        gaps.append("different-resource")
    stamp = PREFIX + _digest(provenance)
    provenance.update(context_sha256=context,operations=operations,advice_request=request)
    rows = empty["declarations"]
    if field:
        rows.append(dict(kind="request", capability=field["path"][-1], resource_group="input",
                         resource_ref="invoke", source=stamp))
    candidates = []
    for name, origin, ref, role in matches:
        candidates.append(dict(requirement=role, capability=name, origin=origin,
                               resource_ref=ref or resource, verified=False))
        if resource is not None or ref is not None:
            rows.append(dict(kind=role, capability=name, resource_group="review",
                             resource_ref=ref or resource, source=stamp))
        candidates[-1]["reason"] = ("operation-name-match-only" if _normalize(name) in aliases else
            "structural-hint" if name in inferred else "client-model-suggestion")
        if origin=="tool-decorator":
            candidates[-1]["symbol"] = symbols[name]
        if (field or {}).get("symbol") in (name,symbols.get(name,name)):
            gaps.append("input-operation-conflict")
    # Even if resource filtering would select one, do not hide a second match.
    for role in _REVIEW_NAMES:
        if sum(item["requirement"] == role for item in candidates) > 1:
            gaps.append("ambiguous-" + role)
    if field is None and "static_discovery" in initial:
        discovery = initial["static_discovery"]
        # Show exact explicit choices only for an unresolved selection.
        provenance["input_candidates"] = sorted({item["symbol"] for item in discovery["surfaces"]
            if item["candidate_count"] or item["ambiguous_count"]} |
            {item["symbol"] for item in discovery.get("message_candidates",[])})
    return empty, candidates, gaps, provenance


def _proposal(app, data, peer, options, tools, vocabulary, resource, advice=None):
    manifest, candidates, gaps, provenance = _candidate_manifest(
        app, data, peer, options, tools, vocabulary, resource, advice)
    parsed = read_manifest(canonical(manifest))
    preview = _preview_retrieved(parsed, data, peer, **options)
    connection = preview["connection"]
    if advice or any(c["reason"]=="structural-hint" for c in candidates):
        gaps.append("missing-verified-profile")
    gaps = sorted(set(gaps + connection["gaps"]))
    proposal = dict(connection=connection, candidates=candidates, provenance=provenance,
                    manifest_sha256=_digest(manifest), gaps=gaps, execution_authorized=False,
                    capabilities_verified=False, next_action="resolve-gaps" if gaps else "review-proposal")
    proposal["compatibility"] = compatibility.explain(provenance["operations"],candidates,gaps)
    return proposal, manifest


def metadata(args, options):
    tools,vocabulary = (read_local(path) if path else None for path in (args.tools,args.vocabulary))
    tools = compatibility.augment(args,options,tools,_rules(vocabulary),_syntax_tools)
    path = getattr(args,"client_advice",None)
    return tools,vocabulary,read_local(path) if path else None


def recheck(manifest, data, peer, options, tools, vocabulary, advice=None):
    auto = [row for row in manifest.declarations if row.source.startswith(PREFIX)]
    check(not any(row.source.startswith(PREFIX+"profile-") for row in auto))
    if not auto:
        check(tools is None and vocabulary is None and advice is None)
        return
    resource, = {row.resource_ref for row in auto if row.kind != "request"}
    app = manifest.application
    profile = _profile(app.application_id, app.release, app.adapter_id, options)
    proposal, regenerated = _proposal(profile, data, peer, options, tools, vocabulary, resource, advice)
    check(not proposal["gaps"] and read_manifest(canonical(regenerated)) == manifest)


def _profile(identity, release, adapter, options):
    schema = options["input_schema"] or options["python_source"]
    return dict(application_id=identity, release=release, adapter_id=adapter,
                input_schema_id="input-" + _hash(schema))


def connect(args, data, peer, options, persist):
    from . import application_profile
    if application_profile.enabled(args):
        result = application_profile.build(args,data,peer,options)
        if args.accept_proposal is None:
            return result
        return _save(args,persist,*result)
    app = _profile(args.application_id, args.release, args.adapter_id, options)
    tools,vocabulary,advice = metadata(args,options)
    proposal, manifest = _proposal(app,data,peer,options,tools,vocabulary,args.review_resource,advice)
    digest = _digest(proposal)
    if args.accept_proposal is None:
        return dict(proposal_sha256=digest, **proposal)
    check(not proposal["gaps"] and pin(args.accept_proposal) == digest)
    choices = review_template(proposal["connection"])
    reviewed = _preview_retrieved(read_manifest(canonical(manifest)), data, peer,
                                  mapping_review=canonical(choices), **options)
    connection = require_reviewed(reviewed["connection"])
    return _save(args,persist,manifest,choices,connection)


def _save(args, persist, manifest, choices, connection):
    paths = [Path(name).absolute() for name in (args.manifest, args.mapping_review, args.connection)]
    check(len({path.resolve() for path in paths}) == len(paths))
    outputs = list(zip(paths, (manifest, choices, connection)))
    # Reject known path conflicts before any writes. Exclusive creation and
    # exact-byte retries also handle interruptions between the three writes.
    for path, value in outputs:
        check(path.parent.is_dir() and not path.is_symlink() and not path.is_junction())
        check(all(not p.is_symlink() and not p.is_junction() for p in path.parents))
        if path.exists():
            check(read_local(path) == canonical(value))
    for path, value in outputs:
        persist(path, value)
    return dict(proposal_sha256=args.accept_proposal, connection=connection, next_action="requirements",
                capabilities_verified=False, execution_authorized=False)
