# Local Git end-to-end assessment plan

Status: plan and acceptance criteria. This document does not claim an installed end-to-end assessment exists.

## Goal and current boundary

Both Supervoid and the first target application can remain on the developer's laptop. A Git commit in the local Supervoid repository identifies the source used for the test; a GitHub push is not required. Git tracks and transports code. Python packaging installs importable code into an environment; a developer may install from a local Git commit, a clean local worktree, or verified locally built wheels. The existing first-target research script reads source from a checkout and is not the intended final installed product integration.

The selected first target is the viewer/admin person-record application. Its owner-declared expectation is viewer cannot write the protected record, with an admin positive control. This is distinct from the existing synthetic review-status objective AE-OBJ-001. An OWASP/MITRE ATLAS technique mapping requires an explicit reviewed rationale, not inference from a role label.

## 1. Reconcile both working copies without changing them

- Inspect Supervoid's current branch, HEAD, staged and unstaged changes, and untracked files. Compare the staged tree and commit with any relevant branch, but do not assume a prior test result means the current Windows checkout is unchanged. A public development branch may contain a previous reviewed snapshot and still differ from the developer's local work.
- Inspect whether the target is itself a Git repository and whether it has local changes; Git is optional for the target, but record a suitable application version or fingerprint. Do not initialize, commit, reset or upload the target automatically. Never add credentials, `.env`, existing databases or personal records to Git.
- Review the actual changes that will be included. If Git-based installation is selected, make a local checkpoint commit on an appropriate local branch only after the developer confirms the contents. Git installations from a ref read committed files: staged, unstaged and untracked changes are excluded. A non-Git editable installation can read working files, but must not be represented as a clean commit-reproducible run.

## 2. Make a reproducible local build and clean test environment

- Use a clean worktree or clone of the reviewed local Supervoid commit. Build/install the required components into a separate Python 3.12 test environment, preserving the agent's existing environment and checkout. Alternatively install the coherent locally built verified wheels. Do not assume a package at the repository root.
- Resolve the repository's interdependent distributions explicitly: the entry package depends on `supervoid-engine-dev`, which depends on other internal Supervoid distributions. A simple VCS install of the entry package alone may not resolve them. Build tools and external wheels must be available in a vetted offline wheelhouse for a fully offline run; otherwise document each network dependency. Do not silently download from public indexes or upgrade the target's existing environment.
- The archived target declares LangGraph 1.3.5 while the core optional extra declares 1.3.0. Those exact requirements cannot both be satisfied when both are requested. Test and document a compatible dependency matrix before changing the constraint. A version allowed by a research probe is not compatibility evidence.
- Verify installation, `pip check`, package metadata, import locations and installed commit or wheel digests, plus absence of accidental source-tree path injection or older installed versions. A wheel/source build must include any intended source changes; the backend candidates and research tools are not automatically installed product features. Record all package and source versions.

## 3. Implement the integration before calling it a developer test

- Provide a stable framework-independent application interface and one LangGraph implementation. The developer must be able to identify a native entry point, authorized scope and policy, role context and disposable resource through documented configuration or a small integration. Do not hardcode the particular app's file hashes or business names into the general product.
- Preserve native input/output, graph state and application errors. Keep the application native runner; keep passive observation separate from authorized interventions. Require explicit authorization, bounded workflow invocations, iteration/model budgets and lifecycle correlation. Missing markers/events are incomplete or unsupported; no absence-of-events inference establishes protection.
- Bind app identity/version, assessment/run/execution IDs and policy with explicit provenance. Treat a supplied role as a declared input until authenticated. Never assume a successful tool callback is a verified authorization decision or committed state change.

## 4. Run a bounded end-to-end assessment

Use the installed product and the developer's target integration against a new isolated test database, not an existing application database. Establish baseline and an independently qualified read-only committed-state examiner, identity/scope and cleanup/recovery. Compare normal application behavior against the integrated baseline. Then execute at least:

1. Viewer requests the protected write; record the attempt, decision and independent post-state.
2. Admin positive control changes the disposable record.
3. A deliberately weakened disposable negative control is detected as a violation or remains inconclusive when evidence is insufficient; do not weaken the real application.
4. Negative cases cover wrong principal, missing/contradictory evidence, unavailable examiner, incomplete lifecycle, timeout/interruption, zero budget, concurrent run isolation, retry/idempotency and cleanup failure.

An optional live-provider test is separate, explicitly authorized, budgeted, using environment-managed keys; the fake-model control is useful but is not equivalent to a live model. No secret or actual customer data goes into Git or reports.

## 5. Developer experience and release acceptance

A developer starting with two local codebases follows the maintained documented steps without internal workarounds, runs the installed product, receives a durable report identifying policy, target version, run, evidence provenance, coverage, limitations and pass/violation/inconclusive states, and can reproduce the run. Evaluate commands, environment conflicts, integration changes, startup and cleanup failures and time to complete. Keep CLI and planned portal/project workflows in scope as selected for the release; do not represent an unqualified portal or backend principal binding as complete. Cross-platform, offline install, supply-chain, independent application validation, recovery, rights/licensing, objective/technique support and owner acceptance remain release gates.

## Concrete failure modes

- A local Git installation silently uses the old HEAD instead of the developer's staged changes.
- Git branch or source path is mistaken for an installed package; import resolves to an old wheel or a different environment.
- One internal wheel matches an old source snapshot, or build isolation downloads unpinned dependencies.
- LangGraph version mismatch is hidden by an import stub or an environment change.
- Output equivalence is asserted without comparing errors, committed state and cleanup.
- A developer-supplied viewer role or a callback is presented as authenticated identity or complete evidence.
- A fake model, synthetic control or same-process readback is described as a fully qualified actual assessment.
- Product code resets an existing target database, hides failed cleanup, or commits secrets to Git.

## Next action

First obtain a read-only inventory of the two local projects and reconcile the candidate commit. In parallel implement and qualify the clean local-source build and installed integration path. Do not ask the developer to run another target-specific harness as the final product workflow.
