# Inert workflow mapping candidate

These compatibility imports delegate shared mapping contracts to the
`supervoid-application` package. Installed preflight uses a subset for inert
declaration and optional input-schema suggestions. This does not connect the
experimental contracts to a database, runner, policy engine or agent and it
cannot run a workflow.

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

## Adapter-reported workflow and state metadata

The separate `observation_mapping` experiment accepts a bounded immutable
sequence of metadata events supplied by a caller. A run context names the
project, assessment, run, execution, application profile, objective and plan
revision, prior plan snapshot, and a caller-provided workflow fingerprint.
Events can describe an input, tool, state capability, or transition between
steps. Event IDs and strictly increasing sequence numbers prevent accidental
mixing and duplication; a different application, run, assessment, objective,
or prior plan is refused. Missing sequence ranges are recorded without filling
in events.

Matching reported kind and logical resource group adds provisional candidates
to the existing plan while retaining event references. `OBSERVED` here means
**the caller reported that origin**; neither the adapter identity nor event
contents have been independently authenticated. Declared, inferred and reported
sources remain distinguishable. A trace with no detected sequence gaps is not
proof of complete observation, and an empty trace is not proof that no action
occurred. All traces report observation incomplete and independently
unverified; the resulting plan remains unassessed and cannot authorize a run.

The event contract has no argument, output or state-value fields and is not a
general secret scrubber: metadata labels may still be sensitive. The module
does not connect to an agent, register callbacks, enforce passive behavior,
observe a real workflow, establish ownership of IDs, verify fingerprints,
validate transitions against an actual graph, manage external state, or
capture independent evidence. Duplicate delivery and concurrent executions
need adapter- and state-manager-level controls before product integration.

# Experimental bounded metadata receiver

`metadata_collector.py` accepts preconstructed caller-supplied events for one
exact run context in a bounded in-memory buffer. Duplicate IDs, foreign contexts
and non-increasing sequence numbers are rejected. A full or closed collector
returns an explicit result; snapshots expose rejected, capacity-drop and late
event counters. Each counter saturates at 1,000,000, which means at least that
many events were refused. Snapshots are immutable, so obtain a fresh snapshot
to see attempts made after an earlier snapshot or close.

This is a receiver, not an agent hook, independent observer or completeness
proof. It does not register callbacks, inspect application state or execute the
target. Sequence numbers and event provenance are supplied by the caller;
even a gap-free, loss-free snapshot cannot establish that all events were
reported. Labels may contain sensitive metadata. Its lock and in-memory
storage are experimental and have not been qualified for production or for
non-interference with an application's runtime. No assessment is authorized.

## Experimental mapping of collector snapshots

`collected_mapping.py` provides an opt-in mapping path that retains a snapshot
alongside provisional reported-event mappings. The derived plan identifier
includes the trace, refusal counters and closed state; selections against an
older derived plan fail when a fresh snapshot produces a different identifier.
This is mismatch detection, not authentication. Counter values are bounded and
saturate, so further refusals after saturation do not change the identifier.
The caller must get and map a current snapshot before checking selections: a
previously returned snapshot or proposal cannot update itself. Late arrivals
can happen even after a collector has closed.

The existing trace-only mapping API remains available and does not carry
receiver loss counts. Consumers that need these counts must retain the
`CollectedProposal` and its snapshot; the contained proposal plan alone does
not display the counters. Caller-constructed snapshots can contain false
claims. A zero loss count, a closed receiver or matching identifiers do not prove
complete or independent observation, nor do they authorize execution.

## Experimental cooperative callback

`cooperative_observer.py` provides an opt-in callback that a workflow must call
itself with a registered signal key. It never installs a hook or calls the
application. Descriptors are configured before use and may describe input,
tool, state or transition metadata; the callback does not capture arguments,
outputs or state values. Invalid calls and ordinary internal failures are
counted without storing their supplied values. Receiver loss and callback
failure counts are carried into the cooperative mapping identifier. Tests use
synthetic workflows only.

