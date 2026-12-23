# WP06-L3.1 — Backend project foundation
Scope: independent source increment after L2 Windows owner receipt
42/42 and 4/4 offline historical demonstrations on 2026-12-15.
L1/L2 are independently maintained; no change, import, or re-execution.
Actual target/security assessment, native invocation, containment, identity
and live distribution remain unauthorized and unqualified.

## API
- GET /health/live: process-code health only, mode L31_LOCKED; no DB check.
- POST /api/v1/projects: strict JSON {request_id, name, description?}.
  Canonical UUIDv4 request ID; server UUIDv4 project ID, normalized bounded
  name and description; 201 create, 200 identical retry, 409 changed
  request; request key scoped by organization plus human principal.
- GET /api/v1/projects: scope and membership filtered; limit 1..100;
  stable UUID ordering and keyset next_after. No search or chronological sort
  yet, and no globally visible project count.
- GET /api/v1/projects/{project_id}: absent and foreign both 404.
- Request rejection is generic, does not echo input. Project POST enforces
  16 KiB UTF-8 JSON, rejects duplicate keys, nonfinite values, invalid
  encodings and unapproved content type. No socket or gateway deadline
  qualification; no real server. Response no-store/nosniff.
- Output includes role (owner/viewer), setup_state not-enrolled; no
  assessment or publication claim. No creation of actual application identity
  or manifest until setup/enrollment. L1 UUID is not assumed equal to host
  UUID. Later explicit verified mapping required. No ingestion of simulated
  L2 grants or acknowledgements; no conversion to actual evidence.

## Data layer
SQLAlchemy Core PostgreSQL repository and Alembic revision supplied as
**unexecuted source**. Project table, scoped membership, project creation
audit. Scoped unique idempotency key and composite FK enforce association.
Atomic create/membership/audit, conflict check with existing membership,
no destructive downgrade. Target PostgreSQL default READ COMMITTED;
qualification must confirm concurrent retries, commit/rollback,
constraints/indexes, migration and schema parity and restart readback.
No engine construction, connection URL, automatic migration or server
startup is provided. No real user/org table yet; IDs will be referenced
through separately designed authenticated identity mapping in L3.2.
Audit is local DB event, not tamper-proof.

## Authorization
HumanPrincipal is an internal typed identity assertion, NOT authentication.
All project routes refuse by default (503); neither token nor supplied
user/org IDs can enable them. No headers accepted as identity, no auth
provider fallback, no enable flag; real authentication and project storage
dependency wiring remain absent. Only tests inject principals and a
temporary SQLite fixture via in-process FastAPI dependency overrides.
The fixture repository is test-only, not a deployment backend. In-process
authz tests prove service behavior only; real user/session/role/tenant and
PostgreSQL isolation tests remain mandatory.

## Testing / disposition
17 standard-library project tests with temporary SQLite, 12 FastAPI
in-process HTTP tests. Source compilation includes PostgreSQL adapter and
Alembic migration but cannot validate DB execution. Exact inventory,
L1/L2 archives and five original frozen wheel byte pins checked before/after.
No dependency installation. HTTP tests observed on author Python 3.12.16;
Starlette emitted a deprecation warning about HTTPX TestClient transport;
version compatibility must be pinned during environment qualification.
SQLAlchemy, Alembic, psycopg and a PostgreSQL server unavailable in this
author environment. No attempt to fetch dependencies. Separate qualification
of real migrations, PostgreSQL transaction/concurrency, authorization,
deployment and limits is required before production. OpenAPI snapshot
describes locked API shape and does not claim authentication implementation.

Next: L3.2 authentication/role and backend environment qualification design.
L3.3 private package distribution and scoped enrollment. L3.4–5 report
ingestion/documentation/dashboard APIs. L4 frontend implements Nova design
contract; L5 integration/approved deployment. Preserve all P05B2B,
RT-P02-001, independent P03/authentic B3 and P05C/P06 holds.
