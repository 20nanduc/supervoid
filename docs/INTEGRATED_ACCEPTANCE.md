# Integrated owner acceptance — 0.1.9 / Fix 08

**HOLD.** This is an isolated qualification procedure, not upgrade or release approval. Do not overwrite D:/ADK, import R5 data or reuse an existing initialized 0.1.9 platform. If any step fails, stop and preserve state; do not weaken guards or delete containers, volumes, receipts or secrets.

Prerequisites: Windows with Python 3.12, Node 22.22.0, Docker Desktop Linux amd64 (desktop-linux context), PowerShell, approved dependency sources and sufficient disk space. The four SDK wheels are hash-locked; the full platform dependency lock is version-pinned, not fully offline or hash-locked. The Docker build uses the pinned Python base image and PyPI for platform dependencies; npm ci uses the supplied lockfile and configured registry. Obtain approval for those downloads before proceeding.

## Verify and extract

In a private PowerShell outside both repositories, set the ZIP location and replace the expected hash with the SHA-256 in the separate audit for **this exact Fix 08 archive**, not the Fix 07 hash or a digest you computed yourself. The example assumes fresh destinations.

```powershell
$ErrorActionPreference = "Stop"
$zip = "D:\Downloads\ATLAS_ENGINE_WP_FINAL_Qualification_0.1.9_Fix08_Candidate.zip"
$expected = "REPLACE_WITH_AUDITED_SHA256"
$root = "D:\ATLAS-Fix08"
$work = "D:\ATLAS-Fix08-Work"
if ($expected -notmatch '^[0-9a-f]{64}$' -or
    (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash -ne $expected) {
    throw "Archive integrity failed"
}
if ((Test-Path $root) -or (Test-Path $work)) { throw "Use new destinations" }
Expand-Archive -LiteralPath $zip -DestinationPath $root
py -3.12 -I -B "$root\source\tools\verify_delivery.py" $zip --expected $expected
if ($LASTEXITCODE -ne 0) { throw "Delivery verification failed" }
```

## Prepare and build

Stop the older portal with its own installed CLI (old path and version), if running. Retain both old database volumes and private state. Verify port 8766 is free. Do not initialize if the new integrated project, volume, network or private directory already has state; obtain a targeted recovery review.

```powershell
function Invoke-Checked($exe, [string[]]$arguments) {
    & $exe @arguments
    if ($LASTEXITCODE -ne 0) { throw "Command failed; preserve state: $exe" }
}
if (Get-NetTCPConnection -LocalPort 8766 -State Listen -ErrorAction SilentlyContinue) {
    throw "Port 8766 is occupied"
}
Invoke-Checked "py" @("-3.12","-m","venv","$work\venv")
$python = "$work\venv\Scripts\python.exe"
$atlas = "$work\venv\Scripts\atlas-dev.exe"
$offline = "$work\venv\Scripts\atlas-offline.exe"
Invoke-Checked $python @("-m","pip","--isolated","install","--only-binary=:all:","-r","$root\source\atlas-engine-platform\requirements.txt")
$wheels = @(Get-ChildItem -LiteralPath "$root\wheelhouse" -Filter "*.whl" -File | ForEach-Object FullName)
if ($wheels.Count -ne 7) { throw "Wheel inventory mismatch" }
Invoke-Checked $python (@("-m","pip","--isolated","install","--no-index","--no-deps") + $wheels)
Invoke-Checked $python @("-m","pip","check")
Invoke-Checked $atlas @("--version")
Invoke-Checked $atlas @("versions")
Invoke-Checked $python @("-I","-B","$root\source\tools\verify_documentation.py")
Invoke-Checked $python @("-I","-B","$root\source\tools\build_local.py","--output","$work\build","--wheels",$root,"--node","C:\Program Files\nodejs\node.exe","--npm-cli","C:\Program Files\nodejs\node_modules\npm\bin\npm-cli.js")
```

The documentation checker uses Node from PATH; use the intended Node installation. The canonical build requires all 116 backend and 52 frontend tests, TypeScript compilation and Vite production build. If the build fails, retain its output and do not run init.

## Initialize and sign in

The pinned PostgreSQL image must already be present: the CLI uses --pull never for database startup. After approval, obtain the exact template digest with Docker, not an unpinned tag. The Python base image is acquired by the Docker build.

```powershell
Invoke-Checked "docker" @("--context","desktop-linux","info","--format","{{.OSType}}/{{.Architecture}}")
# Confirm Linux/x86_64 (amd64); stop on unexpected platform.
Invoke-Checked "docker" @("--context","desktop-linux","pull","--platform","linux/amd64","docker.io/library/postgres@sha256:d37cf83f425854e3332fe14def56d7f1562ee512fe7b7888b9754e3b62d32a85")
Invoke-Checked $atlas @("init","--build-context","$work\build")
Invoke-Checked $atlas @("start")
Invoke-Checked $atlas @("status")
Invoke-Checked $atlas @("open")
Invoke-Checked $atlas @("login")
```

Initialization creates project atlas-engine-integrated-local, volume atlas-engine-integrated-local_data, image atlas-engine-local:fix06-0.1.9 and protected %LOCALAPPDATA%/ATLAS-ENGINE-INTEGRATED-V1. Identity is created during init. The CLI verifies build, image and database cluster identity. The portal binds only 127.0.0.1:8766; the database does not publish a host port.

Login prints a four-minute token (no clipboard write). Copy only the token to the already open form. Keep it private. Normal refresh preserves the browser session for up to eight hours; issuing another login invalidates the previous session; logout or portal restart clears it. If you need a new token, sign in again. See [CLI reference](CLI_REFERENCE.md).

## Verified fixture and persistence acceptance

Use [Verified fixture transfer](VERIFIED_FIXTURE_SYNC.md) to create a fresh fixture workspace, select an actual local run and use the separate server project UUID. Transfer one or more historical fixtures; compare local canonical report and explanation against Reports / Verified fixture evidence. Check duplicate retry (same packet and run, newly enrolled grant) does not create another report. No real application evidence is accepted.

Before stopping, record the server project ID, run IDs, report digests and the database system identifier, using only non-secret output. Inspect running container identity and volume creation metadata with the explicit desktop-linux context and project filter. Logout, stop, confirm no candidate listener/running project containers, start again (not init), open, login and compare the same records and database identity. Check the old project volumes remain preserved.

```powershell
Invoke-Checked $atlas @("logout")
Invoke-Checked $atlas @("stop")
# Verify candidate containers stopped and volume retained before restart.
Invoke-Checked $atlas @("start")
Invoke-Checked $atlas @("open")
Invoke-Checked $atlas @("login")
```

## Evidence to record for Fix 08

- Fresh Windows install and private ACLs; exact archive and build receipt; no old source/volume change.
- PostgreSQL migration 4/4 and real runtime privilege boundaries; database health, actual adapter upload/readback and persistence after restart.
- Production frontend build and real browser acceptance: welcome/project creation and switching, authentication refresh/revocation/restart, packages and knowledge explanations, all five documentation tabs, report detail, narrow layout, empty/loading/error states.
- Authenticated duplicate submission, cross-project/unauthorized/expired/revoked rejection in a disposable qualification lab; do not attempt against another user's project.
- Independent agent, real native LangGraph and LLM execution, containment, independent evidence authenticity and actual-report ingestion remain separate required gates; the fixed reference lab does not satisfy them.

Conclude with logout and stop; preserve all volumes. Do not publish or promote this candidate.
