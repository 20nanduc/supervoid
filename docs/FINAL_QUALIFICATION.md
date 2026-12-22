# Fix 08 — qualification and owner handoff

The cumulative 0.1.9 candidate is on HOLD. The product version is unchanged because no runtime-package API or behavioral change is made by this final qualification pass.

## Approved artifacts

Five historical packages have immutable SHA-256 pins used by the integration and admission contracts. Rebuilding them from equivalent source produces a different artifact identity. Use the original approved bytes, not freshly generated hashes. This delivery restores all five original artifacts after checking the existing pins and every packaged runtime member against the parent wheels. The offline SDK and developer CLI wheels are unchanged from Fix 07. The build tool accepts the verified delivery wheelhouse through an explicit required --frozen-wheelhouse argument and refuses source drift or a wrong artifact digest.

## Owner acceptance order

1. Verify the archive and qualification evidence. Follow [integrated owner acceptance](INTEGRATED_ACCEPTANCE.md) using fresh paths and isolated project state. The previously installed R5 is not the same candidate. Do not promote or overwrite it.
2. Confirm the production frontend build, PostgreSQL migrations and least-privilege roles, actual browser login/refresh/logout and separate project identity. Transfer and verify only a synthetic fixture. Compare exact report and explanation before and after restart. Retain volume, build receipt and non-secret evidence.
3. Provide the separately developed agent repository, declared security expectation, independently approved resource/policy scope, exact environment and provider approval. Run ordinary native baseline separately; do not introduce a new adversary or assess a production agent.
4. Qualify actual LangGraph adapter, worker containment and independent authenticated examiner with adversarial refusal and recovery checks before any actual assessment is permitted. Existing fixture pins, test witnesses and reference lab are not sufficient authority. Keep token and provider credentials out of evidence and terminal output.
5. Only when the required engineering and authorization gates close, qualify actual native assessment, authentically derived receipts and authenticated actual-report ingestion. Never submit actual evidence through the synthetic fixture endpoint. Distinguish the original baseline, authorized editor control, reporter objective, observed state, coverage and recovery.
6. Complete the full target-platform regression and security/rights/license review. Record owner approval independently before any release. A passing fixture, a successful build or this audit alone is not release approval.

If a gate fails, preserve the state and evidence; do not bypass refusal, change pins, delete volumes or force a verdict. See [native integration](NATIVE_INTEGRATION.md) and [release readiness](RELEASE_READINESS.md).
