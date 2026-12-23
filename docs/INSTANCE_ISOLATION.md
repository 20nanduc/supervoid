> **Historical 0.1.12 and earlier record.** For the current candidate see [Phase 1 synchronization qualification](PHASE1_SYNC_QUALIFICATION.md). Do not apply the historical commands to existing installations.

> **0.1.12 note:** The prior 0.1.11 instance has a fixed frontend-origin defect and cannot be upgraded in place by these commands. Use a fresh 0.1.12 bundle and instance; see [origin qualification](ORIGIN_QUALIFICATION.md).

# P1.02-A — Qualified contract for parallel local instances (0.1.11 candidate)

**Status: component-qualified, Windows/Docker live acceptance HOLD.** This is a release-candidate security correction, not permission to run an adversarial assessment or replace an installed portal. Preserve `D:\ADK` and its Docker containers and volumes. The private Python registry is outside MVP Phase 1.

## Why this correction exists

The 0.1.10 companion assumes a single fixed Docker Compose project, image tag, host port `127.0.0.1:8766`, ACL state directory, HTTP client target, Host/Origin gate and browser cookie name. It cannot safely deploy a second qualification instance alongside the existing portal. A mere Compose override, port edit, or `COMPOSE_PROJECT_NAME` change is insufficient and is not authorized.

## 0.1.11 instance contract

Run **every** lifecycle command with the same explicit global selector *before* the subcommand:

```powershell
$atlas = 'D:\ADK-Cleanup-Work\Phase1-Qualification-0.1.11\builder\Scripts\atlas-dev.exe'
$bundle = 'D:\ADK-Cleanup-Work\Phase1-Qualification-0.1.11\ATLAS-Runtime-Context.zip'
$pin = 'REPLACE_WITH_INDEPENDENTLY_APPROVED_NEW_BUNDLE_SHA256'
& $atlas --instance phase1-qualification --portal-port 18766 verify-runtime --runtime-bundle $bundle --runtime-sha256 $pin
# After the read-only owner preflight has passed and owner has approved creating NEW resources:
& $atlas --instance phase1-qualification --portal-port 18766 init --runtime-bundle $bundle --runtime-sha256 $pin
& $atlas --instance phase1-qualification --portal-port 18766 start
& $atlas --instance phase1-qualification --portal-port 18766 status
& $atlas --instance phase1-qualification --portal-port 18766 open
& $atlas --instance phase1-qualification --portal-port 18766 login
# At the end of the live qualification:
& $atlas --instance phase1-qualification --portal-port 18766 logout
& $atlas --instance phase1-qualification --portal-port 18766 stop
```

This is a **future qualification sequence**, not a command to execute before reviewing the owner-machine preflight. The previous `0.1.10` bundle is incompatible and must be replaced by a freshly built and independently pinned `0.1.11` bundle. `verify-runtime` never creates Docker resources; `init` does.

The instance identifier is validated before side effects and produces these separately named resources:

| Resource | Isolated candidate |
|---|---|
| Docker Compose project | `atlas-engine-phase1-qualification` |
| Image tag | `atlas-engine-local:instance-phase1-qualification-0.1.11` |
| Host portal | `127.0.0.1:18766` (container port 8766) |
| PostgreSQL volume | `atlas-engine-phase1-qualification_data` |
| Windows `%LOCALAPPDATA%` state | `ATLAS-ENGINE-INSTANCE-phase1-qualification` |
| Browser session cookie name | `atlas_local_session_18766` |
| Local HTTP token client | `127.0.0.1:18766` |

Instance identity and portal port must be repeated exactly on subsequent commands. A wrong instance, changed port, occupied port, prior image tag, unexpected project/network/volume, missing receipt, altered Compose file or unexpected database cluster must refuse. Only loopback host publication is supported. The existing fixed-port/default behavior remains unchanged for backward compatibility; **do not use default lifecycle commands when inspecting or administering the qualification instance.**

## Owner-machine acceptance gate

1. Verify new archive and wheel hashes against the separately supplied audit.
2. In a **new** Python 3.12 environment, install all seven approved version-locked wheels and execute `pip check` and installed CLI tests. Do not update the existing 0.1.10 environment.
3. Rebuild a new portable context using the pinned Node 22.22.0 toolchain. Verify receipt field `host_gate_mode=loopback-instance-v1` and independently record the resulting bundle SHA-256.
4. Inspect Docker Desktop Linux amd64, existing container names, image tags, volumes, networks, the new host port and ACL destinations *before* initialization. Record the old R5 PostgreSQL system identifier and its portal health; keep them unchanged.
5. Initialize **only** the new instance; record the new PostgreSQL system identifier and confirm it differs from R5. Verify separate Compose labels, loopback binding, dedicated volume, startup/restart persistence, browser login/logout, and cross-instance credential rejection.
6. Confirm old portal remains healthy and its database identifier, project records, credentials and Docker state are unchanged. Repeat after stopping only the new instance. No volume deletion or migration of the original deployment.
7. Collect exact command output and redact all tokens, cookies and secrets. If a gate fails, preserve both instances and return the failure evidence for correction; do not bypass restrictions or change Docker resources manually.

## Explicit limitations

- The component contract was tested with Python 3.13 on Linux and an in-process HTTP transport. The product's pinned release target is Python 3.12 on Windows. A full Windows/Docker migration, browser and PostgreSQL acceptance is required before qualifying P1.02.
- An independent agent, native authorized assessment, OS containment and native evidence remain unqualified and **execution_authorized remains false**.
- The 0.1.11 archive is a cumulative development candidate, not authorization to install over `D:\ADK`, publish packages, or delete/replace an existing volume.
