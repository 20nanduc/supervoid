"""Local review connection contract. Never loads, executes or authenticates an application."""
from hashlib import sha256
import json
import os
from pathlib import Path
import stat

from ._mapping.contracts import _label
from ._mapping.declaration_intake import MAX_BYTES
from ._mapping.input_name_suggestions import _normalize
from .portal_preflight import _digest, _REVIEW_NAMES, CARD


def _require(ok):
    if not ok:
        raise ValueError("invalid connection")


def read_local(path):
    """Read a single explicit local regular file. Do not follow links, devices or pipes."""
    path = Path(path).absolute()
    for node in (path,*path.parents):
        _require(not node.is_symlink() and not node.is_junction())
    prior = path.lstat()
    _require(stat.S_ISREG(prior.st_mode) and 0 < prior.st_size <= MAX_BYTES)
    fd = os.open(path,os.O_RDONLY | getattr(os,"O_BINARY",0) | getattr(os,"O_NOFOLLOW",0)
                 | getattr(os,"O_NONBLOCK",0))
    with os.fdopen(fd,"rb") as stream:
        opened = os.fstat(fd)
        _require(stat.S_ISREG(opened.st_mode) and os.path.samestat(prior,opened))
        data = stream.read(MAX_BYTES+1)
        final = os.fstat(fd)
        _require(os.path.samestat(final,path.lstat()) and len(data)==prior.st_size==final.st_size
                 and prior.st_mtime_ns==final.st_mtime_ns and prior.st_ctime_ns==final.st_ctime_ns)
        return data


