# WP06-L3.5 — Human portal foundation (v0.1.4 source candidate)

## Purpose and composition
One human-facing ASGI candidate (portal_api:app) composes the prior human project
API and new report read routes/portal read-only metadata. Default app locked;
explicit trusted host must bind HumanAccess, Projects, Reports and Portal.
No browser sessions, real IdP or public docs server, live network, report ingestion,
machine enrollment, package serving, remote execution or production activation.
L3.3 registry and L3.4 machine ingestion remain separate source applications,
not mounted into this human API. Existing source applications and legacy project
OpenAPI remain unchanged. Human project routes retain existing v0.1 contract;
legacy /health/live reflects that sub-application, not the full portal status.

## Frontend contracts
The exact generated contract lives at contracts/portal-openapi-v1.json.
All /api/v1 routes require existing human Bearer authentication (projects:read
for the new read routes; projects:write for existing project creation).
Responses use explicit DTOs and no-store. Strict query allowlist for new paths.
GET /api/v1/portal/status: explicit readiness/holds (synthetic only).
GET /api/v1/portal/packages: frozen metadata catalogue (no download authority).
GET /api/v1/portal/knowledge: pinned objective metadata projection only.
GET /api/v1/portal/docs: five revision-1 guide entries.
GET /api/v1/portal/docs/{slug}: plain structured paragraphs, no file path or
arbitrary URL access. Actual download/install guide awaits release.
GET /api/v1/projects/{project_id}/dashboard: project metadata and fixture counts.
GET /api/v1/projects/{project_id}/reports: bounded history, optional limit 1..100
(default 25), after UUIDv4, fixture_verdict PASS/FAIL/INCONCLUSIVE.
GET /api/v1/projects/{project_id}/reports/{run_id}: L3.4 summary and receipt.
Existing project create/list/get are composed without modification.
Fixture history is UUID lexicographic ascending, not recency; no trusted
timestamp exists for these synthetic records. Cursor is exclusive, page limit
bounded; live mutation may affect subsequent pages (no snapshot pagination claim).

## Data trust and authorization
Trusted host repository protocol must return project, authorized membership and
all matching report rows in one read transaction with max 1001 rows. Reject
more than 1000 records, not silently truncate aggregate counts; future durable
indexed aggregate/read models remain pending. Every returned row is checked
against exact stored bytes/hash, project/run correlation and strict report schema.
Missing audit rows refuse projection. Test-only SQLite adapter joins same project
DB within transaction; project/report detail uses existing scoped repo contract.
No production PostgreSQL read model is supplied. Repository and host are trusted;
malicious DB edits with recomputed hashes or arbitrary host code are not excluded.
Human token credentials, machine and package credential types remain separate.
Project member can view only authorized project data; missing/nonmember returns
same 404. Static metadata is visible to authorized portal readers (not evidence
of entitlement to any release). Query duplicates/unknowns refuse.
Authorization and directory revocation remain admission-time checks; no live
concurrency or timing/throughput qualification.

## Truthful display
Counts describe accepted fixture summaries. Actual security verdict, finding
count and assessment coverage are null, never zero or PASS. Coverage status
not-assessed. No risk score, actual findings, security trend, or unsupported
claims. Metadata inventory checked against five pinned frozen wheel names and
digests, unpublished with no URL or installation authority. Knowledge display
one pinned objective from ADV descriptor; independently rechecks descriptor
projection/digest from wheel bytes, does not import engine or recompute SKE graph.
No broad MITRE coverage/applicability or official support. Guides are private
static source content, not live install instructions or arbitrary user markdown.
Frontend must preserve these distinctions and show unavailable states.

## Qualification
92 prior tests + 24 portal tests, explicit schema comparison, static package
and knowledge byte projection verification, five frozen wheels and six prior
archives checked before/after. Owner L3.4 receipt 92/92 and source promotion
28/28 reported. No new package installation, network listener, actual SDK sync,
pip download, native assessment, OS containment test or database migration.
Owner acceptance and source promotion remain separate. P05B2B HOLD,
RT-P02-001 OPEN, P05C/P06 OPEN. Production IdP, PostgreSQL, persistent registry,
machine issuance, actual evidence qualification, live SDK synchronization,
HTTPS, full package distribution and environment qualification remain pending.
