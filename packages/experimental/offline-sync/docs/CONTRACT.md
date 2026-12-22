# WP06-L2 red-team design and acceptance

Basis: Master Plan Rev2.5 section 5, controlled Rev2.6 amendment, accepted
WP06-L1 HF01 Windows owner receipt 22/22 and four historical local-only results.
No change to prior native execution, evidence, recovery, or release gates.

## Interfaces and authority
- The L1 local Workspace remains canonical. Outbox takes an explicit verified
  L1 workspace, project ID and run ID and copies its exact canonical export.
  Report and lifecycle digests are preserved, not recalculated into new verdicts.
- A final packet is schema 1, mode OFFLINE_SYNC_SIMULATION, sequence 1,
  final=true, hash of exact canonical export, and the export object.
  256 KiB bound, strict canonical JSON (including duplicate keys), exact keys,
  typed IDs and digest cross-checks. No fragmented or live event data accepted.
- Simulated enrollment is separately scoped to L1 project UUID, configuration
  digest, L1 candidate archive digest, generation, and a bounded validity
  interval. It is a synthetic nonsecret reference, not authentication or an
  entitlement. Provision/rotate/revoke are test-double operations, not user APIs.
  Clock is a caller-supplied integer used only for simulation.
- Separate outbox and receiver SQLite ledgers. Each key is (project_id, run_id).
  Duplicate exact packets are idempotent; changed or tampered packets fail
  closed. Receiver commits before constructing a deterministic simulated receipt.
  Queue persists pending until confirmation of matching durable receiver row.
  Lost ack can be recovered on restart by explicit retry; no automatic retry,
  no native execution and no new assessment ID. Receiver on every accept checks
  exact source using L1's real validator; this is NOT a deployable remote verifier.
- Queue reads revalidate against L1 canonical export and digest; receipt is
  deterministic and not signed. Status reflects locally recorded simulated
  acknowledgement, not remotely authenticated or independently proven state.
  Revocation/expiry are checked on every simulated online accept/confirm.
- Connectivity separate from execution, fixture verdict, recovery and
  publication. Report URL always null. No real provider, HTTP client, endpoints,
  credentials, live backend, login, upload or native start is included.

## Verification
L1 full 22-method regression; new 20-method L2 suite exercises exact bytes,
offline restart, lost ack restart, idempotent retries, expiration/not-yet-valid,
revocation, rotation, project separation, human/distribution reference refusal,
version/sequence/completeness, malformed/tampered and resealed payloads, queue
tamper, receiver conflict, fake receipt, revocation after lost ack, schema
tamper, exclusive creation, ack tamper and all four historical outcomes.
Frozen five wheels, six archives including exact L1 HF01, and delivery
inventory checked before and after. Owner Windows qualification remains pending.

## Residual risk and next increment
Trusted host only: no defense against privileged filesystem/DB rewriting,
rollback or simultaneous malicious file substitution. Hashes are integrity
checks, not signatures. Local simulated receipt can be fabricated by a hostile
host; the project id and synthetic grant are not secrets. No actual socket
timeouts, concurrency/load or power-loss qualification; SQLite FULL synchronous
transactions with deterministic close are used, tested process restart by
reopening objects. No persistent retry scheduler, live events, retention,
or server-side publication. Source and queue writes are separate operations;
retry enqueue is explicit/idempotent. A partial demo directory on failure is
retained; never overwrite an existing directory. No strict end-to-end time
guarantee is claimed.

L3: separate FastAPI/PostgreSQL backend candidate (approved design direction)
with offline/inert tests, real human/machine/distribution credential separation,
authenticated project-scoped acceptance, durable idempotent transactions,
independent report validation and read authorization, revocation and controlled
private distribution. L3 must not rely on L1 host DB or simulated grant/receipt.
Design an explicit production protocol version; no promotion of simulated data.
Only authorized private deployment will exercise real network/identity/storage.
L4: separate frontend, L5: private package onboarding and end-to-end
qualification after appropriate authorization.

P05B2B HOLD; RT-P02-001 OPEN; independent P03, authentic B3, P05C/P06 OPEN.
No production release or actual-target verdict. No container/environment
qualification implied. No change to earlier frozen artifacts.