Callbacks can affect timing and consume resources, and the code uses locks.
Non-interference is not established. Interpreter-level exceptions, process
termination, missing callbacks, caller impersonation, tampering and sensitive
configured labels are not controlled. Snapshots and descriptors are untrusted,
counts saturate, and callers must take a fresh snapshot for subsequent changes.
No independent evidence, observation completeness or execution authorization
follows from these callbacks or a no-loss result. This is not connected to the
existing disabled execution bridge, portal or an external agent.

## Fixed synthetic review workflow integration

The repository's `examples/native_review_lab/cooperative_smoke.py` runs the
existing deterministic review application in a fresh temporary SQLite
database. Its opt-in callback reports only wrapper entry and return or error;
it does not observe a tool call, authorization decision or database write.
A separate read-only connection reads the lab's committed status. Tests
compare instrumented and ordinary runs and exercise protected and deliberately
weak synthetic cases. Their identical boundary metadata with different
readbacks shows why callback reports cannot determine an objective verdict.

The example is limited to two fixed lab actors and control variants and removes
its temporary directory after use. It neither accepts a target application path
nor attaches to the production runner. The local readback is same-user lab
code, not an authenticated independent examiner. This experiment cannot establish
an external application's security, actual agent coverage, execution authority,
observer non-interference, or evidence completeness.

## Experimental native runtime event projection

`native_event_mapping.py` projects selected `tool.started` events from an
existing core `StructuredExecution` into the provisional mapping contract.
The caller must supply bounded, explicit exact-component rules, including the
proposed capability, kind and resource; a matching name is not proof of those
semantics. The projection checks the run, execution, application, release and
workflow fingerprint against the supplied context, verifies core record shape,
and retains links to the original event IDs. Project and assessment identifiers
are absent from the core execution reference and remain caller assertions.

The projection stores the native status and events, reports core truncation and
sequence gaps, refuses excessive matching events and binds the derived plan to
the source and rule metadata. Projected UUIDs are generated once per projection;
re-projecting identical input generates new IDs and invalidates old selections.
All labels, source records, fingerprints and mappings remain untrusted. Neither
a complete runtime status nor a matching event establishes completeness,
independent evidence, assessment readiness or execution authority. The helper
never invokes a graph or installs callbacks. A separate deterministic test
exercises the existing LangGraph adapter when its pinned dependencies exist.

The optional `tools/test_langgraph_review_integration.py` additionally invokes
the repository's fixed synthetic SQLite review application through a real
LangGraph tool and the existing core adapter. It compares ordinary and adapter
execution, exercises protected and deliberately weak controls, and reads the
lab's final state through a separate read-only connection. The matching tool
event does not establish the decision, committed state, source authenticity,
complete observation or any external application's verdict. This is not an
integration with the production portal or with a third-party agent.

## Experimental tool-name inventory and suggestions

`native_tool_suggestions.py` groups reported core tool-start component labels,
retains their source event IDs, counts unnamed starts and refuses more than
512 tool-start records. It compares each eligible component name against
explicit caller-supplied, exact normalized aliases for existing objective
requirement IDs. A cross-requirement collision remains ambiguous; several
tools matching one requirement remain separate suggestions. Unmatched and
unsupported labels remain visible without becoming proposals.

Suggested associations are `INFERRED`: a label does not establish the tool's
semantics, authority or resource. There is no automatic rule selection,
resource binding, execution or assessment verdict. Even an empty or gap-free
inventory is not complete, and truncation is surfaced. The inventory and
vocabulary identifiers detect changed inputs, not authenticity. Runtime names
may themselves contain sensitive information. No portal, third-party agent
or production assessment path consumes this experiment.

## Explicit selection of inferred native tool suggestions

`native_tool_selection.py` allows a caller to select a non-ambiguous suggested
component for a specific requirement and explicitly supply a resource label.
Each selection is bound to the complete suggestion snapshot. Stale, unknown,
ambiguous, duplicated, over-cardinality or cross-resource choices are refused.
The resulting mapping retains each reported native event reference and marks
the associated tool capability as `INFERRED`; existing declared proposals
remain distinct. Nothing is selected automatically, and the resource label
is a caller assertion rather than verified access or ownership.

The ordinary mapping's `missing_requirements` describes selections only. Even
when it is empty, the result is unassessed, source claims are unauthenticated,
observation and tool semantics are not verified, and execution is not
authorized. This API is experimental and is not connected to the portal or
the production runner.
