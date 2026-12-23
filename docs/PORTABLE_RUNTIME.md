# Portable local runtime

## Before you start

The portal is optional for local fixture review. GitHub provides source and
eight internal wheels. Portal initialization also needs a separately qualified
runtime context ZIP and its SHA-256 from the release owner through a trusted
channel. The checkout alone does not supply these artifacts.

Use Python 3.12 with the installed Supervoid CLI, Docker Desktop with Linux
amd64 containers, and access to the pinned base and PostgreSQL images and
platform Python dependencies. Initialization builds and tests an image locally.
This is not a fully offline installer. Do not use an unverified bundle or
calculate its hash as a substitute for an independently approved digest.

## Verify the delivered bundle

From the repository root, use the CLI in the installed environment. Replace
the example path with the actual delivered file.

```powershell
$cli = (Resolve-Path .\.venv\Scripts\supervoid.exe).Path
$runtime = Read-Host "Approved runtime ZIP path"
$pin = Read-Host "Approved SHA-256 from release owner"
& $cli verify-runtime --runtime-bundle $runtime --runtime-sha256 $pin
if ($LASTEXITCODE -ne 0) { throw "Runtime verification failed" }
```

Verification does not start services. Stop if the release owner cannot supply
a compatible bundle and approved digest. Do not reuse an old bundle solely
because it passed on a different release.

## Initialize a fresh instance

Choose an unused instance name and free loopback port. The examples use
`dev-review` and `18766`. Change both consistently if needed. Initialization
creates local state, a Docker image, a database volume and credentials.
Use a new name and port for each qualification instance.

```powershell
$instance = "dev-review"
$port = 18766
& $cli --instance $instance --portal-port $port init --runtime-bundle $runtime --runtime-sha256 $pin
if ($LASTEXITCODE -ne 0) { throw "Initialization refused; preserve state" }
& $cli --instance $instance --portal-port $port start
if ($LASTEXITCODE -ne 0) { throw "Start failed; preserve state" }
& $cli --instance $instance --portal-port $port status
if ($LASTEXITCODE -ne 0) { throw "Status failed" }
& $cli --instance $instance --portal-port $port open
if ($LASTEXITCODE -ne 0) { throw "Open failed" }
& $cli --instance $instance --portal-port $port login
if ($LASTEXITCODE -ne 0) { throw "Login failed" }
```

Enter the short-lived token privately in the browser. Never paste it into
chat or save it in a script. Use the same instance and port on every
invocation. The CLI does not persist shell variables or flags between sessions.

## Stop and resume

```powershell
& $cli --instance $instance --portal-port $port logout
if ($LASTEXITCODE -ne 0) { throw "Logout failed; inspect state" }
& $cli --instance $instance --portal-port $port stop
if ($LASTEXITCODE -ne 0) { throw "Stop failed; preserve state" }
```

Stop preserves the volume. To resume, use `start`, `status`, `open` and
`login` with the same flags. Do not delete a volume to recover a report.
For refusals, inspect the error, Docker availability, instance identity and
port. Preserve existing state.

## Release owner responsibilities

The release owner builds and qualifies the exact source and wheels using the
pinned environment and `tools/build_local.py`. Only after the build gate
passes should the owner run `supervoid pack-runtime --build-context BUILD
--output RUNTIME.zip` with a new output path outside the build context.
Deliver the bundle and its independently authenticated digest through the
approved channel. The bundle contains generated context and a receipt,
excluding credentials and database volumes. A digest proves integrity relative
to the supplied pin; it does not authenticate the publisher.
