# Developer quickstart — local fixture review

This is an installable, offline SDK for learning the evidence and reporting workflow.
It does not run your agent, connect to a model provider, or make a
security verdict about an application. Local review needs no network; the optional
explicit sync-fixture command transfers verified synthetic evidence only to the explicitly selected loopback portal. A project in this SDK is separate from
a portal project.

## Install from approved local artifacts

Requires Python 3.12. Use a new virtual environment in a separate application
directory. The build owner runs the repository's tools/build_wheels.py with
`python -I -B` and an absolute external `--output` path and `--frozen-wheelhouse` pointing to the verified candidate's wheelhouse. The five approved predecessor wheels are preserved byte-for-byte; only the developer CLI and offline SDK are rebuilt. Deliver the wheelhouse
and offline-requirements.txt together with independently verified hashes.
First verify the original ZIP SHA-256 against its separate audit and run the included delivery verifier as described in [Integrated owner acceptance](INTEGRATED_ACCEPTANCE.md). No registry, source checkout, Docker, API key or Internet is required for
the following four-wheel installation. In PowerShell, from your separate working folder:

```powershell
if (Test-Path .venv) { throw "Use a new environment" }
py -3.12 -m venv .venv
if ($LASTEXITCODE -ne 0) { throw "Environment creation failed" }
$python = ".\.venv\Scripts\python.exe"
$offline = ".\.venv\Scripts\atlas-offline.exe"
$delivery = "D:\approved-delivery"
& $python -m pip --isolated install --no-index --find-links "$delivery\wheelhouse" --require-hashes -r "$delivery\offline-requirements.txt"
if ($LASTEXITCODE -ne 0) { throw "Command failed; preserve state" }
& $python -m pip check
if ($LASTEXITCODE -ne 0) { throw "Command failed; preserve state" }
& $offline --version
if ($LASTEXITCODE -ne 0) { throw "Command failed; preserve state" }
& $offline catalog
if ($LASTEXITCODE -ne 0) { throw "Command failed; preserve state" }
```

Stop if any command returns a nonzero exit code. The standalone SDK uses four
pinned wheels; the full portal companion uses seven wheels plus platform dependencies.

## Try a complete historical example

```powershell
$workspace = Join-Path (Get-Location) "fixture-workspace"
$raw = & $offline demo --workspace $workspace
if ($LASTEXITCODE -ne 0) { throw "Demo failed; preserve state" }
$demo = $raw | ConvertFrom-Json
$demo
$project = $demo.project_id
& $offline projects --workspace $workspace
if ($LASTEXITCODE -ne 0) { throw "Command failed; preserve state" }
$raw = & $offline runs --workspace $workspace --project $project
if ($LASTEXITCODE -ne 0) { throw "Run list failed" }
$runs = $raw | ConvertFrom-Json
$runs
& $offline report --workspace $workspace --project $project --run $runs[0].run_id
if ($LASTEXITCODE -ne 0) { throw "Command failed; preserve state" }
```

The demo requires a new workspace and imports four independently pinned historical
fixture reports. Reopening the workspace with another invocation reads the same
records. Use `report` to view a canonical report, `export` to obtain a local-only
envelope. A successful CLI exit means the file operation succeeded, not that
the fixture verdict is PASS. Report/export emit exact JSON bytes without a
newline; use Python binary stdout capture if retaining exact bytes on Windows
PowerShell 5.1, which may transcode redirection.

The four fixture outcomes teach the difference between protection, a demonstrated
synthetic violation, conflicting evidence and resource quarantine. They all
retain `security_verdict: null` and `native_execution_authorized: false`.
Do not edit fixture pins to make an untrusted report pass verification.

## Explain a stored report in plain language

```powershell
& $offline explain --workspace $workspace --project $project --run $runs[0].run_id
if ($LASTEXITCODE -ne 0) { throw "Command failed; preserve state" }
& $offline explain --workspace $workspace --project $project --run $runs[0].run_id --format json
if ($LASTEXITCODE -ne 0) { throw "Command failed; preserve state" }
```

The explanation is regenerated from the exact verified fixture and source report.
It displays expected behavior, admitted facts linked to evidence IDs, logical
component, suspected (not asserted) cause, remediation, scope and limitations.
The original report bytes are unchanged. Conflicting observations remain
conflicting; quarantine does not erase a demonstrated synthetic failure.

## What comes next

For optional authenticated synthetic fixture transfer, follow [Verified fixture transfer](VERIFIED_FIXTURE_SYNC.md). Actual native workflow qualification, developer observer/state-adapter integration and authentic native report ingestion remain open. The SDK has no native run command. The full lifecycle companion also exposes these offline commands via `atlas-dev offline`. See [CLI reference](CLI_REFERENCE.md).
