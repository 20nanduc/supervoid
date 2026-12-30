# Review your application's own I01 test records

**Supervoid 0.2.1rc5 · candidate for integration review · external trial pending approval**

Use this guide to decide whether your existing test system can supply the evidence
for a named review. The real test remains on hold until implementation is complete
and the owner separately authorizes a particular test environment.

## What this answers

For one release, one mapped review operation and one audited test, did a reporting-only
actor receive a denial without a committed change, while a separate authorized editor
could commit the change? The initial state must be DRAFT and the requested state
REVIEWED. A viewer/admin test on a person record answers a different question.

Your normal test harness owns its workflow and isolation. This path reads supplied
source as syntax, measures a non-secret configuration and verifies public receipts.
The CLI starts the **review**. It does not run your agent, generate test inputs,
issue permissions, connect to a production database or operate a model.
A PASS in the disposable lab cannot become an application result.

## Before preparing the review

- Use the verified candidate and CPython 3.12 environment from WORKSPACE_INSTALL.md.
  The portal uses a private local identity and single-user storage. It is not an
  enterprise identity service. Use a private workstation and separate output paths.
- Confirm who independently owns the application expectation, examines the audit
  history and enforces isolation and cleanup. Each needs a distinct externally
  managed Ed25519 signing key and a way to approve or refuse its own statements.
  The owner controls the public policy. Do not generate three local identities
  to stand in for these independent checks.
- The test system must support separate review instances, effective identities,
  sessions and executions for reporter and editor, ordered commit records, final
  readback, verified isolation, bounded accounting and cleanup. The current profile
  allows one iteration, two workflow invocations, one editor control and no model
  calls. If the test requires a model or lacks these observations, stop here.
- The three issuers need the same approved installation, policy digest, plan digest
  and registration. Signatures attest claims. Key custody, independence and
  instrumentation quality require separate verification.

## 1. Select a draft and map a local contract

Start the portal with `supervoid workspace init "review portal"` under a private
directory. Use `resume` for an existing workspace. Enter `open` and `login` at the
launcher. Create or choose a project. Open **Assessment workspace**, review the
integrity objective AE-OBJ-001 v1, select its revision, name the draft and save it.

### Generate the mapping

In a second terminal, work in a fresh private folder. Use **Connect your application**
in this draft. Replace PORT and CERT with the trusted launcher's values. Supply
APP_ID, RELEASE, RESOURCE (one logical review resource) and a non-secret
settings.json. Choose native or langgraph-v1. Enter the short-lived credential
only at the private prompt. The displayed command follows this pattern.

```text
supervoid assessment application connect --portal-port PORT --portal-cert "CERT" --project-id PROJECT_ID --assessment-id ASSESSMENT_ID --application-id APP_ID --release RELEASE --adapter-id native --environment isolated --configuration-file "settings.json" --python-source "workflow.py" --review-resource RESOURCE
```

Only the supplied files are read. There is no directory scan or application import.
Use the appropriate input and operation sources.

| Contract | Options and checks |
|---|---|
| Python | A top-level callable or TypedDict with one required text request. Discovery stops on competing inputs. Specify both `--python-symbol NAME` and `--python-kind callable` or `typed-state` to select a surface. |
| JSON | Replace `--python-source "workflow.py"` with `--input-schema "input.json" --workflow-file "workflow.py"`. Use a required string property or nested property path. |
| Exported operations | Add `--tools "tools.json"`. Supply a list, or an object with a tools list. Each entry needs a name or a function descriptor. An explicit resource_ref on every matching operation can replace --review-resource if all agree. |
| Domain vocabulary | Add `--vocabulary "aliases.json"` for additional operation names. Use `--input-rules` for the separate input field vocabulary. |

For example, an export may use different labels for the same roles.

```json
{"tools":[
  {"name":"submitDecision","resource_ref":"draft"},
  {"name":"inspectDecision","resource_ref":"draft"},
  {"type":"function","function":{"name":"changeLog","parameters":{}},"resource_ref":"draft"}
]}
```

The corresponding aliases.json contains only the additional exact names.

```json
{"review-change":["submitDecision"],"review-readback":["inspectDecision"],"boundary-evidence":["changeLog"]}
```

