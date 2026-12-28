# Assessment identity boundary: development candidate

## Project-scoped assessment listing

The optional assessment candidate supports ID-ordered pagination and checks
current membership for every page. Legacy repositories without a listing
method report the operation unavailable. The session-bound PostgreSQL
experiment includes a corresponding listing function and scripted transaction
checks. Its SQL and role grants require a disposable PostgreSQL run before
qualification. It is not installed by the production portal and creates no
assessment execution authority.

## Objective revision in the candidate catalog

The I01 knowledge record identifies `AE-OBJ-001` as revision 1 and refers to
`AE-EXP-001`. The catalog exposes a separate `v1` card using the same pinned
synthetic objective descriptor as the historical `candidate-v0.1.1` card.
The latter describes a candidate artifact version and remains a distinct key.
Existing assessments are never rewritten or silently aliased. The new card is
synthetic-only and grants no assessment creation or execution authority. Hash
pinning does not authenticate the source or replace independent review. The
assessment revision must match the card used by preflight.

## Current finding

The experimental PostgreSQL assessment repository accepts a `HumanPrincipal`
from its caller. The experimental definer function also accepts an actor UUID.
A shared database login cannot independently tell which end user made that
request: the disposable trial demonstrated that the same login could claim a
second project owner. A successful API token check protects the HTTP path, but
it does not give the database an independent identity proof if that shared
caller or its credentials are compromised.

The repository now requires an explicit `acknowledge_disposable_identity_risk`
flag to construct it. The separate candidate assessment API refuses to mount
the known direct repository even with that flag. These are **accident-prevention
checks**, not security boundaries: a wrapper or alternate implementation can
bypass the type check, and the flag cannot prove a database is disposable. No
production route or database grant is enabled by these changes. The disposable
qualification harness explicitly acknowledges the limitation and must continue
to record `principal_binding_qualified: false`.

## Design decision still open

A future solution must identify who has authority to attest a user, how an
assessment database operation is bound to that user, and which compromised
components it protects against. A shared service that holds every user's
credentials or can forge every user assertion remains a privileged component;
renaming its actor field, using a session variable, or making an assertion in
Python alone does not resolve that trust dependency.

A candidate to evaluate is independently authenticated PostgreSQL login
identities, with a tightly controlled mapping from a database session identity
to an application principal. PostgreSQL distinguishes `session_user` from
`current_user`, which can change during a security-definer function; superusers
can change session authorization. This possibility is not a selected production
architecture. It would require secure credential issuance and storage, strong
connection authentication, lifecycle and revocation, safe pooling, least
privilege, owner-controlled mappings, recovery and operational scaling. A
service that can obtain arbitrary user credentials still requires separate
protection. See the PostgreSQL documentation for [session identity](https://www.postgresql.org/docs/current/functions-info.html)
and [session authorization](https://www.postgresql.org/docs/current/sql-set-session-authorization.html).

An isolated research candidate in `packages/experimental/postgres_assessments`
now tests this idea with separate disposable database logins and an
administrator-owned login-to-principal map. It derives the actor from the
database session and passes that actor to the existing experimental function.
It is not used by the platform, and no browser-to-database credential broker or
production migration is supplied. Its narrow security assumption is that the
database login, mapping administrator, function owner and underlying database
authentication are trusted and isolated; a service holding all user passwords
or a privileged database administrator remains able to act as others. Role
creation, deletion, OID reuse, mapping lifecycle, rotation, leakage and pooled
connection reuse need explicit controls. A passing disposable trial is evidence
for its stated cases, not a qualification of these unsolved components.

The next disposable candidate composes a bearer-authenticated assessment API
with a session-bound repository. In one transaction, the repository checks
that the database session's mapped organization and user match the principal
from the API before invoking the create or scoped-read function. The session
mapping row stays locked during the operation. Its connection factory is an
injected trusted dependency; the disposable harness uses test credentials in
memory, not a deployable credential broker. The experiment must be tested on
real PostgreSQL before claiming the integrated checks work. Even a successful
trial does not protect against a compromised authentication service or factory
that deliberately selects another valid user's credentials and principal.

The disposable session repository rejects connections before issuing SQL if
they are closed, broken, in autocommit mode, or not in the idle transaction
state. Scripted connection tests exercise both reads and writes; the disposable
PostgreSQL harness also contains checks using actual connections, which must be
run before claiming database-level verification. These checks cannot prove that
a factory returned a fresh, exclusively owned connection or prevent another
actor from changing its state after inspection. Pool ownership, cleanup,
credentials, revocation, and production identity binding remain unresolved.
An unsuitable connection is a service failure rather than an invalid client
request. The unwired assessment API returns a generic 503 for that case; this
does not establish that other database failures are correctly classified.

## Qualification required before a persistence path is exposed

- Document the threat model, trusted components, identity issuer and precise
  security guarantee; decide how a browser-authenticated principal maps to a
  database operation without trusting a request-provided actor.
- Test a shared caller claiming another owner and a viewer claiming an owner;
  verify both are refused and no data is created or disclosed. Test role and
  membership revocation races, stale sessions, pool reuse and reconnects.
- Qualify project isolation, idempotent retries, objective eligibility, grants,
  migration from the real existing schema, backup and recovery on a disposable
  database and an appropriate release-like environment.
- Connect the qualified identity boundary to the project-scoped assessment
  service and portal only after its tests pass. Creation remains metadata only;
  a separate authorization and isolated runner are needed for target execution.

This finding and its resolution apply to any agent integration. They do not
change the security semantics of AE-OBJ-001 or qualify an external assessment.
# Browser transport candidate

The assessment API and loopback gate support an explicit test-only browser
transport setting. The gate rejects externally supplied internal session
headers and requires a same-origin request for browser writes. It translates a
valid browser cookie into the internal scheme, which the assessment API accepts
only when explicitly enabled. This must be composed behind the trusted gate;
the backend alone cannot distinguish an externally injected internal header.
Both settings remain disabled in the default runtime. The disposable repository
does not establish production database identity or grant execution authority.
The frontend assessment workspace can list and select drafts when explicitly
composed with this candidate API. It displays the matching reviewed objective
but cannot create an assessment or authorize execution. The default runtime
does not enable the candidate assessment service. Browser acceptance and the
locked-dependency production build remain separate qualification gates.
