# Inert workflow mapping candidate

This module explores a framework-independent planning contract. It is not wired
to the CLI, database, portal, runner, observer, policy engine or an agent. It
collects no application data and cannot run a workflow.

An objective plan identifies a versioned set of logical requirements and a
bounded directed acyclic graph of steps. A step references requirements and
other steps. A requirement names an extensible capability kind, a logical
resource group and the minimum/maximum number of candidate choices. Candidate
facts are explicitly supplied by a caller and bound to an application profile,
requirement, capability and opaque resource reference. Facts retain their
source and whether they were declared, observed or inferred.

`propose_plan` groups matching facts and describes a requirement as missing,
one-candidate or multiple-candidates. Multiple candidates are not assumed to
be incompatible. `select_mappings` accepts only listed choices, enforces the
stated cardinality and rejects different resource references in a shared
resource group. Choices carry a content identifier of the complete proposal
snapshot, so changing the assessment, application profile, plan or facts makes
old choices stale. This identifier detects a mismatch; it does not authenticate
metadata or a reviewer.

Empty or partial selections remain possible. Even a complete selection always
reports `readiness = unassessed` and `execution_authorized = false`. The module
performs no automated source inspection or semantic reasoning, does not validate
that a proposal really exists or acts on the intended resource, and does not
verify reviewer identity, permissions, expiry, independent observation,
state isolation or recovery. Profile labels do not establish application or
configuration fingerprints. The resource references are bounded opaque labels,
not a general schema for target data. All these are future integration gates.

This candidate coexists with the earlier `contracts.propose_mappings` function.
The earlier function treats distinct candidates as a conflict; this experiment
instead allows explicit multiple choices when the requirement says they are
needed. No existing caller's behavior is changed.

## Developer declaration intake

The separate `declaration_intake` experiment parses a bounded JSON byte string
with an exact versioned shape: `schema_version`, `application`, and
`declarations`. Each declaration names a capability, extensible kind, logical
resource group, opaque resource reference and source label. Unknown fields,
duplicate JSON keys, duplicate declarations and excessive inputs are refused.
The application profile requires an explicit application ID, release, input
schema ID and adapter ID. No file is read by this module.

For each objective requirement, exact matches of declared kind and logical
resource group are passed to the existing proposal planner as **declared**
candidates. Capability names are not hard-coded and unrelated declarations are
ignored for matching. Missing and multiple candidates remain unresolved. The
normalized complete declaration is included as a content digest in the
proposal snapshot, including declarations that did not match: changing it makes
previous choices stale. Reordering equivalent declarations does not. This
digest is not a signature, does not authenticate the developer, and is not a
fingerprint of executable application code or configuration.

This exact-tag matching only helps with information an integrator has already
structured. It does not discover agent inputs, analyze source or schemas, infer
semantics, verify state, connect a framework, or authorize execution. The
resource group is a declared logical relationship, not proof that operations
refer to the same real resource. The declarations and associated choices must
be verified independently before any future readiness decision.

## Input-shape proposals

The separate `input_schema_mapping` experiment parses bounded JSON Schema
metadata supplied as bytes and enumerates typed field paths, including nested
objects and array items. Property path segments and array-item segments have
different representations, so a literal dotted property is not mistaken for a
nested field. Required markers describe only what the supplied schema states;
array-item paths are never considered guaranteed because an array can be
empty. Open objects are reported explicitly.

The supported subset has a root object; object `properties`, `required` and
boolean `additionalProperties`; array `items`; primitive `type`; and bounded
`title` and `description`. Unsupported keywords and types, including `$ref`,
combinators, default values and constraints, are refused rather than ignored.
This is not a general JSON Schema validator, and the schema is not checked
against the actual application.

A caller separately supplies semantic-role hints for specific schema paths.
Exact role and type matches generate input-field proposals alongside the
existing declaration candidates. Hints are marked declared or inferred, never
observed; no meaning is inferred from field names. Missing hints and type
mismatches remain missing, and multiple matches remain candidates for review.
The complete schema, hints, input needs and prior plan affect the proposal
snapshot. Changing them makes older choices stale. The identifier does not
prove who supplied the schema or that it describes the actual application.