def save_new(path, document, *, compact=False):
    """Write a new review artifact only. Never replace a prior decision."""
    _require(type(document) is dict)
    raw = json.dumps(document,sort_keys=True,allow_nan=False,indent=None if compact else 2,
                     separators=(",",":") if compact else None).encode("ascii")
    _require(len(raw)<=MAX_BYTES)
    path = Path(path).absolute()
    for node in path.parents:
        _require(not node.is_symlink() and not node.is_junction())
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os,"O_BINARY",0)
    with os.fdopen(os.open(path,flags,0o600),"wb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def measure(workflow, configuration, environment):
    """Fingerprints cover only the selected bytes, never transitive dependencies."""
    _require(all(type(v) is bytes and 1<=len(v)<=MAX_BYTES for v in (workflow,configuration)))
    return dict(environment=_label(environment),workflow_fingerprint=sha256(workflow).hexdigest(),
                configuration_fingerprint=sha256(configuration).hexdigest())


def _choices(preview):
    """Intersect shared resource constraints before looking for a unique declaration."""
    rows = {row["id"]:row["candidates"] for row in preview["requirements"]}
    _require(set(rows)=={"request","review-change","review-readback","boundary-evidence"})
    groups = [{c["resource_ref"] for c in values} for role,values in rows.items()
              if role!="request" and values]
    shared = set.intersection(*groups) if groups else set()
    chosen, gaps, excluded = [],[],[]
    for role,candidates in sorted(rows.items()):
        feasible = [c for c in candidates if role=="request" or c["resource_ref"] in shared]
        if len(feasible)!=len(candidates):
            excluded.append(dict(requirement=role,count=len(candidates)-len(feasible)))
        if len(feasible)==1:
            c, = feasible
            chosen.append(dict(requirement=role,capability=c["capability"],
                               resource_ref=c["resource_ref"],source=c["source"]))
        elif not candidates:
            gaps.append("missing-"+role)
        elif not feasible:
            gaps.append("resource-conflict")
        else:
            gaps.append("ambiguous-"+role)
    return chosen,gaps,excluded


def _input(preview, selected, gaps):
    hints = preview.get("input_suggestions",{})
    if "static_discovery" in preview:
        gaps.append("select-input-surface")
        return None
    if "message_input" in preview:
        _require(preview["application"]["adapter_id"]=="langgraph-v1")
        if "request" in selected and selected["request"]["capability"]!="messages":
            gaps.append("request-field-mismatch")
        return preview["message_input"]
    candidates = [h for h in hints.get("candidates",[]) if h["semantic_role"]=="request-text"]
    if len(candidates)!=1 or hints.get("ambiguous"):
        gaps.append("ambiguous-input" if candidates or hints.get("ambiguous") else "missing-input")
        return None
    field, = candidates
    path = field["path"]
    if not path or any(p["kind"]!="property" for p in path) or field["value_type"]!="string":
        gaps.append("unsupported-input-shape")
        return None
    names = [p["name"] for p in path]
    if "request" in selected and names[-1]!=selected["request"]["capability"]:
        gaps.append("request-field-mismatch")
    if not field["required_by_schema"]:
        gaps.append("optional-input")
    # Other required fields cannot be silently invented by the request codec.
    if any(list(p)!=list(path[:len(p)]) for p in preview.get("required_input_paths",[])) or any(
            f["required_by_schema"] for f in hints["unmatched_fields"]) or any(
            c["required_by_schema"] and c["path"]!=path for c in hints["candidates"]):
        gaps.append("additional-required-input")
    surface = preview.get("static_inspection",{})
    if any(u!="runtime-not-inspected" for u in surface.get("unknowns",[])):
        gaps.append("unsupported-static-input")
    return dict(path=names,kind="string",origin="inferred",schema_digest=hints["schema_digest"],
                symbol=surface.get("symbol"),category=surface.get("category","json-object"),
                open_objects=hints["open_object_count"],runtime_verified=False)


def resolve(preview):
    """Derive the next permitted action, preserving every authority boundary."""
    proposed,gaps,excluded = _choices(preview)
    review = preview.get("mapping_review")
    if review is not None:
        # reviewed_choices has already checked all fields, source and resource scope.
        proposed = review["selections"]
        gaps = ["unreviewed-"+role for role in review["missing"]]
    selected = {row["requirement"]:row for row in proposed}
    if preview["resource_conflicts"]:
        gaps.append("resource-conflict")
    if preview["application"]["adapter_id"] not in ("native","langgraph-v1"):
        gaps.append("unsupported-adapter")
    request = _input(preview,selected,gaps)
    protected = [v for role,v in selected.items() if role!="request"]
    names = {_normalize(row["capability"]) for row in protected}
    if None in names or len(names)!=len(protected):
        gaps.append("shared-capability-needs-disambiguation")
    for row in protected:
        if any(_normalize(row["capability"]) in aliases and role!=row["requirement"]
               for role,aliases in _REVIEW_NAMES.items()):
            gaps.append("role-name-conflict")
    baseline = preview.get("baseline")
    if baseline:
        context = baseline["context"]
        _require(all(context[k]==v for k,v in preview["measurements"].items()))
        if baseline["requires_observation_review"]:
            gaps.append("incomplete-observation")
        for tool in baseline["tools"]:
            if tool["action"]=="resolve-ambiguity":
                gaps.append("ambiguous-observation")
            if tool["action"]=="supply-declaration":
                gaps.append("undeclared-observation")
            for role in tool["roles"]:
                if role in selected and _normalize(selected[role]["capability"])!=_normalize(tool["component"]):
                    gaps.append("observation-choice-conflict")
    gaps = sorted(set(gaps))
    next_action = ("resolve-connection-gaps" if gaps else
                   "review-mappings" if review is None else "verify-authority-and-isolation")
    result = dict(schema_version=1,application=preview["application"],scope=preview["scope"],
        objective_sha256=CARD,measurements=preview["measurements"],snapshot_id=preview["snapshot_id"],
        input=request,mappings=proposed,excluded_by_resource=excluded,gaps=gaps,
        mapping_state="caller-reviewed" if review else "proposed",
        baseline_inventory_id=baseline["inventory_id"] if baseline else None,
        next_action=next_action,required=list(preview["review_plan"]["required"]),
        identity_verified=False,capabilities_verified=False,execution_authorized=False,
        coverage="unassessed",security_verdict=None)
    return dict(result,connection_sha256=_digest(result))


def review_template(connection):
    _require(connection["mapping_state"]=="proposed" and not connection["gaps"])
    return dict(schema_version=1,snapshot_id=connection["snapshot_id"],selections=connection["mappings"])


def require_reviewed(connection):
    _require(connection["mapping_state"]=="caller-reviewed" and not connection["gaps"]
             and connection["execution_authorized"] is False and connection["security_verdict"] is None)
    return connection


def project_request(connection, text):
    """Pure data conversion for an already recomputed connection. No target invocation."""
    _require(type(connection) is dict and not connection.get("gaps")
             and connection.get("execution_authorized") is False
             and connection.get("connection_sha256")==_digest(
                 {k:v for k,v in connection.items() if k!="connection_sha256"}))
    _require(type(text) is str and 0<len(text.encode("utf-8"))<=MAX_BYTES)
    fields = connection["input"]["path"]
    _require(type(fields) is list and 1<=len(fields)<=8 and all(type(p) is str and p for p in fields))
    from .langgraph_input import KIND
    if connection["input"]["kind"]==KIND:
        _require(fields==["messages"] and connection["application"]["adapter_id"]=="langgraph-v1")
        return {"messages":[{"type":"human","content":text}]}
    _require(connection["input"]["kind"]=="string")
    result = text
    for field in reversed(fields):
        result = {field:result}
    return result
