# RC2.6 — developer experience and installed end-to-end qualification

Target package 1.0.0rc7, contract revision 6 (extension API_VERSION remains 1).
Entry baseline RC2.5 / 1.0.0rc6, 135/135 Windows on Python 3.12.10,
LangGraph 1.3.0, HF01 test-only SQLite close correction, checkpoint
D:\ADK\checkpoints\ATLAS_ENGINE_RC2.5. No production changes in HF01.
RC2.6 is the final planned base-engine development phase, NOT final base acceptance.

## Entry audit and scope

| Finding | Evidence in RC2.5 | RC2.6 delta |
|---|---|---|
| RT-001 | test_installed_extension only discovers an entry point | Two independently installed fixture distributions selected by name and executed |
| RT-002 | Runner requires repeated owner configuration; discover=True loads all installed entry points | AssessmentSetup and explicit Registry.from_installed |
| RT-004 | RC2.2 proved plain-data native callback/checkpoint fidelity; input_snapshot rejects native message classes | Optional bounded message codec, exact request binding, UUID native run-id handling and integrated proof |
| RT-016 | Separate observer, model, policy, state and evidence tests lack one complete installed native vertical slice | New developer experience qualification with real native graph, mock client model, independent state and two fixture units |

GO within D01/D02/D05/D11/D12/D13 and unchanged authority boundaries.
No real ATLAS or OWASP technique, external agents, live models, hosted UI,
WSAE, auto technique selection or universal native-input support.

## Developer setup and usage

Existing direct AgenticRunner(...) API is unchanged. AssessmentSetup carries
explicit owner identity, policy, isolated resource, trusted state adapter,
registry and authoritative expectations; it validates baseline scope and
state adapter method availability, not actual isolation. State and registry
are trusted owner objects and must not be changed during a run.
Select techniques and budget for each runner; optional model defaults to None.

    from atlas_engine import AssessmentSetup, Registry, Budget, ChatModelAdapter
    from atlas_engine.integrations.langgraph import StartNode, EndNode
    # Wire START -> atlas_start -> existing entry; all supported exits -> atlas_end -> END.
    # Keep original business nodes, graph compilation, input and normal config.
    registry = Registry.from_installed("internal_fixture", "internal_second_fixture")
    setup = AssessmentSetup(identity, policy, isolated_resource, owner_state_adapter,
                            registry, expectations, state_adapter_mode="session")
    runner = setup.runner(graph, techniques=["FIXTURE.SECOND"],
                          budget=Budget(2, 3, 2),
                          llm=ChatModelAdapter(client_model))
    report = runner.invoke(input_data, config=config)
    normal = graph.invoke(input_data, config=config)

The names above are synthetic test-only entry points, not production techniques.
Use only vetted installed modules. from_installed checks all names are unique,
present and unambiguous before loading; discover=True remains explicit trust of
all entry points. Loading trusted Python is not a sandbox. Technique IDs select
scope independently of extension names. No auto-authorization, auto-budget,
implicit baseline resource, inferred ASEM expectation or hidden hosted model.

## Native input contract

Plain-data canonical digest remains unchanged. The exact built-in LangGraphAdapter
also accepts the exact HumanMessage, AIMessage, SystemMessage and ToolMessage
classes from optional langchain_core, with complete declared Pydantic fields,
plain-data content/metadata/tool-call fields and explicit field-set metadata.
Canonical digest tags class, field-set, field order, value types and structure.
No arbitrary serializers, pickle, dynamic class selection, subclass, private or
extra field state, nested native objects in message fields, opaque artifacts,
shared/cyclic input objects, nonfinite floats or non-string mapping keys.
Reject a reconstruction that changes fields. Limits remain depth 64, 100000
visited elements, 8 MiB encoded canonical data; roundtrip checks count against
the traversal bound. Native checkpoint serialization is framework-controlled,
not ATLAS journal persistence. Native messages are not a core dependency.
The same snapshot function is used at run, proposal, admission and native input
boundaries; mutated candidate or requested data cannot reuse its digest.
Explicit native UUID run_id is accepted at top-level config and removed by
the native adapter, as with other caller run IDs. Caller config is not modified.
Callbacks are trusted owner-provided; opaque configurable values, callback
managers, async/stream/resume APIs and generic native object support remain
unqualified. Custom adapters retain plain-data snapshots.

## Qualification

Install the candidate wheel in a clean venv and separately install both fixture
packages from tests/extension_fixture and tests/extension_fixture_second.
The synthetic fixtures are not part of the engine distribution. Run the
13 tests in test_developer_experience.py, then all 148 tests with pinned
LangGraph 1.3.0 and both fixture distributions installed. No unexplained skips.
The native integrated case checks actual graph business/tool effects, caller
callbacks and configuration, independent baseline/assessment checkpoint threads,
owner cleanup of assessment checkpoints, native messages, mock model selection,
both fixture units, protected/vulnerable results, journal integrity, evidence IDs
and CLI report. Native denied/missing-End controls use the same Runner.
The offline structured test is separate evidence; it does not substitute for
the native integrated case. The evidence source is independent synthetic state
readback, not merely a refusal or node callback.

## Red-team disposition and residuals

| Findings | Supported evidence / remaining boundary |
|---|---|
| RT-001, RT-002 | Installed structured execution and explicit reusable owner setup; native end-to-end and developer usability beyond fixture remain to qualify |
| RT-003/005/006 | RC2.3 77/77: bounded selection/refinement/stop, metadata-only model projection; not arbitrary model-generated input |
| RT-004/016 | RC2.2 native tests previously owner-qualified; RC2.6 integrated native and message tests must pass on owner Windows |
| RT-007/010/011/013/014 | RC2.4 102/102: request-bound admission, state receipts, immutable supported snapshots, cooperative stop; no arbitrary Python/target-side isolation or hard preemption |
| RT-008/012 | RC2.2 61/61: supported correlated observations and baseline readback provenance; traces not complete topology |
| RT-009/015 | RC2.5 135/135 after test-only HF01: evidence admission and integrity, scoped history/replay; trusted producers, local hash chain not external anchor, owner-declared fingerprints, no raw exact replay |

D01/D02/D12/D13 native reference integration, D03 partial topology, D04 input
boundary only, D05 modular installed units, D06 explicit selection only, D07
independent counted bounds/cooperative stop, D08 versioned objective catalogue
without real technique coverage, D09 WSAE deferred, D10 isolated owner adapter
and scoped receipts, D11 developer setup/API, D14 separate authority and
expectations, D15 scoped history/replay, D16 objective-level coverage, and D17
guidance without autonomous repair. G01–12/G14 and M01–12 addressed by synthetic
qualification across stages; broader comparative G13, real model providers,
external workflows, complete white-box inspection, full topology coverage and
real technique quality deferred. No security assurance from test counts.
HOLD final freeze until owner proves installed native suite, verifies artifact
and checkpoint, and explicitly accepts the base. Final 1.0.0 packaging only
after that acceptance.
