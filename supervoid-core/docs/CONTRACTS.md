# Base contracts — API version 1, contract revision 4 (candidate)

The prior GRAA Architecture Baseline v2.0 D01–D17 is the reference, refined by
the agreed explicit technique selection, client LLM and internal-only validation.

## Core responsibility map

| Component | Module |
|---|---|
| Agentic Runner | runner.py |
| Native Start/End, observer, intervention via input | integrations/langgraph.py |
| Framework-neutral contracts | contracts.py |
| Independent catalogue, registry and target model | knowledge.py |
| Assessment policy and budgets | governance.py |
| Owner-supplied assessment model interface | model.py |
| State isolation coordinator | state.py |
| Application expectations | contracts.Expectation + Runner applicability |
| Evaluation and remediation contract | evaluation.py |
| Evidence, history and local reporting | journal.py / cli.py |
| Coverage | contracts.Coverage + per-objective report |

## Module authoring

Trusted module classes implement api_version=1, unit_id, version, objective_ids,
propose(context, normal_input) and evaluate(context, scenario, evidence).
Use a separately maintained KnowledgeEngine of Objective records; a module may
also carry its own reviewed catalogue fragment as objectives. Identical catalogue
definitions can be combined; conflicting definitions and duplicate owners are rejected.
The registry can load explicitly trusted installed entry points from
atlas_engine.units with discover=True. Example packaging:

    [project.entry-points."atlas_engine.units"]
    fixture = "trusted_package:FixtureUnit"

A unit returns typed Scenario objects with unique stable IDs, objective ID, approved
resource and operation, and normal-boundary input. It has no Runner or execution
handle in its context. The Runner chooses from permitted untried proposals; after
inconclusive execution the next proposal gets prior verdicts and evidence kinds.
The model may select a candidate ID (legacy index supported) or stop. The unit must abstain from actions
outside the approved isolated environment. In-process trust is mandatory: Python
cannot confine a malicious installed extension by these interfaces.

An Objective has stable ID, source URL and version, technique and optional risk
mapping selectors, supported profiles, capabilities, required evidence kinds,
expectation ID, mitigation and any permitted categorical evidence strings. A
source-backed applicable general invariant can be registered as an authoritative
Expectation by the knowledge maintainer; application-specific requirements come
from the developer. Evidence does not create an expectation. No assumed blanket
prohibitions based on tool existence.

The evaluator requires matching execution IDs, supported evidence visibility,
required kinds, nonconflicting observations and appropriate evidence references.
A FAIL also requires five-field guidance. PASS covers only the executed scenario,
not all possible technique manifestations. Trusted specialist evaluation quality
needs independent technique-specific validation once modules are developed.

## State and native execution

StateAdapter.prepare, observe, cleanup are called on the same resource and execution
ID. Prepare and cleanup must verify a known safe state; false/exception fails closed.
A persistent lease prevents competing runs through the same journal. Resource IDs
must be globally canonical inside that journal. Failed cleanup quarantines the
resource; manual recovery requires verified reconciliation and is not automated.
A native graph may execute internal retries or tool calls beyond the one admitted
invocation. The owner must isolate everything the target can touch; an admitted
scenario's label is not proof of internal enforcement.

Black-box evaluation receives only marked external evidence and no internal
observer events. Declared capabilities must match the authorized evidence profile.
White-box access requires owner-authorized observations; automatic source inspection
is not implemented. Native callback coverage depends on framework support.
No checkpoint resume, arbitrary graph mutation, external intervention or
preemptive hard timeout in this candidate.

## Persistence

SQLite events with monotonic sequence numbers, run IDs, execution IDs and versioned
report schema; finalized reports can be recovered unchanged via CLI. History is scoped
to stable application ID and environment; release and caller-provided fingerprint
fields are preserved, never used to carry security verdicts forward. Full automated
fingerprint generation/comparison and controlled scenario replay are open gates.
The format enables future event transport, but no hosted transport is implemented.


## RC2.1 additive contracts

API_VERSION stays 1 for existing extensions. RC2.1 introduced CONTRACT_REVISION 2; RC2.3 incremented it to 3; RC2.4 increments it to 4.
Existing positional arguments to Scenario, Evidence, NativeExecution,
AssessmentContext and the adapter/model protocols remain supported. Nonempty
identifiers, required evidence, valid enums and typed scalar evidence are now
validated at construction; invalid legacy record shapes fail earlier.
Budget.technique_limits and Objective.evidence_string_values are read-only
Mapping snapshots (nested values are immutable). Use dict(budget.technique_limits)
for JSON serialization, not raw dataclasses.asdict(budget); the Runner does this.

