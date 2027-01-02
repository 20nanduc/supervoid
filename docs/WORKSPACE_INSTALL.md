# Install the Supervoid review workspace

**0.2.1rc21 · private development candidate · external testing pending approval**

Use a dedicated CPython 3.12 environment beside your application. This candidate
contains a local portal, a synthetic identity, a private SQLite store, application
preflight and a fixed review-status lab. It cannot authorize an application.
The optional hosted test request requires an independent operator to provision
and supervise the disposable native test. Follow APPLICATION_REVIEW.md.
Application evidence, lab results and signed synthetic records stay distinct.
The local identity authenticates access to this workspace only.

## What to obtain before starting

Ask the approved supplier for the candidate directory, a separate directory of
third-party wheels for your operating system and CPU, and three independently
authenticated SHA-256 values for the installer, candidate manifest and dependency
inventory. The candidate directory contains only install_workspace.py,
candidate.json, WORKSPACE_INSTALL.md, APPLICATION_REVIEW.md and wheelhouse. Keep the original files
together. Stop if the supplier, digest or intended platform is uncertain.

Use an ordinary account and a private local directory outside Git, shared storage,
existing virtual environments and cloud sync. Check the parent directory ACL on
Windows. Keep project data, keys and reports separate from the software. You need
CPython 3.12 with venv and ensurepip, a browser and two private terminals.
No Node, Docker, Git checkout, network package resolution, model or admin account
is required at runtime. The Windows commands below still need platform qualification.

The fixed disposable lab uses Linux with libseccomp.so.2 or Windows with
Job Object support. Linux limits address space, CPU, open files and file size
and denies new sockets, processes and threads in the worker. The Windows
worker uses a Job Object for memory, CPU and process count and a Python network
guard for the fixed code. Windows enforcement has not been independently
tested. An unavailable worker guard stops the lab. Installation, evidence
review and historical reads do not require a worker.

## Install offline

In a clean shell, set the three digest variables from the independent record.
Use a new absolute environment path. The installer refuses existing paths and
does not change your agent environment or global PATH.

On Windows, start PowerShell in the directory containing the candidate and dependencies folders.

```powershell
$ErrorActionPreference = "Stop"
$scriptPath = ".\candidate\install_workspace.py"
if (!$InstallerSha256 -or (Get-FileHash $scriptPath -Algorithm SHA256).Hash -ne $InstallerSha256) { throw "Installer mismatch" }
py -3.12 -I -B $scriptPath verify --sha256 $CandidateSha256
if ($LASTEXITCODE) { throw "Candidate check failed" }
$environmentPath = Join-Path $PWD "Supervoid CLI"
py -3.12 -I -B $scriptPath install --sha256 $CandidateSha256 --dependencies .\dependencies --dependency-sha256 $DependencySha256 --environment $environmentPath
if ($LASTEXITCODE) { throw "Preserve the output and inspect the failure" }
$env:PATH = "$environmentPath\Scripts;$env:PATH"
supervoid workspace doctor
```

On Linux use the same directory layout with lowercase hex digests.

```sh
set -e
installer=./candidate/install_workspace.py
test "$(sha256sum "$installer" | cut -d' ' -f1)" = "$InstallerSha256"
python3.12 -I -B "$installer" verify --sha256 "$CandidateSha256"
python3.12 -I -B "$installer" install --sha256 "$CandidateSha256" \
  --dependencies ./dependencies --dependency-sha256 "$DependencySha256" \
  --environment "$PWD/Supervoid CLI"
export PATH="$PWD/Supervoid CLI/bin:$PATH"
supervoid workspace doctor
```

