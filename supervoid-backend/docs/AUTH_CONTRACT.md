# WP06-L3.2 — Human access authentication and authorization candidate
Predecessor L3.1 source and owner 17/17 core receipt; backend workspace initialized
with 14/14 source files and Python 3.12.10. Backend dependency installation
not confirmed. L3.2 is source work, not an approved deployment.

## Design choice
Use an approved external OAuth 2.0 / OpenID Connect identity provider (IdP),
rather than invent passwords, token signing, password recovery or session
security. IdP selection, client registration, authorization code plus PKCE,
account provisioning, MFA, browser session/token storage, login/logout and
TLS deployment are NOT implemented or qualified. The backend acts only as
the resource server. This is a deliberately narrow RFC 9068-style profile,
not a claim of complete RFC conformance: only RS256 / typ at+jwt, single
configured audience string, one portal client, configured issuer and kid
from an explicitly approved RSA public key set (2048–4096 bits, max 8).
No automatic discovery/JWKS fetch or request-controlled key URLs.
Require exact integer iat, nbf, exp, max lifetime 300s, current valid time
(PyJWT, zero leeway), nonempty subject, client_id, jti and scopes.
Strict JSON duplicate rejection and bounded compact encoding.
No token issuance, private keys or credentials in runtime, package or logs.
Synthetic private RSA keys exist only in test process memory.

Human access grants scoped to projects:read and projects:write (write
requires read). Other audiences/client IDs/token types/scopes must fail.
The approved IdP must ensure human access tokens for this client and mapping
are not issued by machine/client-credentials grants; this is not inferred
merely from the presence of a JWT subject. Package and machine credentials
require separate later profiles. Bearer token replay until expiry or
revocation is a residual risk; not proof-of-possession. Strict clock and key
rotation/retirement, token revocation and incident recovery policy require
deployment qualification.

## Authorization
Per-request server-owned identity mapping by exact (issuer, subject).
One active organization/user binding per subject in this slice. Human
principal UUIDv4 IDs and effective developer/reader role come from mapping,
never incoming claims. Unknown/inactive/revoked token denies, directory
outage fails closed. Developer + write scope can create; reader and/or
read-only scope may not create. Both must have existing project membership
to read an existing project. Foreign/not-found remain indistinguishable.
No self-signup, service account issuance, membership management, role
administration or tenant switching routes included. Provisioning authority
and integrations remain separate work. Revocation lookup is per request;
transactions started before revocation are not retroactively canceled.
No assertion of real tenant isolation until PostgreSQL and auth deployment.

## Wiring
Original module-level FastAPI app remains locked (503). No environment
variable or request header activates it. Explicit internal build_app(access,
project_service) composition supports in-process tests and future reviewed
deployment. No deployed composition config, server start or migration
runner. HTTP 401 generic Bearer challenge for invalid/unbound/revoked token;
403 valid identity lacking permission; 503 directory unavailable.
Project APIs unchanged except updated response declarations. OpenAPI snapshot
describes locked application shape, not an operational login flow.
PostgresIdentityDirectory and revision 0002 source only, no service, DB URL,
automatic migration or credential input. No real user/org/session table
yet; controlled identity mapping and token revocation are read paths only.
No destructive downgrade.

## Qualification
17 core + 12 HTTP regression + 16 real-signature synthetic access tests.
In-process FastAPI HTTP using SQLite project fixture and in-memory directory.
Real signature validation using installed PyJWT and cryptography; no IdP
network call. PostgreSQL, sqlalchemy, alembic and psycopg unavailable in
author workspace. No installation. Dependency ranges are not release locks.
HTTPX TestClient deprecation warning observed; compatibility/locking pending.
Actual IdP integration, auth provisioning, credential policies, PostgreSQL
migration/concurrency, deployment and limits require approved environment.
No native or assessment calls. L1/L2/L3.1 archives and five frozen wheels
read-only verification before/after. P05B2B HOLD; RT-P02-001 OPEN;
independent P03, authentic B3 and P05C/P06 OPEN.

References consulted: RFC 9068 (https://www.rfc-editor.org/rfc/rfc9068.html),
RFC 8725 (https://www.rfc-editor.org/rfc/rfc8725.html).