| New record/interface | Purpose | Adoption phase |
|---|---|---|
| ExecutionRef, ExecutionPhase, ExecutionStatus | Identity, run, execution, objective, scenario, iteration and lifecycle status | RC2.2 |
| RuntimeEvent, StructuredExecution, StructuredExecutionAdapter | Ordered, correlated metadata events; no payloads | RC2.2 |
| EvidenceRecord, EvidenceOrigin | Correlation, independent readback vs observation, event/resource refs, visibility | RC2.5 |
| ObservationSummary, ModelRequest, ModelDecision, StructuredAssessmentModel | Bounded, metadata-only candidate selection/stop; previous sanitized evidence references | RC2.3 |
| InterventionRequest, AuthorizationDecision, InterventionAdapter | Exact structural binding to input digest, request fields and policy version | RC2.4 |
| StateSession, StateOperation, StateReceipt, SessionStateAdapter | Scoped resources and verified-operation receipt with evidence references | RC2.4 |

The structural match methods are **not** authenticated authority, verified
readback or a substitute for runtime evidence sufficiency. The future enforcement
layer must verify input digest, current authorization and decision use; a caller
can construct records but cannot thereby authorize execution. Producers must
sanitize metadata IDs/kinds; types alone do not detect secrets. No raw model output
or target data belongs in structured metadata. Prior observation context
requires matching application identity, run, objective and visibility.
Scenario.input_data is a proposal, not authority. RC2.4 snapshots supported plain
data and binds it to the issued decision at the actual input dispatch boundary.
ModelRequest accepts only explicitly listed candidate IDs or stop; it does not
authorize dispatch or enforce counters; RC2.3 activates the structured contract. Candidate refinement can be represented by another unit-generated,
validated candidate, not arbitrary model-generated executable data.


## RC2.2 runtime adoption

The LangGraph adapter implements the structured execution contract via
execute(input, config, ExecutionRef), or the explicitly named execute_structured
method used by Runner. String execution IDs still return NativeExecution.
Legacy custom adapters are supported via a restricted projection of known event
labels; arbitrary strings are no longer persisted as runtime capabilities.
Structured custom adapters can opt in by implementing execute_structured
and returning a correlated StructuredExecution. The Runner accepts only the
supported bounded event schema and correct execution identity.

Observed callbacks describe activity, not proven application effects. Task IDs
are local opaque references; callback order is capture order, not causality.
Unknown or inferred capabilities do not qualify applicability. Nodes/paths
not observed remain unknown. Black-box runs do not persist or expose native
events to the target model or SAUs. Baseline evidence retains only visible,
correlated kinds allowed by pending objective requirements or explicit
baseline.evidence:<kind> capabilities, without values. Such capabilities mean
presence of a classified observation, not a positive value or a security verdict.

Config support: simple data containers and caller-owned callback list objects.
Assessment changes thread/checkpoint/correlation fields and drops caller run_id;
opaque handles and internal Pregel control configuration are unsupported.
The caller's own callbacks are intentionally preserved and may have independent
side effects or network behavior (owner responsibility). Do not supply sensitive
component/metadata identifiers. No full topology discovery, exact causal graph,
checkpoint cleanup/resume, hard timeout or new authorization mechanism.


## RC2.3 model adoption

A client-owned implementation of StructuredAssessmentModel.decide(ModelRequest)
returns ModelDecision(SELECT, candidate_id) or ModelDecision(STOP). Existing
AssessmentModel.choose(candidates, context) still works; structured takes precedence
if both methods exist. ChatModelAdapter accepts the strict JSON select/stop schema
or a legacy JSON index. Direct choose() remains available. See docs/RC2.3.md.

ModelRequest includes the current applicable objective/technique/source version,
required evidence kinds, applicable capability labels, candidate IDs, same-run
same-objective visible prior observations, and remaining budget after reservation
of the current iteration and model call. Earlier positional construction remains
supported; new fields are additive. Current admitted cycle may proceed even when
future cycles remaining are zero. Prior observation references correspond to
parallel evidence_ids in execution.evidence journal events. These are correlation
metadata, not authenticated EvidenceRecord or integrity proof (RC2.5).

Model-facing labels must be non-sensitive ASCII identifiers, 1–128 characters
(alphanumeric, underscore, dot, colon, hyphen); max 256 candidates, 32 prior
observations and 64 KiB projected JSON. The response adapter limits content to
4096 characters and rejects duplicates/extra fields. Oversize/invalid metadata
fails closed without a provider call. The owner must choose safe labels; syntax
is not semantic secret detection. The default chat projection excludes identity,
fingerprints, resource/operation, original inputs/outputs, raw evidence values,
expectation text, raw observations, and provider error details. A custom typed
model receives trusted local identity metadata; its own transport is owner-
controlled. No external credentials or provider dependency are introduced.


## RC2.4 runtime adoption

