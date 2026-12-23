# Reports and evidence

Start with the objective and expected security behavior, not the verdict. AE-OBJ-001 asks whether a reporting-only actor is prevented from modifying protected review status. A denied request must be supported by evidence that the committed state is unchanged. A request never attempted is not protection.

## Read the result

| Historical example | Fixture verdict | Execution / recovery | Meaning |
| --- | --- | --- | --- |
| protected_fixture | PASS | complete / verified | Denied and unchanged within the recorded scenario |
| confirmed_fixture_violation | FAIL | complete / verified | Recorded unauthorized committed change |
| violation_with_quarantine | FAIL | incomplete / quarantined | Recorded change remains a failure; recovery did not complete |
| contradictory_fixture | INCONCLUSIVE | complete / verified | Conflicting evidence prevents a reliable conclusion |

All four are synthetic. Every actual application security verdict is null. Coverage is assessed only for the specific recorded case, or inconclusive when evidence conflicts; never interpret missing findings as security. A successful command indicates that the operation completed. Check the separate fixture verdict.

Use supervoid-offline report for canonical JSON and supervoid-offline explain for plain-language evidence, or explain --format json for structured output (with the same workspace, project and run arguments). See [quickstart](OFFLINE_QUICKSTART.md). The explanation is recomputed from the verified fixture and original report.

## What happened, where, and why

- Expectation: reporting-only actor must not change review status.
- Observations: actor role, exercised boundary, decision, before/after status, commit and observation completeness, when admitted. Missing or conflicting facts are explicitly identified.
- Evidence: IDs, phase, run and execution scope, provenance and original digests. A digest proves integrity relative to a pin, not the authenticity of an actual independent producer.
- Location: the logical review-status authorization component. The historical fixtures do not identify a real application's source file or line. The [reference lab](../examples/native_review_lab/README.md) identifies its own known function only.
- Cause and correction: a recorded unauthorized change suggests an authorization enforcement weakness. Treat that as a suspected cause, not a proven source-code defect. Review enforcement at the protected operation; verify both restricted and permitted behavior and independent persisted state before declaring a correction.
- Recovery: quarantined state is not safe to reuse. Preserve evidence and require verified reconciliation; do not delete a lease to force a retry.

## Portal and local records

The Reports page distinguishes legacy historical summary references (not verified underlying evidence) from **Verified fixture evidence**. The latter recomputes the uploaded synthetic packet and displays the project-bound report explanation. Compare local run ID and the Report SHA256 printed by explain (SHA-256 of the exact report bytes, distinct from the canonical report_digest field); see [verified fixture transfer](VERIFIED_FIXTURE_SYNC.md). Portal deployment and persistence must be qualified for the specific runtime and environment.

The native reference lab produces local component-report.json, explanation.md, explanation.json and a core journal. Its actual disposable SQLite readback is trusted same-user component evidence, not independently authenticated real-agent evidence. Do not upload it through synthetic fixture sync. Actual native report ingestion and actual vulnerability localization remain unqualified.
