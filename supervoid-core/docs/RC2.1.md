# RC2.1 — Framework-neutral contract completion

Date: 10 December 2026. Package 1.0.0rc2; API_VERSION=1; CONTRACT_REVISION=2.
Disposition: implementation and offline installed-wheel qualification complete;
Windows native regression and owner acceptance pending. No final base freeze.

## Entry audit and scope

Input: preserved ATLAS_ENGINE_Base_1.0.0rc1.zip (SHA-256
0dbb9bc0fac9dbf8fdff1211281674cf5876daa2c0da25db73ea58051a641cdc).
Owner's prior Windows qualification: Python 3.12.10, LangGraph 1.3.0, 35/35
tests passed with separate installed fixture. Recovered exact archive and inspected
contracts.py, runner.py, knowledge.py, governance.py, model.py, state.py,
evaluation.py, integrations/langgraph.py, tests, README and contract docs.

| Finding | RC1 evidence | RC2.1 result | Runtime closure |
|---|---|---|---|
| RT-005 | AssessmentModel.choose returns index only | Typed ModelRequest/ModelDecision and StructuredAssessmentModel; explicit candidate/stop, metadata only | RC2.3 |
| RT-006 | AssessmentContext prior verdicts/evidence kinds only | ObservationSummary with evidence references, full scope and visibility checks; Runner sets identity/run context | RC2.3 |
| RT-007 | Scenario contains labels + opaque input; no decision request contract | InterventionRequest binds correlated execution, technique/resource/operation and digest; AuthorizationDecision structural comparison, adapter protocol | RC2.4 |
| RT-008 | NativeExecution.events are strings | ExecutionRef, RuntimeEvent, StructuredExecution validate event correlation, uniqueness/order; legacy native API retained | RC2.2 |
| RT-009 | Evidence carries execution ID only | EvidenceRecord with full execution identity/origin, sequence, event/resource reference; explicit visibility/matching checks | RC2.5 |
| RT-010 | StateAdapter has one resource and boolean lifecycle | StateSession/StateReceipt and SessionStateAdapter support scoped resource sets and evidence-linked operation receipts | RC2.4 |
| RT-011 | Budget.technique_limits and Objective.evidence_string_values caller-owned mutable | Defensive immutable snapshots, nested values frozen, budget log serialization preserved; policy allowlist normalization and validation | RC2.4 request admission enforcement |

The master plan assigns runtime enforcement to later phases. None of these
RT findings is marked fully closed merely because a record exists.

## Implementation delta

- contracts.py: additive typed records/protocols and structural validators; new
  contract revision constant; stricter validation and immutable metadata for
  existing records. Legacy positional signatures remain available.
- __init__.py: export new public contracts; version 1.0.0rc2.
- runner.py: context identity/run ID; explicit serialization of the read-only
  budget mapping. No new dispatch path, model path, or authorization bypass.
- knowledge.py: unknown/inferred facts excluded from established capabilities.
- pyproject.toml: package version update, unchanged dependencies and extension
  ABI. Source tree and original 35 tests preserved.
- tests/test_contract_revision.py: 14 contract tests.
- README.md, docs/CONTRACTS.md, docs/ACCEPTANCE.md: scope, compatibility and gates.

Compatibility: valid existing v1 extension continues to work. Invalid record
shapes fail earlier. Budget and objective maps are read-only mappings; consumers
serializing a budget via asdict must convert technique_limits to dict. Scenario
payload stays opaque; no immutable-input or digest enforcement is claimed.

## Test matrix / results

| Gate | Tests | Result |
|---|---|---|
| Immutable budget/policy/objective snapshots | test_budget_snapshot_and_copy, test_budget_invalid_keys_and_types, test_policy_snapshot, test_objective_nested_snapshot | PASS |
| Valid inputs and provenance | test_invalid_legacy_contracts, test_unknown_fact_does_not_establish_capability | PASS |
| Execution/event ordering and scope | test_execution_phase_and_correlation, test_structured_events_are_ordered_and_scoped | PASS |
| Evidence correlation/visibility | test_evidence_provenance_and_full_correlation | PASS |
| Context and bounded candidate decisions | test_context_snapshot_and_scope, test_model_request_bounds | PASS |
| Request and state receipt semantics | test_intervention_exact_structural_match, test_state_session_and_receipt_scope | PASS |
| Fixture interfaces | test_stub_protocol_conformance | PASS |
| Original regression suite | 35 unchanged test cases | 34 passed; 1 native dependency skip |
| New tests | 14 tests | 14 passed |
| Installed wheel and independently installed v1 fixture extension | Fresh venv, pip check, correct site-packages import, CLI help | PASS |

Executed Python 3.12.16 in cloud development environment; 49 discovered,
48 passed, 0 failures/errors, 1 skipped (LangGraph unavailable). This is not
the owner's Windows test result. See verification/installed-tests.txt,
environment.txt and SHA256SUMS. No real technique modules, external workflow,
network model, live service, or actual adversarial target was exercised.

## Phase-exit decision

GO for owner Windows qualification; HOLD acceptance and next phase until
native test and complete regression pass and owner accepts. Structured contracts
are not yet used by the legacy native adapter, model, evaluation, or state
runtime. Structural match is not an authenticated decision, single-use token,
verified real-world effect, or a sandbox. Metadata sanitization remains a trusted
producer obligation. No live model changed; input digest and correlated event
systems not enforced at runtime. Later phases have scoped adoption duties.

Next: install RC2.1 wheel into a fresh or existing test venv with LangGraph
1.3.0 and existing separate fixture package; run pip check and all 49 tests.
After owner acceptance, start RC2.2 phase-entry red-team review of structured
runtime observer and PWR as in the master plan.
