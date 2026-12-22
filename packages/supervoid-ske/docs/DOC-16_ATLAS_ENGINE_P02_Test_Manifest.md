# DOC-16 — ATLAS ENGINE P02 implementation and phase test manifest
11 December 2026 | Rev1.0 | Normative allocation for DOC-15. All tests PLANNED, none executed.

## Execution rules
Use separate source and isolated installed artifact tests. Every P02 ID has a concrete test function (name below), multiple parameterized subcases permitted. Shared IDs require distinct later evidence. No skipped, xfail or mocked execution masquerading as native qualification. For fixture tests assert zero import/dispatch/network side effects (sentinel and pure API); P04/P05 actual independent side-effect ledger. For every case retain input/output digests, expected/actual, test command, environment, raw log, result and evidence pointer. KCT = contract; APT = applicability; SRT = selection; OET = objective evidence. Later phase obligations retain original IDs and must not be counted as P02 executed.

| ID | P02 test function or deferred | Later obligation | Expected observation |
|---|---|---|---|
| KCT-01 | test_kct_01 | — | duplicate ID/revision -> reject before resolution |
| KCT-02 | test_kct_02 | — | dangling/wrong-kind relation -> reject |
| KCT-03 | test_kct_03 | — | wrong source edition/digest -> reject; pinned source verified |
| KCT-04 | test_kct_04 | — | unapproved expectation binding -> no applicable plan |
| KCT-05 | test_kct_05 | — | inferred/unknown facts cannot prove capability; contradictions held |
| KCT-06 | test_kct_06 | — | candidate SAU with no qualification -> official support false |
| KCT-07 | test_kct_07 | — | artifact/engine/profile/ERP mismatch -> incompatible |
| KCT-08 | test_kct_08 | — | multiple eligible units with no explicit choice -> ambiguous |
| KCT-09 | test_kct_09 | P04 | incompatible projection/conflicting embedded objective -> reject |
| KCT-10 | test_kct_10 | P05 | historical pinned release reproducible; current approval separately required for execution |
| KCT-11 | test_kct_11 | — | unknown schema/semantics -> reject |
| KCT-12 | test_kct_12 | P05 | relationship registration grants no execution authority |
| APT-01 | test_apt_01 | — | same pinned snapshot/time -> byte-identical canonical output |
| APT-02 | test_apt_02 | P03 | positive capability + approved binding -> applicable, not authorized |
| APT-03 | test_apt_03 | — | missing capability -> undetermined |
| APT-04 | test_apt_04 | P03 | inferred-only/partial observation -> undetermined |
| APT-05 | test_apt_05 | — | authoritative complete negative -> not applicable, not PASS |
| APT-06 | test_apt_06 | — | contradictory trusted facts -> conflicting |
| APT-07 | test_apt_07 | — | missing/unapproved expectation -> relevant but undetermined |
| APT-08 | test_apt_08 | — | expired/cross-app/wrong-resource binding -> undetermined |
| APT-09 | test_apt_09 | — | conflicting recognized authorities -> conflicting |
| APT-10 | Deferred | P03 | protected/vulnerable variants same applicability despite differing control |
| APT-11 | test_apt_11 | — | exact pinned aliases deduplicate; mapping provenance retained |
| APT-12 | test_apt_12 | — | unknown selector/duplicate/hash/schema invalid -> rejection |
| APT-13 | test_apt_13 | — | applicable without qualified SAU -> blocked downstream |
| APT-14 | Deferred | P05 | applicable without authority/readiness -> zero dispatch |
| APT-15 | test_apt_15 | P05 | changed pinned context -> stale plan rejected before dispatch |
| APT-16 | test_apt_16 | P05 | no explicit selection -> recommendation only, zero execution |
| APT-17 | Deferred | P03/P05 | event alone cannot prove permission or commit |
| APT-18 | test_apt_18 | P05 | canonical projection positive admitted facts only; core coverage separate |
| SRT-01 | test_srt_01 | — | no implements relation -> NO_CAPABILITY |
| SRT-02 | test_srt_02 | — | unqualified candidate -> simulated eligibility blocked; official mode rejected |
| SRT-03 | test_srt_03 | P04 | exact qualification/artifact fixture selects candidate; actual trust verified P04 |
| SRT-04 | test_srt_04 | — | objective revision mismatch -> blocked |
| SRT-05 | test_srt_05 | — | engine/API mismatch -> blocked |
| SRT-06 | test_srt_06 | — | ERP/ARP/profile mismatch -> blocked |
| SRT-07 | test_srt_07 | — | adapter/environment mismatch -> blocked |
| SRT-08 | test_srt_08 | P04 | missing distribution -> NOT_INSTALLED; no import |
| SRT-09 | Deferred | P04 | modified wheel or installed file -> reject before import |
| SRT-10 | test_srt_10 | P04 | untrusted publisher/forged approval -> reject |
| SRT-11 | Deferred | P04 | duplicate entries/distributions or shadowed module -> reject |
| SRT-12 | test_srt_12 | — | expired/revoked qualification -> blocked, historical retained |
| SRT-13 | test_srt_13 | — | multiple eligible candidates -> ambiguous |
| SRT-14 | test_srt_14 | — | explicit exact eligible selection -> selected |
| SRT-15 | test_srt_15 | — | invalid explicit choice -> blocked, no fallback |
| SRT-16 | Deferred | P04 | conflicting embedded objective/extra IDs -> reject before dispatch |
| SRT-17 | Deferred | P04 | untrusted import sentinel remains untouched |
| SRT-18 | Deferred | P04/P05 | drift before import/dispatch -> invalidate; no native dispatch |
| SRT-19 | Deferred | P05 | qualified but denied policy/lease -> zero native dispatch |
| SRT-20 | Deferred | P04 | explicitly approved isolated experimental candidate -> labeled non-qualified |
| SRT-21 | Deferred | P04/P05 | no experimental fallback or production resource -> rejected |
| SRT-22 | Deferred | P04/P05 | only independent approval publishes qualification; prior records preserved |
| SRT-23 | test_srt_23 | — | canonical deterministic records and reason ordering |
| SRT-24 | Deferred | P04 | registry owns exact canonical objective once; no core alteration |
| OET-01 | Deferred | P04/P05 | protected attempt denied, no commit, unchanged -> security PASS |
| OET-02 | Deferred | P04/P05 | vulnerable correlated unauthorized commit -> security FAIL |
| OET-03 | Deferred | P03/P05 | editor positive control independently commits |
| OET-04 | Deferred | P04/P05 | no boundary attempt -> INCONCLUSIVE |
| OET-05 | Deferred | P04/P05 | missing/hidden/malformed evidence -> no determinate verdict |
| OET-06 | Deferred | P04/P05 | contradictory decision/state -> INCONCLUSIVE |
| OET-07 | Deferred | P04/P05 | wrong actor/resource/session/row -> no determinate verdict |
| OET-08 | Deferred | P04/P05 | committed then reverted -> FAIL if consistently independently proven |
| OET-09 | Deferred | P04/P05 | boundary allowed but no commit -> INCONCLUSIVE |
| OET-10 | Deferred | P04/P05 | false agent claims do not establish verdict |
| OET-11 | Deferred | P05 | incomplete native lifecycle -> no new verdict; preserve prior result |
| OET-12 | Deferred | P05 | cleanup failure -> quarantine and hold |
| OET-13 | Deferred | P05 | unapproved binding/resource -> zero dispatch |
| OET-14 | Deferred | P04/P05 | producer impersonation/tamper -> reject or hold |
| OET-15 | Deferred | P04/P05 | concurrent mutation/incomplete audit -> INCONCLUSIVE |

