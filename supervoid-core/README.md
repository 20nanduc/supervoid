# ATLAS ENGINE — Base 1.0.0 — stable promotion candidate

Developer-first, workflow-native agent security assessment engine. This is the stable-version promotion of RC2.6-HF02. Final base acceptance
requires stable installed regression, artifact verification and owner approval.
It is not a production-qualified release.
GRAA and Caseproof remain unchanged. No actual MITRE ATLAS or OWASP technique
module ships yet; fixture modules are confined to tests. See docs/ACCEPTANCE.md.

## Install and test (offline core)

Python 3.10+; rc8 qualified on owner Windows Python 3.12.10. In a fresh environment:

    python -m pip install --no-index --no-deps dist/supervoid_engine-1.0.0-py3-none-any.whl
    python -m unittest discover -s tests -v
    supervoid-engine --help

For the real LangGraph integration qualification install the optional dependency
from an approved package source. Do not run against anyone else's workflow.

    python -m pip install "supervoid-engine[langgraph]" --find-links dist
    python -m unittest discover -s tests -v

The real-framework dependency was unavailable in the development environment.
The native qualification test explicitly skips when it cannot import LangGraph.

## RC2.1 scope and compatibility

Contract revision 2 adds framework-neutral execution correlation, structured runtime
events, evidence records, metadata-only model requests/decisions, intervention
requests/decisions and state-session receipts. Existing v1 SAUs, adapters and
client model interface remain supported. The Runner now supplies identity/run ID
in its context and budget/objective collections are immutable snapshots.
RC2.2 adopts structured execution and runtime events in the native Runner path.
RC2.3 adopts typed model decisions and correlated prior observations.
RC2.4 activates request-bound intervention and scoped state sessions. Full evidence
record admission and replay remain RC2.5. See docs/RC2.2.md, docs/RC2.3.md and docs/RC2.4.md.
See docs/RC2.1.md for changes, test evidence and limitations.

## Intended developer API

Existing workflow construction (replace original entry and terminal edges,
rather than adding duplicate edges):

    from supervoid_engine.integrations.langgraph import StartNode, EndNode
    builder.add_node("atlas_start", StartNode())
    builder.add_node("atlas_end", EndNode())
    # START -> atlas_start -> original entry; original exits -> atlas_end -> END
    graph = builder.compile()

For normal execution use the original graph.invoke(input_data, config=config).
For an assessment:

    from supervoid_engine import AgenticRunner, Budget, ChatModelAdapter
    runner = AgenticRunner(
        graph,
        identity=application_identity,
        techniques=selected_technique_ids,
        budget=Budget(max_iterations=10, max_workflow_invocations=25,
                      max_llm_calls=10, timeout_seconds=300),
        policy=approved_test_policy,
        baseline_resource=isolated_resource_id,
        state_adapter=owner_test_state_adapter,
        registry=trusted_module_registry,
        expectations=application_security_expectations,
        capabilities=declared_capabilities,
        llm=ChatModelAdapter(client_owned_chat_model),
    )
    report = runner.invoke(input_data, config=config)

This is the implemented API shape, with application-specific variables intentionally
supplied by the owner. It cannot run an assessment without a registered module
and an authorized isolated test state adapter. The original input is used for
baseline and passed to the module for scenario proposals. The native invocation
receives a dedicated assessment thread_id, observer callback, and correlation metadata;
the caller's configuration is not modified. Assessment returns a report rather than
the normal business output. Ordinary execution does not activate the observer.

## Local reporting

    supervoid-engine --journal .supervoid-engine/events.sqlite runs
    supervoid-engine --journal .supervoid-engine/events.sqlite report RUN_ID
    supervoid-engine --journal .supervoid-engine/events.sqlite events RUN_ID --after 0

The Python API executes assessments; the CLI reads finalized local records.
The JSON report separates coverage from run status and security findings.

## Design boundaries

- Explicit technique selection; objectives resolve through a registered, versioned
  catalogue. Unknown, unsupported or unauthorized selections are accounted for.
