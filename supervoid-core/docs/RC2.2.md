# RC2.2 — Structured Runtime Observer and Progressive Workflow Reconnaissance

Date: 10 December 2026. Target package 1.0.0rc3; API_VERSION=1;
CONTRACT_REVISION=2 unchanged. Patch-only. Base: RC2.1 1.0.0rc2,
wheel SHA-256 4b98f2d0b4381f3addb96ccc646ccca54dd4cde1088c622969eb3068bda8357b.
Windows owner qualification: 49/49 tests, 0 skipped, 5.149 s;
checkpoint D:\ADK\checkpoints\ATLAS_ENGINE_RC2.1 and dependency snapshot.
Wheel digest from terminal matches preserved RC2.1 wheel/manifest.
Owner authorized Stage 2.2 after successful entry review.

## Phase-entry red-team audit

| Requirement / finding | Actual RC2.1 evidence | Patch scope |
|---|---|---|
| D01/D12/D13; RT-004 | LangGraphAdapter.execute delegates graph.invoke, overrides thread ID, shallow config dictionaries, callback list | Native invocation retained; copy ordinary config containers, preserve callback objects; isolate assessment thread/checkpoint/correlation fields |
| D02/D04; RT-008 | RuntimeObserver string labels, execution ID metadata only; no ordered task/parent refs | EventRecorder and RuntimeEvent, per-execution correlation, task IDs and capture order, one finalization |
| D03/D15; RT-012 | Runner.execute filters evidence using objective is not None, discards baseline observation; TargetWorkflowModel stores flat facts | Baseline kind-only scoped readback, provenance references, partial observed traces, unknown/inferred not established capabilities |
| D04/G11 | Runner filters black-box native events; structured visibility not yet adopted | Keep native events entirely outside black-box journal/model; baseline visibility gate |
| G02–04/M01–02/M09 | Original actual native lifecycle test, no integrated checkpoint/effect callback proof | Add native and deterministic fixture tests for config, effect fidelity, interruptions and finalization |

Decision: GO for scoped patch; no architecture changes. No actual technique modules,
external workflows, new model control, intervention enforcement, state-session
implementation, replay or dashboard. D06 broader discovery and D09 compositional
analysis remain deferred. References consulted for API semantics:
https://reference.langchain.com/python/langchain-core/callbacks/base/CallbackManagerMixin/on_chain_start
https://reference.langchain.com/python/langchain-core/callbacks/base/CallbackManagerMixin/on_tool_start
https://docs.langchain.com/oss/python/langgraph/persistence
https://docs.langchain.com/oss/python/langgraph/interrupts
Pinned behavior must be tested in owner environment; documentation isn't verification.

## Implementation and boundary

- New runtime.py: per-execution bounded synchronized recorder, opaque local task
  IDs, lifecycle order checks, one finalization, explicit truncation marker,
  legacy event projection and structured result validation.
- LangGraph adapter: native invoke only, callback metadata only; direct string ID
  API supported; structured ExecutionRef API and execute_structured entrypoint.
  Copy simple config data; retain caller-owned callback objects; isolate thread,
  checkpoint and correlation fields; reject opaque config values, private Pregel
  controls or non-list callbacks. Use separate application thread/checkpoint,
  not a promise of full native state isolation or checkpoint cleanup.
- Runner: structured correlated execution and journal records; refuses mismatched
  results; incomplete/interrupt status preserved. Retain baseline classified
  evidence kinds solely for pending authorized objectives, without values.
  Black-box excludes native events entirely. Assessment evidence path and
  expectation ownership remain unchanged. Add reconnaissance report field.
- TargetWorkflowModel: traced node observations with provenance references,
  observed/declared vs inferred/unknown distinction. Callback order is not a
  causal edge: no complete graph, topology inference or tool-effect assertion.
  An explicit baseline.evidence:<kind> capability means a kind was observed,
  not that the evidence value is true or a policy requirement exists.
- Version 1.0.0rc3; valid v1 SAUs/legacy adapter API supported. Unknown legacy
  event strings are not persisted. Legacy adapters have no native task identity
  claim. Valid record shape and allowlist restrictions are documented.
- Runtime records contain metadata only; owner must use sanitized names/IDs
  (alphabet restrictions are not semantic secret detection). No access to raw
  callback arguments, output, errors or interruption payload in the journal.
  Trusted target/callback/adapter boundary remains. Caller callback behavior is
  outside ATLAS ENGINE guarantees; no hard preemption or external-effect proof.

## Test matrix and exit review

| Gate | New tests | Result |
|---|---|---|
| Correlated capture/order and unchanged config/data | test_structured_callback_correlation_config_and_payload | PASS |
| Error/interrupt/missing End, duplicate lifecycle, late callbacks | test_error_interrupt_and_missing_end_finalization, test_duplicate_lifecycle_and_late_events, test_incomplete_native_run_not_complete | PASS |
| Bound trace and correlation | test_bounded_observation_preserves_finalization, test_mismatched_result_rejected | PASS |
| Config refusal | test_opaque_config_and_unsupported_callbacks_refused | PASS |
| Provenance and baseline applicability | test_provenance_distinct, test_baseline_readback_influences_applicability_without_value | PASS |
| Black-box boundary | test_black_box_excludes_internal_events_and_grey_readback | PASS |
| Actual native effect/config/checkpoint/tool callback fidelity | test_native_config_checkpoint_callback_and_effect_fidelity | Pending native dependency |
| Actual native abnormal exit | test_native_interrupt_error_and_missing_end | Pending native dependency |
| Original 49 tests unchanged | 48 passed, original native lifecycle skipped | Pending native dependency |

Fresh Python 3.12.16 cloud venv installed built 1.0.0rc3 wheel and independent
fixture, pip check passed, 61 discovered / 58 passed / 0 failures or errors /
3 skipped (missing LangGraph). Built wheel SHA-256
ea56aca0db3e14721b99fddcb0f176f91d2c6927b5d2cdd76ce9a12050a5e204.
No live model or external agent/workflow. See patch verification/installed-tests.txt.
Native tests are unexecuted here, not claims of compatibility.

Exit decision: GO for manual integration/owner Windows qualification; HOLD stage
acceptance. RT-008 and RT-012 addressed in supported synthetic cases, runtime
native qualification pending; RT-004 partial pending native config/checkpoint
fidelity. RT-005/006/007/009/010/011/013/014/015/016 remain assigned to later
phases. No final base release. Do not start RC2.3 until Windows 61/61,
red-team exit review, owner acceptance and new checkpoint.