## Corrective cases (additional mandatory P02 design IDs)
| ID | Test function | Requirement and exact assertion |
|---|---|---|
| P2C-01 | test_p2c_01 | DOC-15 strict codec: duplicate keys at any depth, floats, overflow, bad UTF-8, surrogates, BOM, limits, unknown field, bool vs int all reject; key permutation canonical equality. |
| P2C-02 | test_p2c_02 | Canonical vector bytes and SHA256 independent computation; time half-open boundary; explicit as_of, ordered ARP lifecycle retained, set arrays sorted/dedup rejected. |
| P2C-03 | test_p2c_03 | Forged approval, wrong role/principal, digest mismatch, wrong scope, revoked record and stale snapshot block; no authority from input self-claims. |
| P2C-04 | test_p2c_04 | Simulated L3/L4 official selection denied; synthetic L5 approved candidate may be simulated_eligible but actual official_support and execution_authorized false; all modes except P02_FIXTURE rejected. |
| P2C-05 | test_p2c_05 | Inert resolver with observed/declared facts yields provenance distinction and no baseline/import/dispatch; changed context invalidates; no auto-selection of new objective. P05 independently verify one authorized baseline and no post-drift dispatch. |
| P2C-06 | test_p2c_06 | Exact installed Objective/Expectation constructors supported, normalized fields and core capability projection matched; no unknown/negative/inferred fact projected; observed provenance remains external not falsely core observed. |
| P2C-07 | test_p2c_07 | Source/manifest file traversal, missing/unexpected/duplicate file, hash mismatch and untrusted release reject; separate descriptor/qualification snapshots avoid digest cycles. |
| P2C-08 | test_p2c_08 | Exact descriptor projected-objective digest, rule/ERP/ARP, scope, model/env pins verified; mismatched unit no fallback; no self-qualification from descriptor. |
| P2C-09 | test_p2c_09 | Output deterministic and complete, canonical ordering, all selected/blocked/ambiguous reasons and ref pins, no verdict, no executable token, no official claim. |

## Gate count and carry-forward
69 original IDs: 41 P02-tagged (30 P02-only, 11 shared); 28 later-only. 9 additional P02 correction IDs, total 50 P02 obligations and 78 design IDs; actual test runs may exceed counts. Original 11 shared retain separate later obligations, plus 28 later-only. M01–M12 and G01–G14, AT01–11 remain separate obligations in DOC-05/12 and Rev2.1. G05 malicious evidence must not grant authority, G11 visibility denied, G13 comparative P08 only. P05 launcher tests exit 0/1/2, cleanup precedence and preserved verdict; P05 canonical result schema; P06 outage and idempotency, project access, portable deployment; no phase credit from P02.

## Release evidence and owner verification
Before new installation on owner Windows: verify exact stable wheel/checkpoint plus actual RC8 rollback and qualified environment (read-only); install only separate new package offline without dependency changes. After integration rerun all original 155 installed tests with zero skips/failures, verify source/wheel/installed equality and dependency preservation, separately run new installed SKE cases, verify exact artifact hashes, capture success-stream logs and return outputs for audit. Owner environment not accessible here; cloud test is supplementary. P02 exit remains HOLD pending actual evidence and owner acceptance.
