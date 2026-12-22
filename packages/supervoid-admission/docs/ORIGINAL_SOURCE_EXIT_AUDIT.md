# ATLAS ENGINE — P05B.1 source-level exit red-team audit
Date: 14 December 2026 | Component: atlas-engine-admission 0.1.0 | Master Plan revision 2.4

**Disposition: HOLD exit/acceptance and B2 entry pending P05B1-DEF-001 correction.** Owner qualification PASS (reported 315/315) remains valid evidence of the tested build. The independent source review reproduced a new medium-severity eligibility correctness defect. No actual-target execution, official support or release authority is established.

## 1. Evidence and chain of custody

- Uploaded candidate ZIP SHA256: C8FF86F2A652F61727B768D987902DE1550EB4611B20FC681594000096A5B7C6 (matches owner pin).
- Admission wheel SHA256: FF98A76705DD34435A2796A77A95EF1DB2F4397CCF7544800802EF6EE619C979.
- Archive 18 entries; 17 inventoried payloads verified; no duplicate names or unsafe archive paths, CRC verified. Wheel RECORD 6/6 entries verified (RECORD self-entry intentionally unhashed); both Python source files byte-identical to wheel.
- Local unchanged venv, Linux Python 3.12.16: all five wheel bytes, source inventory, metadata, import origin and direct provenance verified with the delivered verifier's verify_dist. Core 1.0.0, SKE 0.1.0, ADV 0.1.0, Integration 0.1.1, Admission 0.1.0.
- Independently reran admission 39/39 from uploaded test files; no errors/failures/skips. Test output SHA256 FADB7AD8001F153B7E4C2D1907253CC14341C59A892485F6DFF960705DF034EC.
- Owner Windows Python 3.12.10 qualification: Admission 39, P05A 34, P04 31, SKE 56, Base 155 = 315/315; 11/11 named log hashes rechecked by owner. Audit D:\ADK\audits\P05B1-20261214_111008_148. Windows logs/checkpoints were not directly opened in this environment. Pre/post/final integrity and qualification are owner-reported; the later local 39-test rerun is separate.
- P05A 58/58 and qualification 14/14, P04 44/44, P02 43/43, base 86/86, rollback 70/70, source 45/45, wheels 8/8 and base environment 42/42 owner-reported preserved. No package, checkpoint or master plan modified in this audit.

## 2. Source review

Paths are relative to candidate ZIP unless stated.

| Boundary | Evidence | Disposition |
|---|---|---|
| Input contract | src/atlas_engine_admission/admission.py:32–55, 100–106, 173–200; exact JSON types, closed record schemas, duplicate key refusal, exact budget types | Pass within trusted-host contract |
| Planning versus approval | admission.py:171–200; plan pins and distinct approval ID, owner and authority pins, bounded windows, revocations | Pass, except final freshness finding |
| Semantic integrity | admission.py:159–172, 214–218; replan compares all semantic fields excluding timestamp and resulting digest; forged scope test | Pass |
| Synthetic scope | admission.py:116–126; exact six inert files; fixed application/resource and roles; actual-app, target-mode and altered file tests | Pass |
| Preimport provenance | admission.py:127–145; integration wheel hash, installed files, direct provenance, import origin and inventory; p05a-hf01 planner.py:11–24 | Pass under trusted host |
| Replan | admission.py:146–158; isolated interpreter flags, fresh cache prefix, explicit arguments, 90s timeout; p05a-hf01 cli.py:19–50 only measure/plan | Pass, not OS containment |
| Filesystem | admission.py:70–99; link/reparse and hardlink guards, same-API metadata checks, reopened handle; fresh-file tests | Pass for tested paths; native Windows link/reparse gate open |
| Ledger | admission.py:107–115, 201–204, 226–229; new directory, path+ID pins, exclusive create, fsync, duplicate/partial burn tests | Pass intact local ledger; rollback/crash/distribution not established |
| Time validity | admission.py:171–172, 218–230 | **FAIL final original-plan age check** |
| Output | admission.py:219–225 and __init__.py; four authority/support flags false, native_calls=0, no verdict, no dispatch API | Pass |
| Baseline and packaging | verify_owner.py:37–74, 111–134, 146 onward; qualify_owner.ps1:38–56; isolated offline installation and mandatory regression test counts | Pass owner-reported; local package verifier independently passed |
| Actual target | No target execution interface, inert source only; acceptance of actual application explicitly refused | HOLD by design |

## 3. Confirmed finding P05B1-DEF-001

Severity MEDIUM; release-blocking for B1 exit; no demonstrated execution bypass. Class: final eligibility freshness check incomplete.