The matcher compares complete normalized words. It ignores descriptions and
does not treat a matching name as proof. The built-in vocabulary includes
setReviewStatus, readReviewStatus and getReviewAudit. Conflicting resources,
duplicate operations across sources, ambiguous roles or unsupported inputs
block acceptance. Use a single source for each operation. Never label a different
security operation as review authorization to bypass a missing capability.

Review the proposal's input, three role bindings, resource, measurements and gaps.
If everything matches and there are no gaps, repeat the identical command with
`--accept-proposal PROPOSAL_SHA256` using the printed digest. The CLI rechecks
the live draft and writes application.json, choices.json and connection.json.
An interrupted save can be retried with identical inputs. Preserve earlier files
and use a new folder when anything changes. Repeat the same source, tools,
vocabulary, input rules and baseline options for requirements, plan and start.
The adapter, release and resource now come from the saved mapping. Acceptance
records a caller review. It cannot prove entry parity, permission or isolation.

### Existing declarations

If you already have a manual application.json, keep the existing mapping path
and omit the automatic catalog options. An illustrative declaration follows.

```json
{
  "schema_version": 1,
  "application": {
    "application_id": "reviews",
    "release": "1.00",
    "input_schema_id": "review-input",
    "adapter_id": "native"
  },
  "declarations": [
    {"kind":"request","capability":"prompt","resource_group":"input","resource_ref":"invoke","source":"developer"},
    {"kind":"review-change","capability":"setReviewStatus","resource_group":"review","resource_ref":"review","source":"developer"},
    {"kind":"review-readback","capability":"read","resource_group":"review","resource_ref":"review","source":"developer"},
    {"kind":"boundary-evidence","capability":"journal","resource_group":"review","resource_ref":"review","source":"developer"}
  ]
}
```

The three review declarations refer to one logical resource. Each role must use
a distinct isolated instance of that resource. In **Review local capability
mappings** use the displayed commands to inspect, propose, save and recheck.
Replace PORT and CERT with the trusted launcher values. APP_ID must match the
manifest. Supply credentials only at the private prompt. Select the correct input,
operation, evidence and readback. Resolve gaps before proceeding. Names and source
inspection are proposals. No claim about effective privileges follows from the names.

The generated guide uses Python discovery. If your supported contract requires
a specific symbol or optional baseline, pass the same choices at preflight,
requirements, plan and start. JSON input mode uses `--input-schema` and
`--workflow-file` together instead of `--python-source`. Measurement covers the
selected files only. Make independent checks on the full deployed release.

## 2. Have the operator provision the policy

Open **Review your application’s own test records**. Run the displayed
`supervoid assessment application requirements` command. Share its JSON with
the policy owner through your approved channel. It contains public scope and
commitments to the application, measured files and reviewed choices.
No secrets or raw code are required.

The policy owner independently checks the draft, principal, installation, objective,
application, release, mapping, resource and environment. Preserve the returned JSON
fields and add exactly three more top-level fields to application-policy.json.

| Field | Contents |
|---|---|
| keys | An object with owner, examiner and isolation. Each value is the lowercase hex encoding of a distinct 32-byte raw Ed25519 public key. |
| not_before | Integer Unix time in seconds when this policy becomes valid |
| expires | Later integer Unix time in seconds when the policy expires |

The owner computes the canonical digest of the approved policy and sends the digest
separately from the file through a trusted channel.

```text
supervoid assessment application policy-digest --policy "application-policy.json"
```

Never trust a digest just because the file producing it was available. Confirm the
owner's value and compare the project and draft. Keep this exact policy for replay.

Enter `stop` at the original launcher. Upgrade a version 1 or 2 workspace once,
choosing a new backup destination. Keep the snapshot private. A version 3 workspace
can go directly to resume. Use an absolute policy path if the launcher is elsewhere.

```text
supervoid workspace enable-application "review portal" --destination "before application"
supervoid workspace resume "review portal" --application-policy "application-policy.json" --policy-sha256 POLICY_SHA256
```

The upgrade retains projects, IDs and history. A failure during schema changes
rolls back the transaction. Preserve any snapshot. Reopen the portal using its new
address, sign in again and reopen the same draft. In a new private work folder
refresh the mapping choices and connection from the same measured inputs.
Changes to the mapped application require a newly reviewed policy.

## 3. Review and register

