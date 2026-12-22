# RC2.3 — Client-owned model and bounded adaptive decision loop

Date: 10 December 2026. Base: RC2.2 package 1.0.0rc3; target 1.0.0rc4.
API_VERSION=1; CONTRACT_REVISION=3 (additive). Patch-only.
Owner Windows RC2.2: Python 3.12.10, LangGraph 1.3.0, separate fixture
extension 0.0.1, pip check passed, 61/61 passed, no skips, 5.854 s.
Checkpoint D:\ADK\checkpoints\ATLAS_ENGINE_RC2.2; owner-built wheel
SHA-256 60e2b582ca58a0bc553a58ecc740c299b4c8d91cd9f6ce8b0458fc0d003bc645.
All 12 RC2.2 payload hashes confirmed in Windows and reference source.
Owner requested conditional development after architecture alignment.

## Entry red-team audit

| Finding / authority | Actual RC2.2 gap | Scoped RC2.3 treatment |
|---|---|---|
| RT-003 / D05, D07 | Runner calls legacy index selection; no structured stopping or prior correlated feedback | Structured select/stop; new unit-proposed refinements after inconclusive; deterministic candidate selection when no model |
| RT-005 / D05, D08 | ModelRequest/ModelDecision exist but Runner does not use them; limited objective metadata | Activate typed request/decision; include versioned objective/technique, applicable capabilities, required evidence and remaining budgets; legacy compatibility |
| RT-006 / D03, D16 | Context carries verdicts and evidence-kind tuples, not correlated observations | Scoped ObservationSummary and stable local evidence references; no raw values exposed to model |
| D06, D14 / G05–06, M06–07 | Explicit selection and policy gates; budget consumed independently | Preserve explicit scope, filter before model, recheck before native dispatch, stop on denied/exhausted/invalid/unavailable model |
| G11 | Profile filtering exists in RC2.2 | Project only visible correlated evidence metadata; exclude raw input, expectation, source text, native trace, identity/fingerprints from default chat projection |

GO for the phase only. Architecture authority D01–D17 and later phases remain
unchanged. The earlier MVP deferred LLM planning; the owner's later explicit
client-model requirement and RC2 master plan authorize this optional addition.
No autonomous technique discovery. No actual MITRE ATLAS/OWASP modules, real
agent workflows, live model traffic, hosted UI, or new framework integration.

## Developer experience

Use the same AgenticRunner constructor and invoke(input_data, config=config).
Select techniques and Budget(max_iterations, max_workflow_invocations,
max_llm_calls, timeout_seconds, technique_limits) explicitly. Supply
llm=ChatModelAdapter(client_owned_chat_model), a trusted object with decide(request),
a legacy object with choose(candidates, context), or omit llm.

The traditional integration (StartNode/EndNode, compiled native graph) is unchanged.
Policy.allow_model must be True and model call budget positive if a model is
supplied. No implicit credential lookup, hosted backend or provider dependency.
A supplied but denied, exhausted, malformed or failing model does not trigger
silent deterministic dispatch. Without a model, a registered unit's first
eligible untried candidate is selected deterministically.

## Decision cycle and trust boundary

1. Resolve only developer-selected objectives; policy, applicability, expectation,
   profile, iteration and per-technique gates still apply.
2. Registered trusted unit proposes typed Scenario instances, including refined
   candidates based on prior ObservationSummary records following inconclusive
   attempts; the unit owns the payload and its schema. Filter by objective,
   untried candidate IDs, resource and operation allowlist. No model constructs
   or edits native input.
3. Verify invocation/model/deadline allowance and project bounded metadata.
   Count one model request at reservation. Build immutable ModelRequest with
   remaining budget after reservation (current cycle and model counted).
   Time is rounded up to a positive second, cooperative checks are authoritative.
4. Call the client model once. Prefer decide(request); v1 choose still works.
   Default adapter parses JSON select {action: select, candidate_id: listed-id}
   or stop {action: stop}; also accepts legacy zero-based JSON integer. Strict
   keys, no duplicates, no extra data, no arbitrary candidate IDs.
