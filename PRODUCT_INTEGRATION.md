# ATLAS ENGINE Phase 1 product integration candidate

## Scope

This experimental source candidate connects the existing governed runner's reference report
format to the portal. A developer explicitly submits a report to a project. Project owners
with developer write scope may submit. Project members may read. The original fixture
routes remain separate. Exact-byte retries are idempotent; conflicting run IDs are refused.

The portal displays the report's own outcome as an **unverified reference submission**.
The hash establishes stored-byte integrity only. The portal does not authenticate the
runner, establish independent examiner custody, authorize execution, or issue an actual
application security verdict. This candidate supports only the pinned synthetic
review-reference identity and AE-OBJ-001 / AML.T0053.

## Verification performed

- Linux, Python 3.12, Node 22.22.0: 124 backend tests and 55 frontend tests passed.
- TypeScript and Vite production build passed. Build context generated with frozen baseline wheels.
- The prior Windows cumulative Docker qualification passed for the fixed synthetic reference
  according to the supplied Windows log. It did not qualify this new portal integration.
- PostgreSQL migration, live container deployment, Windows execution and browser acceptance
  for this candidate remain unverified. No production release or independent agent verdict is claimed.

## Build

The included build-context is a generated convenience snapshot. For reproducibility, run
source/tools/build_local.py with Python 3.12 using -I -B, Node 22.22.0 and npm CLI.
Use a new output directory outside source and the included wheel-input directory.
The Python environment needs the dependencies in source/supervoid-engine-platform/requirements.txt.
npm ci and pip installation may access package registries. Review the pinned dependency
files and use your approved package mirrors where required.

No services are started by the build tool. The compose file requires explicit project,
image and port settings to reduce accidental collisions. Do not use the old 0.1.13
management CLI to migrate or overwrite an existing instance. Live deployment requires
a separately qualified isolated provisioning procedure and secrets.

## API and submission

POST /api/v1/projects/{project_uuid}/runner-reports accepts the original UTF-8 JSON report
(up to 1 MiB), with a short-lived human developer bearer token. GET on the collection
and GET on /{run_uuid} require project membership. The list uses an optional after UUID
cursor. Reports are immutable through the runtime API.

Once a separately qualified candidate portal is available, an authorized owner may run
source/tools/sync_runner_reference.py with --report, --project and --port. It prompts
for the bearer token without echo and sends it only to 127.0.0.1. It never executes an
agent. Do not paste tokens into logs. The portal shows submissions under Reports.

## Closure gates

Verify the candidate on Windows, then qualify migration and privileges on a new isolated
PostgreSQL instance, test submission and readback in the browser, and record the result.
Independent real-agent execution and examiner custody remain separate acceptance gates.