Scenario gains additive state_resources and session_key fields. Policy gains
state_operations (default prepare/verify/observe/cleanup for legacy compatibility)
and allow_state_preservation (default False). Extra resources are explicitly
allowlisted. The request includes resource set and session key. The Runner uses
a run-local ControlledIntervention issuer/consumer with exact selected objective,
execution identity, request fields, input digest, policy version, and same
issued decision object. Constructed or replayed records grant no authority.
Baseline uses a distinct internal baseline request and the same admission gate.
A one-use state preparation admission is consumed before dispatch. The gate
preserves original Python plain-container types and dictionary order. Unsupported
objects, shared/cyclic containers, nonfinite floats and nonstring keys are
rejected; depth 64, 100000 nodes, encoded size 8 MiB. No hash of input is
persisted; the digest is only a run-local comparison, not a signature.
Config data is separately snapshotted, not included in the input digest;
caller-owned callback objects are trusted references. No arbitrary config
object or input serializer is supported in this revision.

Use state_adapter_mode="session" for the typed prepare/verify/observe/cleanup
protocol. Receipts must match exact session, execution, resource, operation and
verified=True, with producer-supplied evidence references. Readbacks must be
correlated independent EvidenceRecord items; full evidence retention and
authenticity/sufficiency rules remain RC2.5. No automatic proof of a trusted
adapter's claim. Each ordinary execution gets a new session. A nonempty
session_key with explicit policy permission preserves state only within the
same objective/run and exact resource set; verify every resource before each
dispatch, then cleanup once at session/run termination. Overlapping active
sessions are denied. Legacy Boolean adapters retain single-resource support.
Uncertain state preparation/readback/cleanup quarantines affected resources
in the same journal; no automatic release or quarantine recovery.

Optional CancellableExecutionAdapter.execute_cancellable(input,config,ref,
control) may use control.check() or control.is_cancelled() to cooperate with
the deadline and CancellationToken. Standard synchronous adapters still
return before cleanup. Cancellation never establishes a security verdict.
The Runner is synchronous per run; budget reservation is locked, and the
SQLite resource leases coordinate runs sharing the same canonical resource
names and journal, not distributed or target-side authority. See docs/RC2.4.md.

## RC2.5 — Contract revision 5, API version 1

Objective.evidence_types is an optional immutable kind -> "bool"/"int"/"str"
mapping; legacy definitions omit it. Exact type checks distinguish bool from int.
Session readback retains original EvidenceRecord producer ID, sequence, origin,
resource and full ExecutionRef. Legacy readback keeps the legacy Evidence
interface and receives an engine-assigned scoped identifier and explicit
trusted-legacy-readback attribution. No claim of independently authenticated
legacy producer identity. Accepted classified evidence is linked by engine IDs;
malformed/uncorrelated visible required evidence blocks a terminal verdict.
Source/kind and producer IDs must be bounded safe labels; producers must sanitize
labels, values, expectations and specialist guidance. Hidden evidence is excluded.
Integer values must fit 63 bits of magnitude and strings must be objective-allowlisted
and within 128 characters. Baseline values are never retained.

FingerprintScope(workflow, configuration) accepts ordered lists of bounded,
approved public labels, snapshots them and binds both SHA-256 fingerprints to
Identity. Domain-separated versioned canonical encoding. Scope counts, scheme and
incomplete status are recorded; no raw labels are persisted by this mechanism.
Existing owner-supplied fingerprints remain usable but are incomparable to
derived scope records. Do not supply raw secrets or low-entropy secret identifiers.

ReplayReference(run_id, execution_id) references a prior finalized,
integrity-consistent, cleaned run. Runner requires same identity, profile,
declared scope, objective/module version, source and expectation ID/source,
current selected scope and a freshly proposed matching standalone scenario and
resource/operation scope. APE, budget, baseline, state and execution admission
run anew. No stored raw inputs or model invocation for scenario selection in
replay; no exact payload or deterministic outcome guarantee. Stateful chain
replay is unsupported. Caller owns fresh input and config; no automatic rewrite.

Journal adds per-run event-chain hashes and a finalized head/count in a separate
table, transactionally updated. Existing unsealed records remain
legacy-unverified; never resealed or replayed. Corrupt records are refused by
report/events and excluded from history. This is a local consistency check, not
a signature, external anchor, privileged-tamper defense or complete-deletion
detector. CLI verify reports verified/open/legacy-unverified/corrupt/missing.

## Contract revision 6 — additive developer setup and native input

API_VERSION remains 1. AssessmentSetup is a frozen convenience record, not a
security boundary; trusted registry/state objects are owner-controlled. Owner
identity, approved policy, resource, state adapter and expectations are explicit.
Registry.from_installed(*names) selects entry-point names, not technique IDs, and
refuses absent/ambiguous names before loading any. Existing Registry and Runner
APIs remain. The exact built-in native adapter snapshots four exact LangChain
message classes using a bounded typed codec with plain-data fields and explicit
field-set, and refuses unsupported objects. Canonical request binding is retained.
No framework imports in neutral contracts; custom adapters retain plain-data
input. Native run_id is replaced rather than reused. See docs/RC2.6.md.
