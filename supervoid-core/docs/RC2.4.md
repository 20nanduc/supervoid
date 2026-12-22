# RC2.4 — Controlled execution, governance and assessment state

10 December 2026. Base RC2.3 (1.0.0rc4), target 1.0.0rc5.
API_VERSION=1, additive CONTRACT_REVISION=4. Patch only.
Owner Windows RC2.3: Python 3.12.10, LangGraph 1.3.0, fixture extension 0.0.1,
pip check clean, targeted 16/16 (8.036s), full 77/77 (15.251s), no skips.
Checkpoint D:\ADK\checkpoints\ATLAS_ENGINE_RC2.3, wheel SHA-256:
92061ea8288bc655f196fd22e2bc96510a1d0c4029c248ad644ed752f35d4f94.
User directed phase entry after checkpoint; acceptance for progression only.

## Entry audit and architecture alignment

| Finding | Actual RC2.3 gap | RC2.4 delta |
|---|---|---|
| RT-007 / D04/D12 | InterventionRequest and matching contracts unused | ControlledIntervention delegates only authorized workflow input to native adapter; baseline separately bound |
| RT-010 / D10 | Boolean legacy state, no typed receipts or sessions | Scoped single-use preparation, verified prepare/verify/observe/cleanup, opt-in multi-resource preservation |
| RT-011 / D07/D14 | Frozen metadata but mutable scenario input and mutable runner attributes | Run-local snapshots and detached type-preserving input digest; reject unsupported data |
| RT-013 / D14 | Policy labels, no issued request consumption | Exact run, selected objective, technique/resource/operation, policy version, issued decision and state checks; single-use admission |
| RT-014 / D07 | Cooperative deadline, no cancellation | CancellationToken, optional cooperative adapter control, incomplete outcome and cleanup after return |

GO within D04/D07/D10/D12/D14, G05–07, M06–09. No architecture redesign,
external workflow, actual technique modules, live provider, UI, arbitrary
internal intervention, replay (RC2.5), hard timeout or sandbox.

## Execution and trust boundary

Explicit selectors and budget/identity/policy are captured at run start.
The existing registered unit proposes typed Scenarios; the client model may
select only a permitted candidate. Snapshot candidate payload before model
selection; baseline input and ordinary config copied at run start. Input
snapshot supports exact plain scalars, finite floats, dict with string keys,
list and tuple; preserve type and dictionary order. Bound tree depth, node
count and encoded length (64/100000/8 MiB); reject opaque, aliased or cyclic
containers. No serializer for framework-specific objects currently. This is a
deliberate compatibility restriction of supported assessment input, not a change
to ordinary graph.invoke. No digest/raw input in journal. Config is separately
copied; callback handles and actual adapter/target effects are trusted, not
included in digest. No claim of isolation from malicious Python.

Run-local issuer checks selected objective-to-technique mapping, application
identity/run, phase and exact policy allowlists. The issued decision cannot
be forged by constructing an equivalent public dataclass. State preparation
requires the issued request/decision; one-use verified state admission is
consumed at actual dispatch. Compare exact detached input digest and the same
issued decision, then reserve one invocation under a lock and delegate.
Replay, altered fields or invalid payload, missing preparation and out-of-
budget attempts are denied. Baseline distinct request consumes one invocation
but no iteration. "execution.ready" is persisted before final reservation;
"execution.admitted" is retrospective after adapter attempt. No invocation
is counted merely for state preparation or policy rejection. Adapter failure
counts as an attempt; no implicit retries. Directly calling a trusted adapter
outside Runner, arbitrary Python, external mutations, provider retries, hidden
target tool/LLM use and separate journals are outside these guarantees.

## Assessment state

Policy.state_operations must allow prepare/verify/observe/cleanup (defaults
preserve legacy adapter API). Policy.allow_state_preservation defaults False.
Scenario.state_resources adds explicitly permitted resources to primary
resource; Scenario.session_key opts into a session under current objective.
Owner selects state_adapter_mode="session" to enable typed SessionStateAdapter.
Legacy state_adapter uses verified Boolean prepare/cleanup and single-resource
independent runs; additional resources or preserved sessions are refused.
Baseline uses a fresh single-resource session. Every ordinary scenario has a
different session; explicit preserved scenarios share session only within
same run/objective/key and exact resource set. Active overlap is denied.
Acquire leases in canonical order. Fresh resources prepare then verify; retained
state verifies every time without re-prepare. Observe per resource only after
successful native completion, accept matching execution/resource and unique
independent-readback records. Receipt metadata is trusted producer reference,
not proof of authenticity or actual resource effects. Full evidence retention,
evaluation and replay remain RC2.5; legacy evidence path remains compatible.
Cleanup started resources even on failed setup, cancellation or error; preserved
sessions clean at termination; uncertainty quarantines all session resources
(including failed preparation/readback even if cleanup reports true). Leases
are persisted in local SQLite journal; quarantine not auto-cleared. A refused
lease may mean another run holds it; cleanup reflects this run's state only.
Owner must ensure all runs use the same canonical resource names and journal;
no distributed lock, native checkpoint deletion or external rollback claim.

## Cancellation

runner.invoke(input_data, config=config, cancellation=CancellationToken()).
Caller may call token.cancel() from another thread. ExecutionControl supports
check()/is_cancelled(); optional execute_cancellable method receives the control
and must return/raise cooperatively. Standard LangGraph invoke remains synchronous;
no killing a thread, no false claim of hard timeout, no release while native
call is still running. Deadline/cancellation checked before proposal/dispatch,
model return, native return/readback and evaluation; after cleanup mark run
INCOMPLETE if expired/cancelled. Native returned events may truthfully show
completion while the assessment is incomplete. A prior valid verdict is not
rewritten as proof of later unexecuted steps. Cleanup runs despite stop signals.
No general live-provider or external cancellation guarantee.

## Verification and exit

25 new synthetic tests in tests/test_governance_runtime.py:
- exact admission/single use, forged/altered decision, scope, missing state,
  budget admission, payload mutation, shape/ordering, snapshot before model;
- state permission, extra resource and preservation refusal, legacy refusal,
  multi-resource session, actual stateful fixture continuity and baseline reset,
  overlapping sessions, scope changes, mismatched receipts, preparation,
  readback, wrong origin and cleanup failures, persisted quarantine;
- cancellation before/during preparation/model/native, cooperative adapter
  control, deadline at dispatch boundary and atomic budget reservation.

All 77 previous tests unchanged. Installed wheel and independent fixture
extension in Python 3.12.16 Linux; pip check clean, 102 tests discovered,
99 passed, zero failures/errors, three native skips (LangGraph unavailable).
Cloud wheel SHA-256:
162f63b663e8652da0e07402ac84e5a0318ea272d6e3ff95c331faa2a451e507.
The expected owner Windows result is 102/102 with zero skips.
No real workflow/technique/provider exercised.

Exit: GO for manual patch integration; HOLD phase acceptance/final freeze.
RT-007/010/011/013/014 are implemented and tested within defined supported
boundaries; actual native regression and owner acceptance pending. RT-009/015
remain RC2.5; RT-001/002/004/016 remain RC2.6. Full input-object compatibility,
authenticity of evidence, native checkpoint cleanup and live LLM testing remain
unqualified. No claim of production security.
