# Verified synthetic fixture transfer

Only use this with the integrated 0.1.9 portal after successful [isolated owner build and initialization](INTEGRATED_ACCEPTANCE.md). Never use the old R5 portal. The SQLite loopback lab has exercised the protocol; real PostgreSQL deployment and persistence remain acceptance gates.

## Transfer a historical run

1. Open the integrated portal before running atlas-dev login. Keep the displayed four-minute token private; sign in with it and create/select a project. Copy the server-issued project UUID from Agent integration. It is not the local SDK project ID.
2. In your separate SDK environment create a new fixture workspace using [Offline quickstart](OFFLINE_QUICKSTART.md), then list its runs and choose the run to review. In the example below, $offline, $workspace, $project and $runs are the variables defined there.
3. Supply the actual server UUID and local run ID. Run in an interactive private terminal. Do not place a credential in a command, variable, file or URL. Enter the still-valid displayed login token at the non-echoing enrollment prompt; if expired, issue a new login and sign in again (old browser session will be revoked).

```powershell
$portalPort = Read-Host "Selected portal port"
$server = Read-Host "Portal project UUID"
$run = $runs[0].run_id
& $offline explain --workspace $workspace --project $project --run $run
if ($LASTEXITCODE -ne 0) { throw "Explanation failed" }
& $offline sync-fixture --workspace $workspace --project $project --run $run --portal-project $server --portal-port $portalPort
if ($LASTEXITCODE -ne 0) { throw "Transfer refused; preserve state" }
```

The CLI verifies the local report, builds a bounded exact packet and uses the explicitly selected loopback port on 127.0.0.1. It obtains a five-minute machine grant scoped to the portal project, local project, run and exact packet digest; it does not expose or persist the machine secret. The successful receipt includes the run, packet SHA-256, report SHA-256, and disposition verified-synthetic-fixture-stored.

4. On Reports, select Verified fixture evidence and open the matching run. Compare scope, result, observed facts, recovery and Report SHA256 from explain (the exact report-byte hash, not the report_digest field). Historical summary references are separate and do not verify evidence. Retry an identical transfer manually only after inspecting a failed operation; an exact valid retry is idempotent. Do not change pins to force acceptance.
5. Verify persisted readback after controlled restart as part of owner acceptance. Clear clipboard and token display when finished. Logout and stop without deleting the database volume.

The server recomputes the synthetic packet and report. Digest integrity is not origin authenticity; no actual target evidence, real application vulnerability claim, production sync or publication is authorized. A fixture FAIL or PASS is only a synthetic result.

The port is mandatory. Verify the intended portal and server-issued project ID before entering its token. Only IPv4 loopback is supported. A port is a routing choice, not proof of server identity.
