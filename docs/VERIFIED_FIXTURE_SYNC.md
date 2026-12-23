# Transfer a verified synthetic fixture

This optional workflow transfers historical fixture evidence to a local portal.
The 0.2.0 bundled demo currently fails its schema pin check. Wait for a
qualified correction before using the demo-based transfer route.
It does not ingest evidence from your agent. Complete the
[portable runtime setup](PORTABLE_RUNTIME.md) first, then create a portal
project. Retain the server-issued project ID and the instance port.

Create and inspect a local fixture workspace using the
[external developer guide](SUPERVOID_ONBOARDING.md#5-review-a-local-example).
The local project ID and portal project ID are different. Select the intended
run from the local run list.

## Transfer

Use the same PowerShell session as the local walkthrough or set the variables
to the corresponding existing workspace and IDs. Verify the portal address
and project before entering a token.

```powershell
$portalPort = [int](Read-Host "Instance portal port")
$server = Read-Host "Portal project ID"
$run = Read-Host "Local run ID"
& $offline explain --workspace $workspace --project $project --run $run
if ($LASTEXITCODE -ne 0) { throw "Explanation failed" }
& $offline sync-fixture --workspace $workspace --project $project --run $run --portal-project $server --portal-port $portalPort
if ($LASTEXITCODE -ne 0) { throw "Transfer refused; inspect history before retrying" }
```

Enter the current portal token at the private interactive prompt. Keep it out
of chat, scripts and shell history. In Reports, open Verified fixture evidence
and compare the run ID and report SHA-256 with the local explanation.

An uncertain transfer should be checked in report history before retrying.
A verified fixture proves consistency with the pinned synthetic record.
It does not establish an actual application security verdict. Stop the portal
with the same instance and port when finished, preserving its volume.