No target values are read, generated or transformed. This experiment does not
extract schemas from an agent, resolve references, choose values, adapt input
formats, establish execution identity, verify semantics, or authorize a run.

## Passive Python syntax projection

The `python_static_intake` experiment accepts a bounded UTF-8 source byte string
and an explicitly named top-level function or syntactic `TypedDict` class. It
uses Python's AST parser only: it does not import the source, evaluate
annotations or defaults, follow imports, execute decorators, read files, or
call a target. It returns field names, syntactic parameter modes, whether a
default was present, a partial type projection, and explicit unknowns. Default
values, docstrings and source text are not returned.

The deliberately small supported annotation subset is `str`, `int`, `float`,
`bool`, `None`, and nested `list[...]` of supported types. Unannotated fields,
union types, `Any`, `Annotated`, `Required`/`NotRequired`, external classes,
variadic parameters and other unsupported forms remain unknown. TypedDict
requiredness also remains unknown when an unsupported wrapper could override
`total`. Positional-only parameters, async functions, decorators, dynamic class
bodies and unrecognized class options are marked; they are not implemented as
runtime bindings. Function projection is always open to unknown fields.

A caller may connect a callable projection to the previous input planner with
explicit semantic-role hints. The complete source byte fingerprint and symbol
are bound into the resulting proposal snapshot, so changes make older choices
stale. This is an identifier for mismatch detection, not a publisher signature
or proof of the actual runtime. Python names and `TypedDict` syntax may be
shadowed; decorators, wrappers, imports, generated code, configuration,
dependencies and actual behavior can differ from the source projection. The
state projection describes a class declaration and is not treated as a
callable's input schema automatically. This module is not a Python sandbox.

No semantic roles, target permissions, workflow transitions, state effects,
inputs or outputs are verified. The input planner remains unassessed and
execution unauthorized, including when all syntactic fields have selections.
Actual application inspection, owner review, dependency fingerprinting and a
separately authorized runtime adapter remain future gates.

An experimental local command can preview a developer-selected Python source
file using this parser:

```text
python -I -B tools/inspect_python_candidate.py --source path/to/agent.py --entrypoint invoke
```

Add `--state-class StateName` only when the file has that top-level syntactic
TypedDict declaration. The command reads at most 64 KiB from a regular `.py`
file, refuses detected links, and emits only the source digest, symbol names,
field names, type projections and unknowns. It does not include source text or
default values. The output still contains potentially sensitive structural
metadata; review it before sharing. These path checks are not a race-proof
sandbox against another process modifying the source during inspection. This
command is an experimental source-tree tool, not yet an installed product CLI
feature, and it does not invoke or authenticate an application.

## Objective-supplied name suggestions

`input_name_suggestions` can compare supplied aliases for semantic roles with
field names in a projected input shape. It uses bounded exact normalized token
matches only; it does not use a model or hard-code a particular agent's names.
A field matching more than one role is reported as ambiguous and produces no
automatic hint. Multiple fields matching one role remain multiple candidates.
All emitted hints are inferred and unverified. Unknown names, unsupported
annotations and unsupported schemas do not become matches.

The experimental inspector command accepts an optional `--rules` path to a
bounded, closed JSON rule specification. The repository includes
`examples/generic-input-rules.json` only as an **unverified demonstration** of
request-text and actor-role suggestions. It is not an objective approval,
policy, attestation or claim that an application's role is authenticated.
Example invocation from the repository root:

```text
python -I -B tools/inspect_python_candidate.py --source path/to/agent.py --entrypoint invoke --rules packages/experimental/assessment_contract/examples/generic-input-rules.json
```

The rule source and snapshot identifier are not authenticated. A caller must
provide and review appropriate vocabulary; a matching name does not establish
its meaning, effective permissions, safe input values or applicability. The
command does not create an assessment or run an agent. Results and ambiguities
may expose application structure and should be reviewed before sharing. An
experimental planning wrapper binds the complete rule content and source
inspection to the proposal snapshot so changing either makes choices stale.