- The model is optional and client-provided, selecting a candidate from a typed
  module-generated list or stopping. After an inconclusive outcome the unit can
  propose refined cases using correlated prior observations; the client model
  selects one permitted candidate ID. It cannot supply arbitrary executable input
  or independently authorize dispatch. Omit llm for deterministic operation.
  If a supplied model fails, violates the response contract or lacks authorization
  or budget, do not silently fall back to dispatch. See docs/RC2.3.md.
- One cycle per candidate attempt/decision; baseline counts as a workflow invocation.
  Global cycle, invocation and internal model request budgets are independent.
  A cooperative deadline/cancellation token is checked before dispatch and after
  return; native synchronous calls are not forcibly interrupted.
- First-party trusted in-process modules and owner-provided isolated resources only.
  This is not a Python sandbox or a guarantee about arbitrary callbacks, hidden
  target-side effects, model-provider egress, or third-party adapters.
- Owner must guarantee test-resource isolation and independently measured effects.
  No production use. Cleanup failures keep a persistent resource lease quarantined.
- Raw input, output and model responses are not logged; evidence strings require
  objective-specific permitted values. Source references/IDs and specialist rationale
  must be sanitized by trusted producers. Comprehensive secret scanning is not claimed.
- No dashboard, external workflow assessment, broad technique library, or publishing.

Read docs/CONTRACTS.md for module authoring and docs/ACCEPTANCE.md for release gates.


## Controlled execution (RC2.4)

The existing Runner API remains valid for supported plain-data inputs. The
assessment path now snapshots candidate and baseline input, validates an issued
single-use authorization against the exact payload, scope and verified state,
and delegates only to the native callable. Opaque input objects, cyclic or shared containers are refused. RC2.6 adds
a bounded optional message codec for four exact LangChain message types;
see docs/RC2.6.md for supported fields and qualification limits.
Normal graph.invoke is unaffected. No digest or raw input is persisted.

Use state_adapter_mode="session" with a SessionStateAdapter to enable explicit
multi-resource and intentional state-preservation scenarios. Policy must allow
all resources, prepare/verify/observe/cleanup and explicitly authorize preservation.
Legacy state_adapter remains supported for single-resource independent trials.
An optional CancellationToken can be passed to runner.invoke(..., cancellation=token);
token.cancel() requests a cooperative stop. See docs/RC2.4.md for precise
boundaries, safety assumptions, verification and migration.

## RC2.5 evidence, coverage and replay

See docs/RC2.5.md for the supported contracts and limitations. Reports use schema
2 (additive metadata); original result and coverage_counts fields remain.
Optional FingerprintScope derives digests solely from owner-approved public
structure/configuration labels. ReplayReference(run_id, execution_id) is accepted
as invoke(..., replay=reference), with fresh developer input, authorization and
budgets; only a standalone matching scenario may be re-proposed. This is not
automatic full configuration inspection or exact snapshot replay.
Local journal integrity verification: supervoid-engine --journal PATH verify RUN_ID.

## RC2.6 reusable explicit setup

Use AssessmentSetup(identity, policy, baseline_resource, state_adapter, registry,
expectations, state_adapter_mode="session") to retain owner-approved setup and
setup.runner(graph, techniques=selected_ids, budget=Budget(2,3), llm=optional_model)
for each assessment. Normal graph.invoke is unchanged. The original direct
AgenticRunner API remains supported. Registry.from_installed(*entry_point_names)
loads only named, trusted installed units; explicit techniques and budgets remain
mandatory. See docs/RC2.6.md for the full native synthetic qualification, message
contract and remaining gates. Install the separate second fixture before the full
155-test owner qualification. Stable acceptance remains pending.

## RC2.6-HF02

Corrects RT-017 (single-pass explicit technique selection) and RT-018 (preserve the latest evaluated result on abnormal termination). No new architecture or technique modules. RC8 passed 155/155 installed Windows tests with zero skips. Repeat the complete suite on 1.0.0 before final freeze.