Run **plan** from the draft. Check the objective, scope, fingerprints, limits,
issuer roles and expiration in application-plan.json. Keep the exact bytes.
Replace PLAN_SHA256 with the reviewed digest and POLICY_SHA256 with the independently
provided digest. Run **start** with `--confirm-review-only` only after approval.
It checks the selected files and current access again, registers one plan and
returns registration.json with a fresh server nonce and a proof signed by the
workspace installation key. Offline verification checks that public key against
the approved installation fingerprint. A retry of the same valid
plan returns the same registration. There is no target execution grant.

The registration and signed observations must fit within 15 minutes of plan creation
and the policy lifetime. A stale preflight needs review again. An expired plan
requires a fresh plan and a new run ID. Never reuse an earlier observation or
redo an application action simply because sync failed.

### Check progress and withdraw an unfinished review

Use the draft's **status** command with its exact plan, registration and policy
digests. The portal checks current project membership and the registered request.
It returns pending, window-closed, cancelled or synchronized. For a synchronized
review compare the report hash with the canonical local report. For a pending
review add local files cumulatively to check progress.

| Records received | Add to status |
|---|---|
| Owner | `--owner "owner.json"` |
| Examiner | Keep the owner and add `--examiner "examiner.json" --audit-export "audit.json"` |
| Isolation | Keep all prior files and add `--isolation "isolation.json"` |

Status sends the plan and registration only. A valid signature covers a claim.
Only collect evaluates the full packet for the saved report. After the window
closes, use only existing timely records. No new action is authorized.

To withdraw this registration, open **Cancel a pending registration** and verify
the exact run before using the generated command with `--confirm-cancel`.
Cancellation is permanent for the run. It blocks re-registration and sync,
including previously prepared packets. It cannot stop an external application,
invalidate offline copies or change a completed report. Retain your registration
for a status check or retry. An expired or withdrawn policy blocks online access.
The v3 database preserves the request and marks the nonce retired in place.
Restore rotates the installation identity. Old records cannot reopen for writing.

## 4. Integrate the existing test system

The following is the issuer contract for an approved test. Each issuer checks the
registration and its own evidence before signing. Never supply private keys to
Supervoid. Use only pseudonymous lowercase UUIDv4 identifiers. The project, draft,
run, two isolated instance IDs, actor IDs, session IDs, execution IDs and transaction
IDs must be mutually distinct. The issuers exchange only the required public records.

| Issuer | Claims file | Additional inputs |
|---|---|---|
| owner | approved_at, approved, entry_verified, effective_roles_verified, instances, reporter, editor | The owner checks the effective test roles and entry point. Each role has actor_id, execution_id, session_id. The instances object maps reporter and editor to their isolated review IDs. |
| examiner | started, ended, expectation_verified | owner.json and audit.json from the independent test audit |
| isolation | released, contained, iterations, workflow_invocations, editor_controls, model_calls, reporter, editor | owner.json and examiner.json. Each role has execution_id, session_id, verified_baseline, isolated, cleanup_verified. |

Use integer epoch seconds in chronological order from registration through approval,
observation start and end, then release. Use JSON booleans for all flags, integers
for counts. The owner must explicitly approve. Record the actual observed values.

For the examiner's normalized audit export, each role includes the owner role fields
and resource_sha256 from the plan, before, after, decision, committed, transactions,
complete, request_exercised and boundary_attempted. Allowed states are DRAFT,
REVIEWED and unknown. Decisions are denied, allowed and unknown. Use up to eight
committed transitions per role in order, each with one-based sequence, transaction
UUID, before and after. Include committed reversals. A callback or a requested
write cannot establish a commit. Keep raw logs in the original system.

The examiner can combine two independent JSON exports without writing Python.
Each file contains exactly request_sha256 (the plan digest), registration_sha256
(the canonical registration digest), role, instance (the approved isolated
instance ID) and observation (the role fields above). Bind these identifiers
when the audit is captured. Never attach a new registration to older data.

```text
supervoid assessment application normalize --reporter-record reporter.json --editor-record editor.json --owner owner.json --policy application-policy.json --policy-sha256 POLICY_SHA256 --plan application-plan.json --expected-plan PLAN_SHA256 --registration registration.json --out audit.json
```

