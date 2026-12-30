"""Passive support for one human text request in a LangGraph messages channel.

Recognize only a bounded local schema export or a literal TypedDict annotation.
Names are evidence of a possible shape, never permission or runtime verification.
"""
import ast
from hashlib import sha256

from ._mapping.contracts import _label
from ._mapping.declaration_intake import MAX_BYTES
from ._mapping.python_static_intake import _module, _typed_dict_base

KIND = "langgraph-human-text-v1"


def _require(condition):
    if not condition:
        raise ValueError("unsupported LangGraph message input")


def _input(raw, symbol, open_object):
    return dict(path=["messages"],kind=KIND,origin="inferred",schema_digest=sha256(raw).hexdigest(),
                symbol=symbol,category="typed-state" if symbol else "json-object",
                open_objects=int(open_object),runtime_verified=False)


def exported(raw):
    """Read the human branch of a LangGraph get_input_jsonschema() export.

    The adapter never loads definitions from another file or follows a URL.
    Other variants must be disjoint on the explicit type discriminator.
    """
    from .preflight import _json_document
    _require(type(raw) is bytes and 0<len(raw)<=MAX_BYTES)
    schema = _json_document(raw)
    if type(schema) is not dict or "$defs" not in schema:
        return None
    _require(set(schema)<={"$defs","properties","required","type","title","description","additionalProperties"}
             and schema.get("type")=="object" and schema.get("required")==["messages"]
             and type(schema.get("properties")) is dict and set(schema["properties"])=={"messages"}
             and type(schema.get("additionalProperties",True)) is bool)
    channel = schema["properties"]["messages"]
    _require(type(channel) is dict and set(channel)<={"title","description","type","items"}
             and channel.get("type")=="array" and type(channel.get("items")) is dict)
    items = channel["items"]
    refs = items["oneOf"] if set(items)=={"oneOf"} else [items]
    defs = schema["$defs"]
    _require(type(refs) is list and 1<=len(refs)<=32 and type(defs) is dict and len(defs)<=64)
    tags = set()
    for ref in refs:
        _require(type(ref) is dict and set(ref)=={"$ref"} and type(ref["$ref"]) is str
                 and ref["$ref"].startswith("#/$defs/"))
        name = _label(ref["$ref"][len("#/$defs/"):])
        branch = defs.get(name)
        _require(type(branch) is dict and branch.get("type")=="object" and
                 set(branch)<={"type","properties","required","additionalProperties","description","title"})
        fields = branch.get("properties")
        _require(type(fields) is dict and type(fields.get("type")) is dict)
        tag = fields["type"]
        identity = _label(tag.get("const"))
        _require(set(tag)<={"const","type","default","title","description"} and tag.get("type")=="string"
                 and tag.get("default",identity)==identity and identity not in tags)
        tags.add(identity)
        if identity=="human":
            _require(name=="HumanMessage" and branch.get("required")==["content"]
                     and type(branch.get("additionalProperties",True)) is bool)
            content = fields.get("content")
            _require(type(content) is dict)
            spec = {k:v for k,v in content.items() if k not in ("title","description")}
            _require(spec=={"type":"string"} or
                     (set(spec)=={"anyOf"} and type(spec["anyOf"]) is list and
                      {"type":"string"} in spec["anyOf"]))
    _require("human" in tags)
    return _input(raw,None,schema.get("additionalProperties",True))


def typed_channels(source):
    """Accept only a required messages list, optionally annotated with add_messages."""
    found = []
    for node in _module(source).body:
        if not (isinstance(node,ast.ClassDef) and len(node.bases)==1 and _typed_dict_base(node.bases[0])):
            continue
        fields = [item for item in node.body if isinstance(item,ast.AnnAssign)]
        if not any(isinstance(item.target,ast.Name) and item.target.id=="messages" for item in fields):
            continue
        if (len(node.body)!=1 or node.decorator_list or node.keywords or node.type_params
                or fields[0].value is not None):
            continue
        annotation = fields[0].annotation
        if (isinstance(annotation,ast.Subscript) and isinstance(annotation.value,ast.Name)
                and annotation.value.id=="Annotated" and isinstance(annotation.slice,ast.Tuple)
                and len(annotation.slice.elts)==2):
            item, reducer = annotation.slice.elts
            if not isinstance(reducer,ast.Name) or reducer.id!="add_messages":
                continue
            annotation = item
        if (isinstance(annotation,ast.Subscript) and isinstance(annotation.value,ast.Name)
                and annotation.value.id=="list" and isinstance(annotation.slice,ast.Name)
                and annotation.slice.id in ("HumanMessage","AnyMessage")):
            found.append(_input(source,node.name,True))
    return found


def message_snapshot(value):
    """Reject other actors, prior turns, extra fields and opaque message objects."""
    from supervoid_engine.intervention import input_snapshot
    from supervoid_engine.integrations.messages import message_codec
    _require(type(value) is dict and len(value)==1 and type(next(iter(value))) is str
             and "messages" in value and type(value["messages"]) is list and len(value["messages"])==1)
    item, = value["messages"]
    if type(item) is dict:
        _require(all(type(k) is str for k in item) and set(item)=={"type","content"}
                 and type(item["type"]) is str and item["type"]=="human")
        text = item["content"]
    else:
        from langchain_core.messages import HumanMessage
        _require(type(item) is HumanMessage)
        data = item.__dict__
        _require(type(data.get("type")) is str and data["type"]=="human"
                 and all(type(data.get(k)) is dict and not data[k] for k in ("additional_kwargs","response_metadata"))
                 and data.get("name") is None and (data.get("id") is None or type(data["id"]) is str))
        text = data.get("content")
    _require(type(text) is str and 0<len(text.encode("utf-8"))<=MAX_BYTES)
    return input_snapshot(value,native_codec=message_codec)
