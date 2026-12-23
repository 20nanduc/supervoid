# ATLAS ENGINE P05B.1 — Governed Admission 0.1.1 HF01

> **Historical qualification record:** The owner-specific patch and
> checkpoint procedures below describe earlier development qualification.
> They are retained for provenance, not as current installation instructions.
> For the consolidated local developer workflow, see
> [Local CLI guide](../../docs/LOCAL_CLI_CANDIDATE.md) and
> [Developer guide](../../docs/DEVELOPER_GUIDE.md).
> Historical acceptance does not authorize native assessment or publication.


Corrective qualification candidate, 14 December 2026. P05B1-DEF-001 corrected in source and verified locally; owner Windows requalification and acceptance pending.

## Scope

Independent admission-only update. The original 0.1.0 owner qualification (315/315, 11/11 audit logs) was followed by a source-level exit audit identifying incomplete final plan age validation. HF01 preserves plan age and all approval validity boundaries using one captured UTC instant after the exclusive ledger write. No change to contract schema, resource scope, ceilings, ledger burn semantics or native execution restrictions.

No target import, target execution, native bridge, provider calls, adversary dispatch, actual-target qualification, verdict, or official support. A positive result is synthetic admission eligibility only. A persisted record is historical evidence, not a live approval or a proof that the final validity guard returned successfully. Component maturity remains L3. The independent reference application is out of scope.

## Owner qualification

Use the approved Windows Python 3.12.10 ATLAS ENGINE venv containing admission 0.1.0. Preserve D:\ADK\patches\P05B1-ADMISSION-0.1.0 and the original candidate ZIP and original audit directory D:\ADK\audits\P05B1-20261214_111008_148. Verify the newly communicated HF01 archive SHA256 externally and extract into a new directory. Run qualify_owner.ps1 from the active approved venv.

The verifier checks the original 0.1.0 archive and 18 extracted members, original wheel, 11/11 owner logs (known fingerprints), frozen predecessor checkpoints, source, distribution wheels and environment. Before install it verifies the exact installed 0.1.0; installation upgrades ONLY the admission distribution to 0.1.1, offline --no-index --no-deps. After and final verification repeat prior evidence checks and verify exact 0.1.1 installed provenance and bytes. If any gate fails, preserve logs, stop, do not reinstall blindly. No administrator elevation or security policy modification.

Owner test gate: 44 admission (39 original + 5 HF01), 34 P05A, 31 P04, 56 SKE, 155 base = 320/320 with zero failures, errors or skips and successful pre/post/final verification. Return the complete disposition and named log SHA256 fingerprints. The qualifier DOES NOT create a checkpoint, accept the component, authorize B2 or update Master Plan Revision 2.4. These require separate owner acceptance of the corrected build and evidence verification. Fresh plans must be measured and approved after installation because environment digest changes.

## Local qualification evidence

Linux Python 3.12.16 in a separate copy of the existing development environment. Five new deterministic tests exercise real P05A replan and original exclusive persistence while controlling only the parent clock after the write. Original build: 1/5 passed, 3 failures, 1 error (expected differential evidence); fixed build: 5/5 passed within 44/44 admission. Total local regression 312 passed / 320 discovered, 8 frozen-base tests skipped (pinned LangGraph dependency unavailable), 0 failures/errors. No Windows pass claimed. Evidence and source audit in the bundle.

RT-P05-001–008 remain tracked; RT-P02-001 remains a deferred mandatory production gate; no actual-target execution authorized.
