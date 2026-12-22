# P05B.1 HF01 corrective source exit audit
14 December 2026 | atlas-engine-admission 0.1.1 | Master Plan Revision 2.4

Disposition: **GO to owner Windows requalification only.** P05B1-DEF-001 correction verified locally; formal defect closure, owner acceptance, checkpoint and master plan update remain pending. P05B.2 development/entry and actual-target execution HOLD; production HOLD.

## Scope and root cause
Original source audit is included as ORIGINAL_SOURCE_EXIT_AUDIT.md. Original development audit is retained as REDTEAM_AUDIT_0.1.0.md. Original owner reported 315/315 tests and verified 11/11 logs. That evidence is not superseded retroactively. HF01 owner verifier pins the original archive, wheel, 18 extracted artifact members and all eleven exact log fingerprints, before/after/final. Windows files are not available in development; actual prior evidence verification is required on owner host.

P05B1-DEF-001: final post-persistence approval/authority checks omitted original plan age, and sampled time separately for each interval. Controlled source exit probe showed original plan age 901 seconds at return with positive synthetic eligibility. No native execution or permissions were granted.

## Corrective source review

- admission.py: check_plan_age factors existing inclusive age check (0 through 900 seconds); initial validate still calls it.
- check_final_validity checks plan age plus execution approval, authority, and planning approval at one captured UTC instant. admit calls it only after exclusive ledger persistence. No second replay check of the consumed ID.
- No plan timestamp rewriting, no tolerance enlargement, no retry or deletion of consumed records. Failure after creation preserves historical evidence and burns request. Old output schema and four false authorization/support/qualification flags unchanged. No execution API added.
- Source diff restricted to temporal guard/helper and version metadata; 39 previous tests untouched, five new tests appended.

## Differential evidence
| New regression | Original 0.1.0 | Corrected 0.1.1 |
|---|---|---|
| Plan expires during record write (899 -> 901 seconds) | FAIL: no refusal | PASS: PLAN_STALE_OR_FUTURE |
| Original plan exactly 900 seconds at final check | FAIL: 3 time reads | PASS: accepted at inclusive boundary; no authority |
| Clock regresses making original plan future | FAIL: no refusal | PASS: PLAN_STALE_OR_FUTURE |
| Execution approval expires during record write | PASS: refusal | PASS: refusal |
| All final validity checks share one time observation | ERROR: later read incorrectly changes outcome | PASS |
Every corrected test verifies stored digest, false authority flags, native_calls=0, no verdict, replay refused at original valid instant. Tests use actual P05A child and actual file creation; only parent clock controlled. Native links remain subject to RT-P02-001.

## Regression and integrity
| Suite | Linux passed | Windows required |
|---|---:|---:|
| Admission | 44/44 | 44/44 |
| P05A | 34/34 | 34/34 |
| P04 | 31/31 | 31/31 |
| SKE | 56/56 | 56/56 |
| Base | 147/155, 8 skipped | 155/155 |
| Total | 312/320, 8 skipped, 0 failures/errors | 320/320; zero skips |
Exact five installed package wheel/metadata/origin/provenance checks PASS; original 0.1.0 also separately verified unchanged. Local Windows qualification not claimed. Pinned LangGraph unavailable locally; no substitute versions installed. No frozen source, prior checkpoint or owner environment modification.

## Retained obligations
RT-P05-001: B1 corrected locally, owner confirmation required; live dispatch revalidation pending.
RT-P05-002–003: B2 accepted component bridge and native lifecycle pending.
RT-P05-004: B1 semantic continuity exercised; runtime/evaluation continuity pending.
RT-P05-005: B3 independent evidence/persistence pending.
RT-P05-006: local eligibility/ledger only; runtime pins, lease, containment, egress, budgets and recovery pending.
RT-P05-007: independent reference-app qualification pending; actual target refused.
RT-P05-008 / RT-P02-001: native filesystem qualification not established; RT-P02-001 deferred mandatory production gate, not waived.
B1-RT-01–05 remain applicable as in original audit: trusted local host/pin custody, no continuous revocation, intact local ledger only, no atomic immutable runtime snapshot, trusted interpreter/startup, owner-native regression requirement. Final time validation is not a substitute for fresh admitted facts/bindings, resource identity or runtime authorization.

## Next
Owner runs HF01 qualifier, verifies all eleven new log fingerprints, and returns evidence. Reconfirm corrected source exit, explicitly accept version 0.1.1 under eligibility-only boundaries, close defect, then authorize B1 checkpoint and master plan revision. Subsequent B2 entry audit does not authorize actual-target execution. No official support or L4/L5 maturity claim.