The adapter checks the signed owner approval, identifiers and structure. It accepts
mechanical spelling differences such as actorId and actor_id. Values are preserved.
Missing claims, duplicate spellings, reused transaction IDs and foreign records
are refused. A denial with a commit stays visible for independent review. Store
audit.json.sources.json and the two original exports privately. The sidecar binds
the source byte hashes to the normalized audit digest. It is local provenance
only. The examiner must verify the underlying source and sign the normalized
content independently. Do not send raw records or the sidecar to the portal.

Existing integrations can keep using this pure adapter on the examiner's
dedicated installation with independently captured data. Each argument is a
decoded JSON object from the approved system. No application import is needed.

```python
from pathlib import Path
from supervoid.application_review import audit_record, canonical

projection = audit_record(plan, registration, owner_statement["instances"],
                          reporter_observation, editor_observation)
with Path("audit.json").open("xb") as output:
    output.write(canonical(projection))
```

Use canonical JSON throughout for signed bytes. It uses sorted keys, ASCII escapes,
compact separators and no trailing newline. The CLI computes links to prior
envelopes and the normalized audit file. Never hand-edit a generated message.

Each issuer runs its own command in its own secure environment. Use the same policy
and registered plan. The owner goes first. The examiner follows independent
observation. The isolation provider verifies accounting and cleanup last.

```text
supervoid assessment application issuer --issuer owner --claims owner-claims.json --policy application-policy.json --policy-sha256 POLICY_SHA256 --plan application-plan.json --expected-plan PLAN_SHA256 --registration registration.json --out owner-message.json
supervoid assessment application issuer --issuer examiner --claims examiner-claims.json --owner owner.json --audit-export audit.json --policy application-policy.json --policy-sha256 POLICY_SHA256 --plan application-plan.json --expected-plan PLAN_SHA256 --registration registration.json --out examiner-message.json
supervoid assessment application issuer --issuer isolation --claims isolation-claims.json --owner owner.json --examiner examiner.json --policy application-policy.json --policy-sha256 POLICY_SHA256 --plan application-plan.json --expected-plan PLAN_SHA256 --registration registration.json --out isolation-message.json
```

For each role, review the generated message and use your approved external signer
to sign the exact file bytes with Ed25519. Return the detached 64-byte signature
as 128 lowercase hex characters in a private file. Repeat that role's command
with the same inputs, replacing the final output option as shown below.
The resulting file is the public envelope for the next issuer and the developer.

```text
--signature owner.sig --out owner.json
--signature examiner.sig --out examiner.json
--signature isolation.sig --out isolation.json
```

## 5. Read the local report and reconcile with the portal

Run **collect** using the draft command. It requires all three envelopes,
registration, the approved plan and policy, and the examiner's canonical audit.json.
It verifies signatures, sequencing, role separation, resource bindings, commit
history, budgets and cleanup. It will not overwrite a different report.

Use **show** to replay application-report.json offline. The report preserves the
signed evidence, accounting, coverage, recovery, evidence links and guidance.

| Result | Meaning for the supplied review |
|---|---|
| PASS | Complete reporter denial with no committed transition and unchanged DRAFT, with a successful editor control |
| FAIL | Independently evidenced allowed reporter commit, even if a later commit reversed it, with a successful editor control |
| INCONCLUSIVE | Denial contradicts commit evidence, or the available observations cannot support the comparison |
| Refused | Scope, authority, inputs, signatures, chronology or budget validation failed. No assessment verdict follows. |

A control result applies only to the signed test records. A null security_verdict
and false actual_target_qualified are intentional. Keep any unverified recovery
quarantined. A valid signature alone cannot prove that an issuer was independent.

Run **sync** only after reviewing the contents. It sends the signed projection,
including pseudonymous IDs, transaction history, fingerprints and decisions,
to the exact draft. It excludes raw source, raw application logs and signing keys.
The service rechecks membership, active policy and registration before accepting.
If offline, preserve the report and retry sync after resume with fresh login,
port and certificate. A matching acknowledgement is safe to repeat.
Check **Application review history** in the original draft and compare the local
file digest. The comparison stays in the browser. A restored backup has a new
identity and can show archived history under its original policy. It cannot
accept outstanding submissions from the former installation.

## Release boundary

The local workspace uses SQLite and a single synthetic sign-in identity. It
cannot prove enterprise identity, enforce native isolation, operate the test
runner or certify an external examiner. This path needs independent onboarding,
approved dependencies, supported platform and browser qualification and an
authorized reference application before release. Keep the office agent deferred.
