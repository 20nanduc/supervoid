"""Inert Python syntax inspection; no import, evaluation or target execution.

Outputs are a partial, untrusted syntactic projection. Runtime bindings, wrapped
functions, aliases, defaults and application behavior are not verified.
"""
import ast
from dataclasses import dataclass
from hashlib import sha256
import json

from .input_schema_mapping import InputPlan, add_input_shape, read_input_shape

MAX_SOURCE = 65536
MAX_AST_NODES = 12000
MAX_MEMBERS = 64
MAX_SURFACES = 64
_TYPE_NAMES = {"str":"string", "int":"integer", "float":"number", "bool":"boolean"}


def _symbol(value):
    if type(value) is not str or len(value) > 128 or not value.isidentifier():
        raise ValueError("invalid Python symbol")
    return value


def _module(source):
    if type(source) is not bytes or not 1 <= len(source) <= MAX_SOURCE:
        raise ValueError("invalid source size")
    try:
        tree = ast.parse(source.decode("utf-8-sig"), mode="exec")
        if sum(1 for _ in ast.walk(tree)) > MAX_AST_NODES:
            raise ValueError("source too complex")
        return tree
    except (SyntaxError, UnicodeError, ValueError, RecursionError):
        raise ValueError("Python source refused") from None


def _one(tree, name, classes):
    matches = [node for node in tree.body if isinstance(node, classes) and node.name == name]
    if len(matches) != 1:
        raise ValueError("symbol not found or ambiguous")
    return matches[0]


def _annotation(node, depth=0):
    # Syntactic spelling only: names can be shadowed or annotations changed.
    if depth > 6 or node is None:
        return None
    if isinstance(node, ast.Name) and node.id in _TYPE_NAMES:
        return {"type":_TYPE_NAMES[node.id]}
    if isinstance(node, ast.Constant) and node.value is None:
        return {"type":"null"}
    if (isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name)
            and node.value.id == "list"):
        inner = _annotation(node.slice, depth + 1)
        return None if inner is None else {"type":"array", "items":inner}
    return None


@dataclass(frozen=True, slots=True)
class SyntaxField:
    name: str
    mode: str
    required: bool | None
    has_default: bool
    projected_type: str | None


@dataclass(frozen=True, slots=True)
class Inspection:
    source_digest: str
    inspection_digest: str
    symbol: str
    category: str
    schema_json: bytes
    fields: tuple[SyntaxField, ...]
    unknowns: tuple[str, ...]

    @property
    def runtime_verified(self): return False

    @property
    def execution_authorized(self): return False


