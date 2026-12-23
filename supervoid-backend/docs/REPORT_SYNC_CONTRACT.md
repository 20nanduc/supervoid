# L3.4 — Synthetic report synchronization foundation (v0.1.3 source)
## Compatibility and boundary
The qualified L2 packet is OFFLINE_SYNC_SIMULATION and its local fixture export is
LOCAL_FIXTURE_EXPORT_ONLY. Neither can be reclassified as a genuine remote result.
L3.4 introduces a separate final-summary protocol SYNTHETIC_REPORT_SYNC_V1,
not wire-compatible with the frozen L2 client. The SDK remains unchanged.
No converter, native execution, upload of raw reports/evidence, enrollment issuance,
real network client, real remote acknowledgement or production publication is included.
The L3.2 human API and L3.3 package registry are unchanged independent surfaces.
The new report ASGI app is locked by default and only explicit complete host
composition binds machine access, human access and repository. No system config
enables it and no live server is supplied.

## Wire protocol
POST /api/v1/sync/reports — exact canonical ASCII JSON bytes (sorted keys,
compact separators), Content-Type application/json, no content encoding except
identity, no query, 8192 bytes max. One final summary per run.
Exact fields:
- schema_version integer 1; mode SYNTHETIC_REPORT_SYNC_V1; sequence integer 1,
  final true; project_id/run_id canonical UUIDv4.
- config_sha256, scope_sha256, report_sha256, lifecycle_sha256, sdk_sha256:
  64 lowercase hex; sdk_sha256 matches qualified L1 HF01 archive.
- execution complete or incomplete; recovery verified or quarantined
  respectively; fixture_verdict PASS/FAIL/INCONCLUSIVE.
- security_verdict null; execution_authorized false; publication not-published.
No raw prompts, logs, evidence, free text, credentials, organization, role, or
authority assertions. Source hashes are claims from a synthetic sender and not
independently verified without the original evidence; mode and receipt
provenance unverified-fixture-reference make this explicit.
201 after successful transactional insertion; 200 exact repeat; 409 different
bytes for same org/project/run; 404 unauthorized scope/project; 401 invalid
credential; 400 malformed/canonical/field refusal; 413 excessive size; 415
unsupported content type or encoding; 503 unavailable dependency.

Receipt contains mode/version, project/run, summary_sha256 (computed exact bytes),
report_sha256 (sender reference), synthetic-summary-stored, not-published,
null verdict, false execution authority, unverified-fixture-reference. Deterministic
for exact summary; not signed and not compatible with L2 simulated acknowledgement.
No claim to independently validate evidence or attest real security result.

GET /api/v1/projects/{project_id}/reports/{run_id} — existing verified human
projects:read token required, membership and org join inside repository read;
nonmember and missing both 404. Returns exact typed summary plus receipt.
No cross-project listing, report deletion, ingestion by human token, download
credential reuse or remote actions. Public health only describes locked/synthetic.

## Machine admission
Separate AtlasMachine HTTP authorization scheme: externally provisioned
canonical UUIDv4 credential ID + period + random 256-bit hex secret.
No issuance here; test secret is synthetic. Trusted directory resolves immutable
MachineGrant each request; grant includes organization/project/enrollment, generation,
config/scope and SDK pin, SHA-256 of random secret, validity interval, enabled bit.
Credential uses a distinct scheme from human Bearer and registry Basic. Never
accept office credentials, user passwords or embed token in command/log/source.
Double lookup before admission (including after body receipt), no cache. Revocation
is at admission, not transactional with directory or in-flight commit. Future
production requires cryptographic random issuance, HTTPS, scoped access and
persistent atomic grant management, authenticated and durable receipts, transport
timeouts, rate limits and concurrency qualification.
Credential rotation does not alter exact summary identity or stored receipt.
Audit records original enrollment, credential ID and generation; no secret.
Grant authority is trusted, not independently derived from claimed fields.

## Storage
Reports repository contract requires transaction-scoped project and tenant check,
atomic report+audit and exact retry detection. Test-only SQLite repository
reuses L3.1 project fixture DB, with foreign keys and deterministic connection close.
A report row plus audit row must be present before read. Corrupt stored bytes
refuse; privileged DB rewrite with recomputed hash is not protected. Read membership
is in the same query, not only checked on route. Schema proposal migration 0003
is source only: no PostgreSQL adapter or actual database execution in L3.4.
The test adapter is outside runtime package and cannot be used as production.
No power-loss, network, rate/timeout or simultaneous revocation/commit proof.
Async intake calls synchronous trusted repository; production worker design pending.

## Traceability
Owner L3.3 receipt reported 67/67 and verified source promotion 22/22.
67 regression tests and 25 synthetic report tests; five frozen wheels and five
predecessor archives checked before/after; default app contains no native execution.
OWASP API1:2023 object-level authorization informs project/run access tests:
https://api-security.owasp.org/editions/2023/en/0xa1-broken-object-level-authorization/
All prior holds unchanged: P05B2B, RT-P02-001, P05C/P06; no actual target/production
qualification, actual security verdict, local machine environment testing or deployment.
