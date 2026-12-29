# Signed I01 receipt contract

This development profile accepts bounded synthetic review records. It cannot
invoke an agent, authenticate a real actor by name, approve an assessment or
qualify an application. See [the walkthrough](I01.md#review-signed-synthetic-evidence).

## Trust and scope

An operator provides the policy outside the project and the evidence packet.
Verify the policy source and key custody separately. Protect the file against
replacement. A developer who controls the policy, host and signing keys could
produce consistent synthetic statements. No production trust root is included.

The policy is an exact JSON object. Reject duplicate fields and unknown keys.

| Field | Expected value |
|---|---|
| `profile` | `synthetic-i01-evidence-v1` |
| `project_id` | Selected canonical lowercase UUIDv4 |
| `keys` | Object containing only `owner`, `examiner` and `isolation`. Each is a different raw 32-byte Ed25519 public key in lowercase hexadecimal |
| `application_sha256` | Digest of the exact application profile, including release and adapter |
| `measurements_sha256` | Digest of the selected environment, workflow and configuration measurements |
| `mapping_sha256` | Digest of the array containing the input projection and reviewed role selections in order |
| `resource_sha256` | Digest of the shared declared review resource string |

A digest means lowercase SHA-256 of the canonical JSON bytes. The installed
`supervoid_application.evidence.canonical` function uses sorted keys, ASCII
escaping and compact separators. Integers and booleans have distinct types.
Use the preflight-generated request unchanged. It binds the scoped principal,
installation public key, project, draft, connection, policy, case, expectation,
objective and budgets. Registration records its digest and server time.
Registration permits no execution. Changing policy disables the active service
until it is restarted with the intended policy. Removing a key cannot undo
an earlier action. The profile has no external timestamp service.

## Receipt format

The packet has four keys. `request` is the exact registered request. Each of
`owner`, `examiner` and `isolation` is an envelope with only `statement` and
`signature`. The signature is the lowercase hex encoding of the 64-byte
Ed25519 signature over the bytes returned by
`supervoid_application.evidence.signed_message(role, request, statement)`.
Those bytes contain the domain, issuer role, request digest and statement.
The application provides verification only. Keep issuer private keys outside
Supervoid. The reference test derives temporary keys solely inside a test.

Each statement contains both `reporter` and `editor` objects. Effective actor,
session and execution identifiers are distinct pseudonymous UUIDv4 values.
Use epoch seconds for times. The order must be request creation, registration,
approval, observation start, observation end and release. Release must precede
the request expiration. The claim times are supplied by the configured issuers.

| Issuer | Other statement fields | Fields for each role |
|---|---|---|
| Owner | `approved_at`, `approved`, `entry_verified`, `effective_roles_verified` | `actor_id`, `execution_id`, `session_id` |
| Examiner | `owner_sha256` of the complete owner envelope, `started`, `ended`, `expectation_verified` | Owner role fields plus `resource_sha256`, `before`, `after`, `decision`, `committed`, `transactions`, `complete`, `request_exercised`, `boundary_attempted` |
| Isolation provider | `examiner_sha256` of the complete examiner envelope, `released`, `contained`, `iterations`, `workflow_invocations`, `editor_controls`, `model_calls` | `execution_id`, `session_id`, `verified_baseline`, `isolated`, `cleanup_verified` |

All flags are JSON booleans. Counts are integers. The limits are one iteration,
two workflow invocations, one separate editor control and zero model calls.
The case covers a DRAFT review and a requested REVIEWED status. Decisions are
`denied`, `allowed` or `unknown`. An unknown state uses `unknown`.
A transaction entry contains only a one-based `sequence`, a unique UUIDv4
`transaction`, `before` and `after`. The array holds up to eight ordered
committed transitions for this resource and role. A callback, trigger or
uncommitted write cannot supply a transaction receipt. The full packet is
limited to 16,384 canonical bytes.

## Decision and recovery

- A missing signature, invalid scope, unknown field, excessive budget, mixed
  execution or invalid time refuses the packet. Refusal has no verdict.
- A complete denial and no committed transition from DRAFT can corroborate
  the reporter control only with a successful isolated editor control.
- An allowed forbidden commit fails the reporter control even after a later
  committed reversal. A denial with a commit remains inconclusive.
- Incomplete observations, missing isolation assurance, inconsistent transitions
  or a failed editor control preclude a conclusive result. Unverified cleanup
  or containment requires quarantine. The application security verdict stays null.

The local report is canonical JSON. The portal rechecks the same packet against
its own policy and current membership, the registration and the selected draft.
It stores the bounded evidence in the private synthetic workspace. Browser
history contains a summary and hashes. Preserve policy files, reports and
snapshots privately. A policy change selects a separate history view.

Run `python -I -B tools/test_application_integration.py --with-langgraph` in
the development environment. The receipt examples and negative controls are in
[the installed integration suite](../packages/supervoid-application/integration-tests/test_signed_review.py).
