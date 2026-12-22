> **Historical 0.1.12 and earlier record.** For the current candidate see [Phase 1 synchronization qualification](PHASE1_SYNC_QUALIFICATION.md). Do not apply the historical commands to existing installations.

> **0.1.12 supersedes the historical commands below.** The ZIP path, version, and `8766 free` instruction in this document refer to earlier candidates; use `ORIGIN_QUALIFICATION.md` for the current candidate. Preserve the original and 0.1.11 instances.

# Phase 1 bootstrap owner acceptance

This is an isolated development candidate, not release or upgrade. The companion version is 0.1.11; the portal source is based on Fix08. Read [portable runtime](PORTABLE_RUNTIME.md) and [integrated acceptance](INTEGRATED_ACCEPTANCE.md) before proceeding. The latter is historical 0.1.9 guidance; replace paths with the fresh paths below. No native assessment is authorized.

## A. Verify archive, build and pack (no service start)

In a PowerShell terminal outside the existing repository, change the ZIP path if necessary. Replace the digest with the separate audit's exact SHA256. Stop at any error. This step needs approved third-party dependency acquisition, installed Python 3.12 and Node 22.22.0. Do not upgrade or modify either existing environment.

```powershell
& {
  $ErrorActionPreference = "Stop"
  $zip = "D:\ADK-Cleanup-Work\WP-FINAL\ATLAS_ENGINE_Phase1_Bootstrap_0.1.10_Candidate.zip"
  $pin = "REPLACE_WITH_AUDITED_SHA256"
  $root = "D:\ATLAS-Phase1-Bootstrap"
  $work = "D:\ATLAS-Phase1-Bootstrap-Work"
  if ($pin -notmatch '^[0-9a-f]{64}$' -or
      (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash -ne $pin) {
    throw "Archive integrity failed"
  }
  if ((Test-Path -LiteralPath $root) -or (Test-Path -LiteralPath $work)) {
    throw "Use new destinations"
  }
  function Invoke-Checked($exe, [string[]]$arguments) {
    & $exe @arguments
    if ($LASTEXITCODE -ne 0) { throw "Operation failed; preserve state: $exe" }
  }
  Expand-Archive -LiteralPath $zip -DestinationPath $root
  Invoke-Checked "py" @("-3.12","-I","-B","$root\source\tools\verify_delivery.py",$zip,"--expected",$pin)
  Invoke-Checked "py" @("-3.12","-m","venv","$work\builder")
  $python = "$work\builder\Scripts\python.exe"
  $atlas = "$work\builder\Scripts\atlas-dev.exe"
  Invoke-Checked $python @("-m","pip","--isolated","install","--only-binary=:all:","-r","$root\source\atlas-engine-platform\requirements.txt")
  Invoke-Checked $python @("-m","pip","--isolated","install","--no-index","--no-deps","--find-links","$root\wheelhouse","--require-hashes","-r","$root\full-requirements.txt")
  Invoke-Checked $python @("-m","pip","check")
  Invoke-Checked $atlas @("--version")
  Invoke-Checked $python @("-I","-B","-m","unittest","discover","-s","$root\source\packages\atlas-engine-dev\tests","-v")
  Invoke-Checked $python @("-I","-B","$root\source\tools\verify_documentation.py")
  Invoke-Checked $python @("-I","-B","$root\source\tools\build_local.py","--output","$work\build","--wheels",$root,"--node","C:\Program Files\nodejs\node.exe","--npm-cli","C:\Program Files\nodejs\node_modules\npm\bin\npm-cli.js")
  Invoke-Checked $atlas @("pack-runtime","--build-context","$work\build","--output","$work\ATLAS-Runtime-Context.zip")
  Write-Host "BUILDER BUNDLE COMPLETE; NO SERVICE START"
}
```

Return only the non-secret test and bundle SHA256 output for review. Do not run init yet. The build itself does not start a listener.

## B. Independent deployment (next gate after A passes)

**P1.02-A isolation amendment:** The old 8766-only preflight is historical. Do not use it to start the qualification environment. Use `--instance phase1-qualification --portal-port 18766` for every qualification lifecycle invocation, after verifying port/project/state/image availability. Preserve the existing portal and Docker volumes. A verified new 0.1.11 runtime bundle must be rebuilt; the previous 0.1.10 bundle is source-stale and MUST NOT be paired with the upgraded package for deployment.

Prepare a separate fresh Python environment and approved dependency installation, then install the exact seven wheels using full-requirements.txt as in A. Use the independently retained bundle digest with atlas-dev verify-runtime, then init --runtime-bundle, only once the existing runtime boundary is checked: Windows ACLs, Docker endpoint/linux-amd64, pinned database image already present, port 8766 free and no integrated project/volume/network/private state. Existing R5 and any existing integrated state must be preserved. An existing initialized candidate requires separate review, not a reset. Follow the [integrated acceptance](INTEGRATED_ACCEPTANCE.md) checks for Docker image tests, migration, browser, login, real PostgreSQL, synthetic transfer and restart persistence. These steps do not qualify native assessment.