Expect version 0.2.1rc21, objective AE-OBJ-001 v1, execution_authorized false,
actual_target_qualified false and security_verdict null. The doctor checks installed
package versions, internal payloads, bundled portal assets and the objective card.
It detects drift in a trusted installation. It cannot certify a compromised host.
Use the matching CLI and portal for online review. After a restart, follow
[the recovery instructions](APPLICATION_REVIEW.md#resolve-an-interruption)
to reconcile existing signed records on the original installation.
Use the same session-only PATH in a second terminal or call the executable under
Scripts or bin by absolute path. Never put a token in a command or project file.

## Check a separate LangGraph test environment

Skip this section for portal access or the disposable lab. For the optional
reference SDK, obtain the separate **langgraph-dependencies** wheel directory
and its independent SHA-256 inventory digest. The base installer deliberately
refuses extra packages in the base folder. Use a new SDK path outside the
application and outside Git. Both environments use the same Supervoid build.
The SDK installation includes the reference adapter and its dependencies.
It does not copy your application, its code, settings or other libraries.

The optional `--application-environment` value is an existing standard CPython
3.12 venv **directory** on the same OS. The check reads pyvenv.cfg and
distribution metadata. It never launches that interpreter. It refuses
shared site packages, .pth redirections, duplicate distributions, mismatched
shared versions and missing or incompatible LangGraph and langchain-core.
Use a conventional isolated environment when metadata is ambiguous. A passing
check cannot prove application compatibility. Packages outside the inventory
still need a separate dependency review and application regression test.

In PowerShell, after verifying the installer as above, set $LangGraphSha256
from the independent record and $ApplicationVenv to the approved environment
path. Use lowercase hex digests. Keep both new shell paths separate.

```powershell
if (!$ApplicationVenv -or !$LangGraphSha256) { throw "Missing environment or adapter inventory digest" }
$bindings = @("--sha256", $CandidateSha256, "--dependencies", ".\dependencies", "--dependency-sha256", $DependencySha256, "--langgraph-dependencies", ".\langgraph-dependencies", "--langgraph-sha256", $LangGraphSha256, "--application-environment", $ApplicationVenv)
py -3.12 -I -B $scriptPath check @bindings
if ($LASTEXITCODE) { throw "Review the environment and supply mismatch" }
$sdkPath = Join-Path $PWD "Supervoid SDK"
py -3.12 -I -B $scriptPath install @bindings --environment $sdkPath
if ($LASTEXITCODE) { throw "SDK installation failed" }
& "$sdkPath\Scripts\supervoid.exe" workspace doctor --langgraph
if ($LASTEXITCODE) { throw "Adapter check failed" }
```

On Linux, from the same verified layout, set the same two variables. In Bash use

```bash
set -eu
bindings=(--sha256 "$CandidateSha256" --dependencies ./dependencies --dependency-sha256 "$DependencySha256"
          --langgraph-dependencies ./langgraph-dependencies --langgraph-sha256 "$LangGraphSha256"
          --application-environment "$ApplicationVenv")
python3.12 -I -B "$installer" check "${bindings[@]}"
python3.12 -I -B "$installer" install "${bindings[@]}" --environment "$PWD/Supervoid SDK"
"$PWD/Supervoid SDK/bin/supervoid" workspace doctor --langgraph
```

For a fresh adapter-only check without an existing test venv, omit the
application directory option and its value. In that case application_metadata
is null. The check verifies the candidate and wheel inventories without creating
an environment. The install step repeats those checks, verifies each staged
wheel, installs offline, checks dependencies and tests the adapter imports.
Expect langgraph_import_checked true on the SDK doctor. A successful import
cannot grant execution rights. Stop before any native test until approval.

## Start, sign in and select a review

In a terminal, `supervoid workspace doctor` shows the verified version, file
count and startup commands. The application review prints the current state,
missing evidence and next step. For the complete machine-readable result add
`--format json` to doctor or application review. Redirected output and token
pipes retain JSON by default. A successful command can still describe gaps or
an inconclusive result. A refusal exits with status 2.


1. In terminal one create a fresh workspace with application record storage
   using `supervoid workspace init "review portal" --application-records` and leave it running.
   This creates the version 6 tables. It grants no approval and loads no policy.
   Enter `open` or navigate to the printed loopback browser URL. Enter `login`
   for a short-lived synthetic token and sign in. Request fresh tokens when needed.
2. Create or open a project. Open **Assessments**. Filter by **Integrity** or
   search for I01. Review the reporting-only rule, authorized editor control
   and evidence requirements. Choose **Select objective**, enter a name and
   choose **Save draft and continue**. The draft is bound to AE-OBJ-001 v1.
3. Under **Agent integration** choose **Native Python** or **LangGraph**. To
   see the temporary summary in this draft, turn on sharing before copying.
   Select **Copy command**. The project and assessment IDs are already filled in.
   Leave the launcher open. Run the command from a new private review folder in
   a second terminal using the installed CLI. No edits to the command are needed.
4. Enter the launcher’s **CLI** port and public certificate path, stable app ID,
   release, approved Python entry file, optional tool files and non-secret
   configuration path. Use absolute paths for files outside this folder.
   Request a new token with `login` and enter it only at the hidden prompt.
   The inspector reads syntax without importing the application. Compare all
   four roles and the protected review resource. Resolve any gaps or conflicts
   before accepting. For a hand-written manifest use **Advanced commands and
   examples** and **Review local capability mappings**. Templates require edits.
   For signed mappings, add the [application profile options](APPLICATION_REVIEW.md#bind-an-application-profile)
   before accepting any choices.
5. For your own application, follow APPLICATION_REVIEW.md and use the application
   guide in this draft. Reuse the command and identical inputs at each decision
   or when independent records arrive. Automatic connections require the v2 passive lifecycle
   policy. Leave this terminal open. After mapping approval, give requirements.json
   to the operator and confirm the digest separately. In a new version 6 workspace,
   enter `policy` at the original prompt and follow the
   [operator instructions](APPLICATION_REVIEW.md#load-a-policy-in-the-running-portal).
   Live capture requires version 5 or 6. For older versions 1–4 only,
   use enable-application once and retain the private backup. For the optional [synthetic reservation checks](APPLICATION_REVIEW.md#check-a-single-use-synthetic-reservation), upgrade version 5 once as well. The CLI cannot dispatch a target.
   No lab result can substitute for your own records.
6. For the fixed example choose **Run the disposable review lab**. Inspect the lab's
   separate connection and plan before pasting their digests. Use a fresh review-01
   output name for each attempt, consistently across the commands. Only the explicit
   synthetic confirmation can run the lab. Read the local report with the displayed
   show command. Sync and open **Report history** on this draft. Expand **Disposable lab references**. Preserve the
   report, runtime.json and journal. A denial with a committed change remains inconclusive.
   During a named lab run, the parent checks the active stage before, during
   and after each fixed child. Each worker has at most 10 seconds within the
   shared 30-second runner budget. Limits include 2 seconds of CPU, 128 MiB
   of memory, a 1 MiB SQLite store and a 4096-byte response per worker.
   Only one decision, two workflow reservations and one separate editor control
   are available. All provider calls and spending are disabled.
   Cancellation, a lost status check or timeout
   stops further stages. Preserve incomplete state for inspection. Stopping a
   child cannot roll back a commit. This guard covers only the single-process
   lab workers. It provides no sandbox or termination of a developer's agent.
7. Use `stop` in terminal one. Reopen with `supervoid workspace resume "review portal"`.
   Always use the current ports, certificate and login. Recheck preflight and start
   a fresh plan after restart. Retry sync from the original completed workspace.
   Never repeat a dispatched run to repair an acknowledgement.

For a disposable portal use `supervoid workspace disposable`. Closing it destroys
that portal's history. For signed evidence, obtain a separately reviewed synthetic
issuer policy and access to the appropriate issuers before following the draft's
evidence steps. Stop the persistent workspace first, then use the following commands
for a version 1 upgrade and subsequently for each restart with the policy.
Skip enable-evidence on versions 2–6, including new --application-records workspaces.

```text
supervoid workspace enable-evidence "review portal" --destination "before evidence"
supervoid workspace resume "review portal" --evidence-policy "policy.json"
```

Save a new connection after restart. Register the request before collecting
receipts. Review the signed packet locally before sync. A valid signature alone
does not establish that the observations came from an independent source.

## Recovery and compatibility

For a stopped installation, keep snapshots and the private originals separate.

```text
supervoid workspace backup "review portal" --destination "review snapshot"
supervoid workspace restore "review snapshot" --destination "restored portal"
supervoid workspace resume "restored portal"
```

A restore receives a new identity. Old plans, credentials and outstanding sync
requests cannot transfer. Use resume on the original directory for normal restart.
For a refused installation check CPython, paths, wheel versions, independent digests
and permissions. Preserve incomplete output and retry in a new directory. Do not
merge environments. Retain the earlier installation and snapshot for rollback.

The prior eight-wheel distribution and historical CLI remain separate. The new
candidate uses seven unchanged engine wheels, the dev18 application wheel and
the rc21 wrapper. Use `supervoid workspace` and `supervoid assessment` for this
journey. The older `supervoid start` lifecycle serves a different profile.

## Maintainer checks

Build from a clean reviewed checkout using CPython 3.12, wheel 0.48.0 and the
locked frontend dependencies provisioned with an approved npm ci in
supervoid-frontend. The development checks used Node 24.24.0. Leave out .env
files and VITE_ variables. Choose an unused destination outside the checkout.

```sh
python3.12 -I -B tools/test_workspace_candidate.py
python3.12 -I -B tools/build_workspace_candidate.py --output ../candidate
python3.12 -I -B ../candidate/install_workspace.py requirements
python3.12 -I -B ../candidate/install_workspace.py inventory --dependencies ../dependencies
python3.12 -I -B ../candidate/install_workspace.py inventory --langgraph --dependencies ../langgraph-dependencies
```

The requirements command lists expected wheel names and fixed versions for the
current host. Independently select and approve every remaining version. Supply
the optional adapter inventory only for the SDK profile. Inventory reports
the ordered file hashes and the aggregate dependency digest for each directory.
Independently review origin, licenses, platform tags, exact versions and hashes
of every supplied wheel. Compare two clean builds and authenticate all three
digests through the approved distribution process. A locally computed digest
alone establishes no trust. The builder includes frontend notices but supplies
no third-party Python wheels. Never include local databases or credentials.

After a fresh Linux install, the setup-only check starts a private loopback
instance, signs in, creates and retrieves a named draft, confirms static
mapping and verifies restart. It stops at the independent policy boundary.
It uses a POSIX terminal and temporary data. No test workflow runs.

```sh
"../Supervoid CLI/bin/python" -I -B tools/test_installed_workspace.py --setup-only
```

To exercise operator preparation, in-session loading, plan review, registration,
retry and cancellation with disposable public keys, use the same command with
`--policy-only` in place of `--setup-only`. It stops before binding or execution.

For the separate full synthetic harness, run the following from the checkout using the
installed interpreter. The harness needs a POSIX pseudo-terminal and Node for the
TypeScript driver. It tests 14 existing commands and six scoped application commands in unrelated private directories
against temporary loopback data. It makes no claim about visual browser operation.

```sh
"../Supervoid CLI/bin/python" -I -B tools/test_application_records.py
"../Supervoid CLI/bin/python" -I -B tools/test_auto_connect.py
"../Supervoid CLI/bin/python" -I -B tools/test_application_status.py
"../Supervoid CLI/bin/python" -I -B tools/test_passive_lifecycle.py
"../Supervoid CLI/bin/python" -I -B tools/test_installed_workspace.py
```
