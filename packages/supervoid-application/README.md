# Application graph binding: development candidate

## Live preflight in dev18

Start with the [named review walkthrough](../../docs/I01.md). The installed CLI retrieves
the exact named draft and reviewed objective over authenticated local TLS. Optional
`--baseline` and `--baseline-context` inputs allow local review of an existing passive
observation. Use `--mapping-review` for scoped selections from declared candidates.
Every input remains subject to revalidation. The CLI keeps execution disabled and
never promotes a name match or developer selection to verified evidence.

The LangGraph adapter also recognizes a single messages channel from a supported
local schema export or literal typed state. See [the application review guide](../../docs/APPLICATION_REVIEW.md#langgraph-message-inputs)
for the supported shape, required owner checks and rejection conditions.

### Connect a named draft to a local input contract

Use the installed dev18 command from the selected draft. Replace the capitalized
placeholders with values from your trusted local session and synthetic application.
Use a private working folder. Each file must be a regular file of 1 to 65,536 bytes.

```text
supervoid-preflight --portal-port PORT --portal-cert "CERT" --project-id PROJECT --assessment-id ASSESSMENT --application-id APP_ID --manifest "application.json" --connect --environment isolated --configuration-file "settings.json" --python-source "workflow.py"
```

Choose the actual environment label. It does not prove isolation. Use only non-secret
configuration. Measurements cover the two supplied files, excluding transitive imports,
service state and credentials. Supply a Python source file for syntax-only discovery.
If multiple surfaces match, select one with --python-kind callable or typed-state
and --python-symbol NAME. For a JSON contract, replace --python-source and related
flags with --workflow-file FILE --input-schema FILE. A nested required string field
can be projected to a request object. Extra required values, array paths, ambiguous
matches and conflicting resource or role declarations prevent a clean proposal.

After inspecting the output, rerun the full command with each suffix in order.

1. `--propose-review "choices.json"` creates a proposal when there are no gaps.
2. `--mapping-review "choices.json" --save-connection "connection.json"` records your
   selections after you check them. Only exact declared candidates are accepted.
3. `--mapping-review "choices.json" --check-connection "connection.json"` compares
   the saved receipt with the current authenticated preview and local measurements.

Use new files for new decisions. Optional passive baseline and context inputs must
be repeated unchanged through review. A consistent selection provides no authorization
or verified capability. The separate fixed lab uses a built-in profile and the same
resolver. It cannot consume arbitrary application receipts or invoke the supplied code.

### Signed evidence review

Dev17 adds the installed `supervoid-evidence` command for the synthetic I01
receipt profile. Use an environment with the approved cryptography dependency
from the portal development environment. The offline core install alone does
not include that dependency. See the [evidence walkthrough](../../docs/I01.md#review-signed-synthetic-evidence)
and the [receipt contract](../../docs/I01_EVIDENCE.md). Receipt verification
cannot start an application or confer authority. The fixed native lab and
older local reports retain their separate commands and storage.

## Declaration preflight development candidate

Development version 0.1.0.dev9 accepts an optional `--input-schema` JSON file.
It applies a small built-in vocabulary of request-text hints unless custom
`--input-rules` are supplied. Rules without a schema are refused. It reports typed, name-based input
suggestions and ambiguous matches without importing or running the target.
These suggestions are inferred, never confirmed application capabilities,
authenticated roles or execution permission. Open objects and unsupported
schema keywords remain visible or are refused. The source schema and rules
are bound into the preview snapshot. An example rule format is in
`packages/experimental/assessment_contract/examples/generic-input-rules.json`.
The maintained implementations are in this package. Their historical
experimental module names are compatibility wrappers that import the same
contract types. The wrapper source checkout needs this package source or an
installed compatible application package.

The `integration-tests` directory exercises the candidate portal and installed
application package together. It requires backend test dependencies and an
installed application wheel. These tests
are separate from the frozen portal-only build profile and are required for
this candidate's integration verification. From the repository root, run
`python -I -B tools/test_application_integration.py` using the separate
environment with the candidate wheel and backend test dependencies installed.
The runner supplies the repository fixture paths and rejects a source-tree
application import.

The candidate frontend client contract can also be checked from the repository
root using `node --experimental-strip-types --test
packages/supervoid-application/integration-tests/assessment-client.test.mjs`.
These tests use synthetic HTTP responses and do not enable the assessment API
in the default deployment.
For the paired backend-response test, first run
`python -I -B tools/capture_assessment_candidate_fixture.py --out PATH` in a
backend test environment, set `SUPERVOID_ASSESSMENT_FIXTURE` to that new file,
and run the adjacent `assessment-client-backend.test.mjs` with the same Node
options. The capture contains disposable data and excludes authentication
tokens. Remove it after the test.

Development version 0.1.0.dev12 discovers bounded top-level Python callable
and `TypedDict` input candidates from `--python-source FILE` without importing
or executing it. It reports candidate roles and whether to review a surface,
resolve several surfaces, or supply hints. It never chooses a symbol, verifies
runtime behavior or grants authority. Dynamic definitions, imports, rebinding,
other source files and unsupported annotations remain unverified. Source and
suggestion rules are bound to the snapshot; a change requires a fresh review.

Development version 0.1.0.dev11 connects syntax-only Python input inspection to
the installed preflight. Supply `--python-source FILE --python-symbol NAME
--python-kind callable` (or `typed-state`) instead of `--input-schema`. Supervoid
parses the supplied source without importing or executing it. Syntactic fields
and name-based candidates are unverified hints, unknown fields remain explicit,
and changes to the source or selected symbol invalidate the preview snapshot.
This is partial input-shape discovery, not proof of runtime capability, identity,
permission or assessment readiness. It does not discover protected operations.

Development version 0.1.0.dev10 exposes the record-and-objective preview through
`supervoid-preflight --assessment-record RECORD.json --objective OBJECTIVE.json
--objective-digest DIGEST`, together with the existing manifest and expected
application, project and assessment IDs. All inputs, including the digest, are
caller-supplied and unverified. This does not fetch records, confirm current
access or authorize execution. The existing `--draft` mode remains supported.

Development version 0.1.0.dev6 can bind caller-supplied, exact-revision
objective metadata and an independently supplied digest to a preflight
snapshot. It does not authenticate the metadata or digest. A changed card
invalidates its snapshot. Catalog revision aliases are not inferred.

Development version 0.1.0.dev5 adds a function that combines assessment-record
validation and preflight preview. It does not retrieve records or establish
their authenticity, freshness, permissions, or execution readiness.

Development version 0.1.0.dev4 adds a strict metadata projection function for
an assessment record. The function validates exact scope and objective revision
but does not authenticate, retrieve or establish freshness of the record. At
that version the CLI accepted only a caller-supplied draft; it could not run an assessment.

Development version 0.1.0.dev3 additionally reports resource groups whose
present candidate rows have no resource reference in common. This identifies
conflicting declarations. A common reference remains an unverified claim.

Version 0.1.0.dev2 adds the installed `supervoid-preflight` command. It
reads a draft and a declaration manifest as JSON and proposes matches for
AE-OBJ-001 revision `v1`. Its vocabulary is provisional. The output is
unassessed, cannot authorize execution and does not establish that declarations
are accurate. It does not load an application, execute a graph, connect to
its database or call a model. The command reads the two files supplied by the
developer.

The draft format is:

```json
{"project_id":"11111111-1111-4111-8111-111111111111",
 "assessment_id":"22222222-2222-4222-8222-222222222222",
 "name":"Review","objective_id":"AE-OBJ-001","objective_revision":"v1"}
```

A manifest provides `schema_version: 1`, an `application` object with
`application_id`, `release`, `input_schema_id` and `adapter_id`, and a
`declarations` array. Each declaration has `capability`, `kind`,
`resource_group`, `resource_ref` and `source`. The four provisional
kind/group pairs are request/input, review-change/review,
review-readback/review and boundary-evidence/review. Use a shared resource
reference for the same review. Every label is a developer assertion.

```powershell
supervoid-preflight --draft draft.json --manifest manifest.json `
  --project-id 11111111-1111-4111-8111-111111111111 `
  --assessment-id 22222222-2222-4222-8222-222222222222 --application-id my-app
```

The command compares these identifiers and can compare a prior
`--expected-snapshot`. These values are caller-supplied and do not
authenticate the caller, draft or project. File-only commands neither retrieve
the draft from the portal nor persist a mapping. Snapshot identity is for change
detection only. Matching labels do not prove review semantics, actor identity,
state isolation, trusted boundary or examiner evidence. Duplicate and ambiguous
candidate declarations remain visible. Do not treat a single candidate as a
verified selection.

The shared mapping contracts have one maintained implementation in this
package. Historical experimental imports delegate to it for compatibility.
The verifier uses the version in `pyproject.toml` and checks the CLI entry point,
source files, dependency metadata and wheel records. Earlier wheels remain for
historical reference. General application assessment is still gated.

This separate installable candidate preserves a native graph's returned value while exposing the existing core adapter's structured observation. It is not the assessment runner, a security verdict, an authorization boundary, or a supported general adapter. The application owner must authorize and isolate runs; the existing runner and policy controls remain responsible for assessment execution.

The wrapper is one-use and requires a fresh `ExecutionRef` for every run. Its `invoke` returns the native result or propagates the native exception; `observation` retains the core adapter status separately. An `INCOMPLETE` observation is not a success finding. The core adapter snapshots inputs and changes native configuration, so transparent behavior is not guaranteed; qualify output, side effects, errors, state, concurrency, lifecycle and cleanup against each target. The binding does not add lifecycle markers or fabricate tool events.

This package's pinned core dependency can be installed from a local Git worktree or verified offline wheelhouse. LangGraph and its dependencies must be supplied separately; there is no claim of compatibility with the target's declared version until tested. Only live preflight connects to the selected loopback portal. The binding starts no network or model activity of its own. A native application can do both.

## Local development installation

The candidate has a separate development wheel in `dev-wheelhouse`. It is not an official release and does not add the package to the existing Supervoid entry point or runner. It is intended for local qualification. Check the Git source checkout is the intended reviewed commit. From the Supervoid checkout on Windows, use a **new** virtual environment outside the repository:

```powershell
py -3.12 -I -B .\tools\verify_migrated_sources.py
py -3.12 -I -B .\packages\supervoid-application\verify_wheel.py
py -3.12 -m venv C:\path\to\new-test-venv
$python = "C:\path\to\new-test-venv\Scripts\python.exe"
& $python -I -B -m pip --isolated install --no-index --no-deps `
    .\release\wheelhouse\supervoid_engine-1.0.0-py3-none-any.whl `
    .\packages\supervoid-application\dev-wheelhouse\supervoid_application-0.1.0.dev18-py3-none-any.whl
& $python -I -B -m pip check
& $python -I -B .\packages\supervoid-application\tests\test_binding.py -v
```

Stop on any error. The verifier compares source payload and wheel metadata; it does not authenticate the publisher. A dependency-complete LangGraph environment is needed separately for `tests/test_langgraph_binding.py` and actual-agent trials. The full Supervoid developer entry package has additional dependencies and is not installed by this subset example. The wheel and this package must be requalified when source or build versions change.

## Caller interface

The owner supplies an already constructed native graph and a unique typed `ExecutionRef`. In an explicitly authorized isolated run, construct `BoundObservedGraph(graph, execution)`, pass that object where the application expects an object with `invoke`, then inspect `binding.observation` after the call. The return value is the graph result; native exceptions propagate. The existing adapter can return incomplete or error observation even when application code ran. Do not reuse a binding or an execution ID. A binding is not globally replay-protected and does not independently authenticate the reference, enforce budgets, or verify a resource. It does not enable target execution by the Supervoid runner.