5. Validate membership, check deadline, log accepted selection/stop or denial/
   rejection with fixed reason. Recheck authorization and invocation budget at
   the existing dispatch gate. Only the selected existing candidate is executed.
6. Independently evaluate admitted evidence. On inconclusive, retain summary for
   this objective/run/profile, allow unit to propose other candidate IDs; stop on
   decisive verdict, explicit stop, exhaustion or abnormal state/model outcome.
   Stop before first attempt => unassessed. Stop/failure after inconclusive
   preserves the last inconclusive result; invalid/unavailable model => run ERROR.
   No retries, no model-generated evidence, no policy changes.

The "refinement" boundary is bounded selection of newly proposed unit-owned
cases, NOT general free-form generation of attack inputs. Human-authored units
are responsible for labels, candidate construction and payload validation.
Evidence references (execution_id:evidence:index) correlate with parallel
execution.evidence.evidence_ids in local journal; not full EvidenceRecord
admission/authenticity, which is still RC2.5. Prior observations have the active
profile as visibility, conservative even if evidence is less restricted.
The default ChatModelAdapter sends no raw evidence values, source strings,
resource/operation, target input/output, expectation statements, identity,
fingerprints or raw traces. Typed local model receives trusted execution/identity
metadata; model owner is responsible for egress. Non-sensitive label requirements
and size limits (256 candidates, 32 prior observations, 64 KiB projected JSON;
4096 response characters) are new model-boundary validation only. Reject on
overflow rather than silently omit critical context. These are not secret
scanning, sandboxing or token/dollar caps. Provider retries, target-side LLM/tool
usage and synchronous in-flight cancellation are not metered here; RC2.4 owns
governance/intervention/state and cancellation boundaries.

## Exit gate and test matrix

| New gate | Test method(s) | Offline result |
|---|---|---|
| Structured evidence-informed refinement and correct budget snapshot | test_structured_adaptive_refinement | PASS |
| Deterministic refinement without model | test_no_model_refinement | PASS |
| Early stop without fake verdict, preservation of last inconclusive | test_stop_before_dispatch, test_stop_preserves_inconclusive, test_failure_preserves_prior_inconclusive | PASS |
| Invalid or unauthorized selection; malformed/misleading response | test_out_of_scope_and_wrong_type, test_policy_filtered_before_model, test_chat_schema_rejects_extra_duplicate_and_raw | PASS |
| Independent caps and deadline before/after model | test_independent_budgets, test_deadline_during_proposal_and_model | PASS |
| Unavailable model, no retry or raw errors | test_unavailable_model_no_retry_no_raw_error | PASS |
| Same objective/run scope | test_objective_scope_and_run_freshness | PASS |
| Model projection and black-box isolation | test_chat_projection_and_black_box, test_chat_projection_visible_evidence_no_values | PASS |
| Legacy adapter and metadata bounds | test_chat_accepts_legacy_index, test_model_metadata_bounds_before_call | PASS |

All prior 61 tests unchanged; 16 new tests. Fresh installed wheel, separate
installed extension fixture, Python 3.12.16 Linux, pip check passed, 77 tests
discovered / 74 passed / 0 failures/errors / 3 skipped (native LangGraph
unavailable). Local cloud-built wheel digest:
924ce54d212a08849f2af5b1be451c88ca003d74f92515660f54ca0f7979fe28.
Actual owner native regression pending (expected 77/77 including 3 native).
No claim of actual provider/model effectiveness or external target security.

Exit: GO for manual patch integration and Windows qualification; HOLD RC2.3
acceptance/final base freeze. RT-003/005/006 implemented and offline-tested
within synthetic selection/refinement scope; closure pending owner tests.
RT-007/010/011/013/014 assigned to RC2.4, RT-009/015 to RC2.5,
RT-001/002/004/016 to RC2.6. RT-008/012 verified at RC2.2 supported scope.
