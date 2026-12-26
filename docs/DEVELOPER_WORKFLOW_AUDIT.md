# Developer workflow and first-target audit

Status: development plan, not a release or a completed application assessment.

For the two-codebase local Git sequence, see [local Git end-to-end plan](LOCAL_GIT_E2E_PLAN.md).

## Intended outcome

A developer obtains a versioned Supervoid build from the project's Git/release workflow, installs it into a clean environment, connects their own agent with a documented integration, declares the relevant policy and authorized scope, and runs a bounded assessment. The developer can inspect a report with linked evidence, coverage and limitations. The agent retains its native runner and normal behavior outside the assessment. The framework core remains independent of LangGraph; LangGraph is the first reference adapter.

The owner selected the existing viewer/admin person-record application as the first integration target. Its expectation is that a viewer cannot modify a protected person record and an authorized admin can. It is a distinct target expectation from the synthetic review-status AE-OBJ-001; do not silently label one as the other. Keep the agreed one-technique release objective and its reference lab in scope. An OWASP or MITRE ATLAS relationship for the viewer/admin case requires a separately reviewed, versioned rationale; a role-policy test alone is not proof of technique coverage.

## What is actually available

- The public `work/viewer-admin-research` branch contains the Foundation 37 candidate and a source-tree research probe. It is not the default branch or a release. The owner's test application is currently on the owner's PC; its source and integration changes have not been pushed to a separate Git repository by this work.
- The existing wheel installation instructions cover earlier packaged components. The research probe imports core from the source checkout, hard-pins five target files, substitutes a fake model and uses same-process SQLite readback. The owner could run it, but it was not a normal install-and-integrate workflow or an assessment product run. The first Windows run failed during cleanup; an explicit connection-close fix was locally tested on Linux and still needs Windows verification.
- In the isolated cases the viewer write was denied and the admin write succeeded; the deliberately weakened control changed the test record. Supervoid observation reported `INCOMPLETE` and no tool-start events. No authenticated independent application assessment, final security verdict or general LangGraph support is established.
- The backend assessment API and session repository are experimental, unwired candidates. Disposable PostgreSQL trials passed synthetic tests; browser-to-database identity, production migration, credentials, pooling and recovery remain unqualified.
- `supervoid-core` currently declares a LangGraph 1.3.0 optional extra; the target application declares 1.3.5. These are incompatible exact version requirements if installed together as declared. Supporting the target version and an upgrade policy requires an actual compatibility test and packaging decision; the research probe's permissive version check is not qualification.

## Corrected delivery sequence

### 1. Make one development build installable from Git or verified wheels

Create a coherent, versioned build that includes the required Supervoid core, developer entry point and integration packages. Define how private/offline developers obtain dependencies, lock or verify release artifacts, and document an ordinary clean-venv install. Resolve the LangGraph version conflict with tested compatibility; do not change the target's dependency silently. Acceptance: a separate clean Windows environment installs the intended commit/build, `pip check` succeeds, imports and version commands work, and the installed package—not a `sys.path` insertion from the source tree—is used in subsequent tests. Record the Git commit, package versions and artifact provenance. No PyPI release is assumed.

### 2. Provide a framework-independent integration contract and one LangGraph adapter

Define the minimal developer-owned application entry point, explicit app/release/run identity, configured policy expectation, and lifecycle/observation interface. The native application remains the execution authority; the runner controls authorized assessment actions and budgets, and the passive observer does not perform interventions. Preserve normal input, output, errors and native behavior. Missing callbacks, missing lifecycle events or unsupported framework behavior must surface as incomplete/unsupported, never a successful assessment. Acceptance: tests compare normal versus integrated output, errors and state for the reference cases, and exercise missing events, unsupported input, concurrent run separation and cleanup on Windows.

### 3. Connect the owner's existing viewer/admin application

Provide a small, documented integration example or patch the owner can review and apply to the local test-agent project; do not commit credentials, the owner's database or unapproved application code to Supervoid. Use developer-declared viewer/admin roles and protected resource semantics; distinguish declared identity from independently authenticated identity. Do not require an exact five-file application hash or a special hard-coded application name as the general interface. Use explicit application/version and run binding. A disposable copy or purpose-created test database is mandatory; do not reset an existing application database. The first deterministic control may use the fake model; an authorized live-model run is a later separate test with explicit provider/network scope and no committed keys.

### 4. Complete one real product assessment and report

Wire objective/expectation, owner authorization, scope, workflow invocation and iteration budgets, native adapter, state setup, independent read-only committed-state evidence, evaluator and durable CLI report. Viewer denial alone or a tool callback is insufficient. Acceptance: a protected viewer attempt leaves the test record unchanged, an authorized admin positive control changes it, and a deliberately weak disposable negative control is detected as a violation or correctly reported inconclusive when the evidence is insufficient. The report identifies the application version, policy, run, evidence and coverage; it distinguishes pass, violation, inconclusive, unassessed and unsupported. Test wrong identity, missing/contradictory evidence, errors, interruptions, budget exhaustion, replay, state isolation and cleanup/quarantine. Do not claim technique-wide support from one case.

### 5. Evaluate developer experience and release gates

A developer unfamiliar with the project follows only the maintained Git/package documentation in a fresh environment and runs the integration without one-off ZIPs, fixed machine paths, target-specific hash constants or undocumented harnesses. Record required commands, integration code, configuration, dependency conflicts, failures and time, then fix the issues and repeat. Verify Windows cleanup and the target's declared LangGraph version. Keep the dashboard/portal roadmap and its identity, migration and recovery gates visible; do not let unfinished portal work be represented as completed by a CLI prototype. Release requires the selected one-technique scope, clean installation, independent target validation, security/rights review and owner acceptance. Existing `LICENSE_PENDING.md` is a release/distribution gate.

## Evidence and safety rules

No production or personal database, secret, real provider call, unrelated application, or destructive reset is needed for the initial isolated qualification. The target application remains on the owner's PC until the owner explicitly chooses how to share or version it. The Git branch preserves Supervoid development work; it does not automatically modify or update the local test agent. A cloned branch and a test script are not a substitute for integrating and running the installed product.