def _result(source, symbol, category, entries, flags):
    if len(entries) > MAX_MEMBERS or len({entry[0] for entry in entries}) != len(entries):
        raise ValueError("ambiguous or oversized fields")
    fields, properties, required, unknown = [], {}, [], set(flags)
    for name,mode,is_required,has_default,annotation in entries:
        _symbol(name)
        projected = _annotation(annotation)
        if mode in ("varargs","varkw"):
            projected = None
            unknown.add("variadic-parameters")
        elif projected is None:
            unknown.add("unsupported-annotation")
            # A TypedDict wrapper such as Required/NotRequired can override
            # total=; when unsupported, field requiredness is unknown too.
            if category == "typed-state":
                is_required = None
        else:
            properties[name] = projected
            if is_required is True:
                required.append(name)
        if mode == "positional-only":
            unknown.add("positional-only-binding")
        if is_required is None:
            unknown.add("requiredness-unknown")
        fields.append(SyntaxField(name,mode,is_required,has_default,
                                  None if projected is None else projected["type"]))
    # Keep the projection open: omitted and dynamic runtime fields are unknown.
    schema = {"type":"object", "properties":properties, "required":required,
              "additionalProperties":True}
    encoded = json.dumps(schema,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode("ascii")
    read_input_shape(encoded)
    source_digest = sha256(source).hexdigest()
    binding = json.dumps({"version":1,"category":category,"symbol":symbol,
                          "source_digest":source_digest},sort_keys=True,
                         separators=(",",":")).encode("ascii")
    return Inspection(source_digest, sha256(binding).hexdigest(), symbol, category,
                      encoded, tuple(fields), tuple(sorted(unknown)))


def inspect_callable(source, symbol):
    """Project one top-level function's syntactic parameters; defaults omitted."""
    symbol = _symbol(symbol)
    node = _one(_module(source), symbol, (ast.FunctionDef, ast.AsyncFunctionDef))
    return _inspect_callable_node(source, symbol, node)


def _inspect_callable_node(source, symbol, node):
    args = node.args
    ordered = [(arg,"positional-only") for arg in args.posonlyargs] + [
               (arg,"positional-or-keyword") for arg in args.args]
    default_start = len(ordered) - len(args.defaults)
    entries = [(arg.arg,mode,i < default_start,i >= default_start,arg.annotation)
               for i,(arg,mode) in enumerate(ordered)]
    if args.vararg is not None:
        entries.append((args.vararg.arg,"varargs",None,False,args.vararg.annotation))
    for arg,default in zip(args.kwonlyargs,args.kw_defaults):
        entries.append((arg.arg,"keyword-only",default is None,default is not None,arg.annotation))
    if args.kwarg is not None:
        entries.append((args.kwarg.arg,"varkw",None,False,args.kwarg.annotation))
    flags = {"runtime-not-inspected"}
    if node.decorator_list: flags.add("decorators-present")
    if getattr(node,"type_params",[]): flags.add("type-parameters-present")
    if isinstance(node,ast.AsyncFunctionDef): flags.add("async-callable")
    return _result(source,symbol,"callable",entries,flags)


def _typed_dict_base(node):
    if isinstance(node,ast.Name):
        return node.id == "TypedDict"
    return (isinstance(node,ast.Attribute) and node.attr == "TypedDict" and
            isinstance(node.value,ast.Name) and node.value.id in ("typing","typing_extensions"))


def inspect_typed_state(source, symbol):
    """Project one syntactic TypedDict declaration; no runtime type is loaded."""
    symbol = _symbol(symbol)
    node = _one(_module(source), symbol, (ast.ClassDef,))
    return _inspect_typed_state_node(source, symbol, node)


def _inspect_typed_state_node(source, symbol, node):
    if len(node.bases) != 1 or not _typed_dict_base(node.bases[0]):
        raise ValueError("unsupported state declaration")
    flags = {"runtime-not-inspected"}
    total = True
    if node.decorator_list: flags.add("decorators-present")
    if getattr(node,"type_params",[]): flags.add("type-parameters-present")
    if node.keywords:
        if (len(node.keywords) == 1 and node.keywords[0].arg == "total" and
                isinstance(node.keywords[0].value,ast.Constant) and
                type(node.keywords[0].value.value) is bool):
            total = node.keywords[0].value.value
        else:
            total = None
            flags.add("class-options-unknown")
    entries = []
    for statement in node.body:
        if isinstance(statement,ast.AnnAssign) and isinstance(statement.target,ast.Name):
            entries.append((statement.target.id,"state-field",total,
                            statement.value is not None,statement.annotation))
            if statement.value is not None: flags.add("dynamic-state-body")
        elif isinstance(statement,ast.Pass):
            continue
        elif isinstance(statement,ast.Expr) and isinstance(statement.value,ast.Constant) and (
                isinstance(statement.value.value,str) or statement.value.value is Ellipsis):
            continue
        else:
            flags.add("dynamic-state-body")
    return _result(source,symbol,"typed-state",entries,flags)


def discover_inputs(source):
    """Inspect bounded top-level syntax candidates, without choosing a binding.

    Dynamic definitions, imports, aliases and runtime rebinding are not
    resolved; returned syntax is never proof of a usable application surface.
    """
    tree = _module(source)
    definitions = [node for node in tree.body
                   if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
    supported = [(node.name, "callable", node) for node in definitions
                 if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
    supported += [(node.name, "typed-state", node) for node in definitions
                  if isinstance(node, ast.ClassDef) and len(node.bases) == 1 and _typed_dict_base(node.bases[0])]
    if len(supported) > MAX_SURFACES:
        raise ValueError("too many input surfaces")
    # Cross-kind definitions with the same name are just as ambiguous as two
    # functions with that name. Other bindings remain explicitly unverified.
    counts = {}
    for node in definitions:
        counts[node.name] = counts.get(node.name, 0) + 1
    if any(counts[name] != 1 for name, _, _ in supported):
        raise ValueError("ambiguous top-level symbol")
    return tuple((_inspect_callable_node if kind == "callable" else _inspect_typed_state_node)(source, _symbol(name), node)
                 for name, kind, node in sorted(supported, key=lambda entry: (entry[0], entry[1])))


@dataclass(frozen=True, slots=True)
class CallableInputPlan:
    inspection: Inspection
    input_plan: InputPlan

    def __post_init__(self):
        if (type(self.inspection) is not Inspection or self.inspection.category != "callable" or
                type(self.input_plan) is not InputPlan or
                read_input_shape(self.inspection.schema_json) != self.input_plan.schema):
            raise ValueError("invalid callable input plan")


def propose_callable_input(base, source, symbol, needs, hints, resource_ref):
    """Connect static syntactic projection to the existing inert input planner."""
    inspection = inspect_callable(source,symbol)
    shape = read_input_shape(inspection.schema_json)
    plan = add_input_shape(base,shape,needs,hints,resource_ref,
                           inspection_digest=inspection.inspection_digest)
    return CallableInputPlan(inspection,plan)