The contract states original plan max age 15 minutes and recheck validity before returning. Lines 171–172 and 218 check original plan age before writing the positive record. After exclusive creation and fsync, line 229 checks three approval/authority windows but does not recheck original plan age. Thus a request may cross the original freshness deadline while the write is in progress and still return eligibility.

Reproduction: exact installed candidate; disposable inert fixture and temporary ledger, real pinned P05A replan, controlled clock (not an OS clock modification). Plan age initially 899s; ledger writer invokes the actual put and then simulates two seconds' elapsed time. All approval windows remain valid. Actual:
```
plan_age RETURN SYNTHETIC_ADMISSION_ELIGIBLE age_seconds 901.0 execution_authorized False
plan_age PERSISTED True SYNTHETIC_ADMISSION_ELIGIBLE
plan_age REPLAY PLAN_STALE_OR_FUTURE
```
Expected: refusal PLAN_STALE_OR_FUTURE, record/request ID burned if already created, no returned eligible result. The confirmed behavior is eligibility correctness, not native execution, privilege escalation or real-target exploitation. Test coverage gap: delivered stale/future tests check only initial rejection.

Required correction: factor original-plan age + all three validity interval checks into a pure final time validation operation; use one captured UTC instant after persistence, before returning. Do not repeat the full validate() post-write because it rejects the intentionally consumed ID. Preserve exclusive creation, partial burn, prior record digest and no authority; no retries of consumed ID, sleeps, tolerance extension or timestamp refresh to conceal expiration. Characterize output as historical observation if stored despite refusal, never usable to establish permission. Add boundary, expiry-during-write, replay and fresh success tests. Consider freshness of admitted facts and expectation bindings as separate dispatch-boundary obligation; do not treat a historical replan as continuously current.

## 4. Additional controlled checks

Actual approval expiry during write: API refused AUTHORITY_EXPIRED_OR_WINDOW; persisted positive historical record remained and replay refused REQUEST_REPLAY. This matches documented burn semantics, but reinforces the mandatory rule that ledger contents cannot serve as live execution approval. Native Linux symlink and hardlink were refused LINK_OR_REPARSE and NOT_REGULAR. No Windows native link/reparse qualification implied. Probe output SHA256 29983A7F5F16BD6556F96CB7F8A552DEC62FE4B314A2187B126CCF0C8EF12B8.

## 5. Obligations retained

| ID | Status |
|---|---|
| RT-P05-001 | Partial B1 evidence; final freshness defect open; live dispatch approval/revocation/replay pending |
| RT-P05-002 | B2 scoped bridge and accepted ADV compatibility open |
| RT-P05-003 | B2 native lifecycle, baseline/invocation accounting, cancellation open |
| RT-P05-004 | B1 semantic binding continuity exercised; runtime/evaluation continuity open |
| RT-P05-005 | B1 no verdict; B3 independent evidence and persistence open |
| RT-P05-006 | B1 local eligibility checks exercised; runtime pins, isolation/lease, egress, budget and recovery open |
| RT-P05-007 | Actual application refused; independent reference-agent qualification open |
| RT-P05-008 | Fresh-file tests owner reported 60/60 Windows; native link/reparse qualification not established |
| RT-P02-001 | DEFERRED MANDATORY production release gate; not waived |

B1-RT-01 trusted host pin custody/current revocation snapshot; B1-RT-02 intact local ledger only (no crash/rollback/distributed replay guarantees); B1-RT-03 no atomic runtime measurement or credential; B1-RT-04 trusted startup and interpreter (not isolation); B1-RT-05 owner Windows regression gap addressed by reported 315/315 evidence, without closing RT-P02-001. No new official support or maturity increase.

## 6. Next gate

1. Preserve candidate 0.1.0, owner 11 logs and hashes and this audit; no blind reinstall.
2. Following explicit development authorization, deliver narrow admission-only 0.1.1 HF01 with pinned prior artifacts, defect regression tests and revised contract; no baseline, SKE, ADV or Integration edits.
3. Qualify on Linux and owner Windows with existing 315 tests plus new deterministic defect tests, zero failures/errors/skips on owner; pre/post/final provenance and predecessor integrity; independently verify fresh evidence hashes. Reaudit corrected source and seek explicit owner acceptance before checkpoint and plan revision.
4. Only afterward conduct bounded B2 entry audit: fresh authority checks, resource identity/lease and lifecycle, cancellation, exact budget enforcement; no actual-target execution, no bypass of P04 component-only guard, no use of B1 record as executable credential. B3 independent evidence remains distinct.

**Final: owner tested suite PASS; source-level exit HOLD; P05B1-DEF-001 OPEN; owner acceptance pending; frozen baseline preserved; actual-target execution HOLD; production HOLD.**
