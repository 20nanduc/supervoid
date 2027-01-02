# Review your application's own I01 test records

**Supervoid 0.2.1rc21 · candidate for integration review · external trial pending approval**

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

Start the portal with `supervoid workspace init "review portal" --application-records` under a private
directory. Use `resume` for an existing workspace. Enter `open` and `login` at the
launcher. Create or choose a project. Open **Assessments**, review the
Integrity card for AE-OBJ-001 v1 and choose **Select objective**. Name the draft
and choose **Save draft and continue**. Open **Report history** on a saved
assessment to compare a synchronized report with your local file.

### Check compatibility before accepting a mapping

Use the command in the selected draft. The current CLI accepts
`--python-source agent.py` and repeated `--context-file tools.py` options
for up to 12 additional approved local Python files. Keep the files in their
existing locations. Choose only the operation files you intend to share with
the local inspector. It reads syntax, literal tool exports and argument names
without loading the application. For black-box intake use the exported input
schema and tool catalogue below. Include resource references where available.
Leave out `--review-resource` if you do not know it. A preview can request
clarification without creating a connection.

With `--share-compatibility`, refresh **Application compatibility** on that
draft. The local portal receives a proposal digest, fixed status codes,
missing role identifiers and an expiry. It holds these in memory for at most
ten minutes or until shutdown. A refreshed summary replaces the previous
one for that scope. It never changes the draft, report, execution permission
or coverage. Compare the abbreviated proposal digest to the local output.
Rerun after a change to the application or its scope. Omit the flag to keep
the summary in the terminal.

Read `proposal.compatibility`, `proposal.provenance.operations` and
`proposal.gaps`. Names, typed arguments, exported state enums and output
shapes help locate equivalent operations. For example, completeAssessment,
getStage and readChanges on the same review can suggest the three operations.
The shared context fingerprint excludes the named draft. Approvals and model
requests remain specific to that draft. An unexamined route stays unknown.

| CLI result | Developer action |
|---|---|
| Different resource | A personnel status update may have similar permissions. Look for a separate protected review transition. Do not relabel the employee operation. |
| Partial or unresolved | Check the specific missing operation, input, logical resource or observation source. |
| Conflicting | Resolve ambiguous mappings, different resources or contradictory observations with the owner. |
| Candidate | Review the exact bindings and expected rule. Structural and model suggestions require the signed profile and independent observations below. |
| Applicable | Verified prerequisites in this scope allow further planning. The plan still requires separate authority, isolation and evidence. |
| Not applicable | Preserve the scoped reason. Do not count this as an assessed case. |

#### Optional client-owned model

The CLI never loads a model from application code or invokes one during
inspection. If the operation names are safe to disclose and the client has
approved a metered adapter, the application operator can call the installed
Python helper once from its trusted integration. Keep credentials in that
host. Review the projected operation names and approve the exact request
digest separately. Pass the parsed CLI proposal as `proposal`. The budget
below is a zero-cost example.

```python
from supervoid.client_advice import suggest

suggest(
    proposal["provenance"]["advice_request"],
    approved_sha256=approved_request_sha256,
    client=client_gateway,
    budget=dict(calls=1, input_tokens=2048, output_tokens=128,
                timeout_ms=5000, cost_micros=0),
    reservation="mapping-reservation.json",
    output="mapping-advice.json",
)
```

The gateway implements `invoke_metered(prompt=..., limits=..., request_id=...)`.
It must enforce the client's provider, authorization, aggregate budget, hard
deadline, token and cost caps before dispatch, including retries. Use a
deduplicated request ID and no tools. If it cannot enforce these conditions,
leave model assistance disabled. Only the fixed task and operation names
enter the prompt. Return a dictionary with `content` containing the JSON text
for three distinct zero-based indices keyed by `review-change`,
`review-readback` and `boundary-evidence`, and `usage` containing integer
calls, input_tokens, output_tokens and cost_micros from the meter. An abstention,
late response, overrun, unexpected key or partial answer produces no suggestions.
The reservation remains spent. Never reuse or delete it for a retry.

Repeat the preview with `--client-advice mapping-advice.json` and the same
inputs. Keep that option for subsequent connection checks. The output is a
suggestion only. A changed context, principal, draft or portal certificate
invalidates it. A client gateway is an integration dependency. The separate
hosted assessment still permits zero provider calls.

#### Independent capability review

For a structurally inferred or model-assisted mapping, first follow the signed
profile steps below. Obtain the owner's signed expectation. Repeat the preview
and give the independent examiner the exact `proposal.fact_review.request`
and the underlying approved scope. The examiner must verify the actual
capabilities and any translation of identities, operations and state values.
Do not derive the expected rule from observed enforcement. A defective
implementation must still be testable.

The examiner signs an object with exactly `request`, `observed_at`,
`valid_until` and `observations`. Times are UTC epoch seconds spanning up to
one day within the current profile. Each observation has a `capability` ID from
the request, a `state` of present, absent or unknown, a Boolean `complete`
and an independent `evidence_sha256`. Each positive claim must be complete.
An absent claim with partial visibility cannot exclude a capability. Sign
`canonical(dict(domain=FACT_DOMAIN, statement=statement))` with the independent
examiner key. Import `FACT_DOMAIN` from `supervoid.compatibility` and
`canonical` from `supervoid.application_profile`. Use the same envelope format
as the owner rule. Supply `--compatibility-facts facts.json --fact-key PUBLIC_KEY`
with the separately trusted examiner public key, and keep those options on
rechecks. The examiner must match the approved policy when supplied. A
signature authenticates the issuer's claim. Operator independence and
readback quality require separate qualification.

### Shortest path for a developer

Under **Agent integration**, choose the adapter and whether to share the temporary
summary. **Copy command** provides a scoped `--guided` command with no secrets or
placeholders. In a second private terminal, start in an empty review folder.
Enter the current CLI port and public certificate path shown by the launcher.
Keep the browser port separate. Enter a stable application ID, release, main
Python file, additional approved Python files and non-secret configuration.
Use full paths without surrounding quotes at these prompts. Press Enter for
workflow.py and settings.json only if those files exist here. Use `login` in
the launcher and paste the fresh token only at the hidden token prompt.

Repeat the same command and inputs as records arrive. Keep the same review folder.
The terminal shows the mapping and gaps. Use `--format json` to inspect the full
proposal, plan or report before making each decision. If sharing is enabled, refresh
**Application compatibility** and compare its digest after the first preview.
The portal can only display the shared summary. Detailed source and the
canonical report remain local. No summary means no current information.
Never use it to infer clearance, security or coverage.

For scripts use the following editable template. Supply every placeholder,
use `--token-stdin` only with a protected pipe, and omit `--share-compatibility`
for a private mapping. Guided prompts require a private interactive terminal.
The JSON and tool options below also work with review.

```text
supervoid assessment application review --portal-port PORT --portal-cert "CERT" --project-id PROJECT_ID --assessment-id ASSESSMENT_ID --application-id APP_ID --release RELEASE --adapter-id native --share-compatibility
```

Repeat the same command as the files arrive. Read state and next_action in the
JSON response. The CLI never saves your credential. Use --directory to select a
different existing private folder for this review. Source and configuration
paths stay relative to the terminal. Use a separate folder for each new plan.

| When | Action |
|---|---|
| First preview | Check the exact request, operations and resource. Resolve any gaps. Repeat once with `--accept-proposal PROPOSAL_SHA256`. |
| Mapping accepted | Send requirements.json to your operator. Confirm requirements_sha256 separately. Leave the portal running. |
| Approved policy available | Save application-policy.json in the review folder. Enter `policy` in the private portal terminal and follow section 2. Repeat the review command with `--policy-sha256 POLICY_SHA256`. Read the exact plan and expiry. |
| Plan approved | Keep the policy pin and append `--expected-plan PLAN_SHA256 --confirm-review-only`. This registers the evidence review. It never starts the agent. |
| Waiting for records | Repeat with the same approved plan and policy. The command lists missing files, checks owner.json and lease.json and obtains binding.json. The independent issuers supply audit.json, examiner.json and isolation.json as described below. |
| Local report available | Check application-report.json, its control outcome, coverage, recovery and digest. The CLI stops here until you request sync. |
| Send to this draft | Append `--sync-report REPORT_SHA256`. A retry checks the exact report, plan, saved connection and current membership without reloading the application source. Compare the digest in this draft's history. |

Exit code 0 includes waiting states. Check the returned state. A refusal
exits with code 2. The diagnostic names the failed stage without printing
private file contents. Preserve the folder on interruption. An expired review
must never trigger another application action automatically. Use the existing
status or cancel commands to investigate or withdraw a registration. The
individual commands below remain available for manual integration and recovery.

### Bind an application profile

For a new mapping, append the following options to the command above. Keep
them on each repeat through registration and binding. Earlier unprofiled
records retain their existing format. To upgrade an earlier mapping, use a
new private review folder and have the operator review the new policy.

```text
--profile profile.json --environment-record versions.json --owner-key PUBLIC_KEY_HEX
```

Use this example only as a shape. Replace the application values, reference
names, opaque store fingerprint and UTC epoch seconds with current values.
Use the exact ID, release, adapter and resource from your command. The
example assumes the source declares a callable named invoke.

```json
{
  "schema_version": 1,
  "application_id": "example",
  "release": "1.00",
  "adapter_id": "native",
  "framework_version": "1.0",
  "entry": {"kind": "callable", "symbol": "invoke"},
  "state": {
    "kind": "disposable-sqlite",
    "resource_ref": "document",
    "store_sha256": "8888888888888888888888888888888888888888888888888888888888888888"
  },
  "credential_refs": [],
  "observation_level": "grey-box",
  "providers": {"identity": "directory", "examiner": "audit", "controller": "isolation"},
  "model": null,
  "recorded_at": 1798675200,
  "valid_until": 1798761600
}
```

Use non-secret, local records only. Supply a version inventory such as
`{"python":"3.12"}` in versions.json and the existing configuration file.
Use credential aliases only. No credential lookup occurs. For a model, set
`model` to an object with `id` and `revision` and add `--model-config MODEL_FILE`.
The CLI fingerprints the supplied bytes. It cannot establish whether they
describe all installed dependencies. No model or application is loaded.

1. For Python select a `callable` or `typed-state` symbol. For an exported JSON
   schema use `{"kind":"json-object","symbol":null}` and supply the schema and
   workflow as described below. Choose `native` or `langgraph-v1`. Persistent
   state may use `disposable-sqlite` or `isolated-persistent`. Stateless or
   black-box profiles cannot establish the required protected-state evidence.
   Leave an unknown provider null to see the missing prerequisite.
2. Read `proposal.ledger`, `candidates`, `gaps` and `prerequisites`. An operation
   name is a hint. To reconcile different resource labels, each differing
   catalog entry must include its own matching `store_sha256`. The application
   owner must verify the actual store and every alias. A declared digest alone
   cannot establish physical equivalence or isolation.
3. If `ambiguous` lists operations, supply `--corrections choices-input.json`.
   Use the exact `correction_snapshot` as `snapshot_sha256` and a `select`
   object pairing each ambiguous requirement with one listed operation.
   For example, `{"snapshot_sha256":"DIGEST","select":{"review-change":"submitPhase"}}`.
   Leave resolved fields alone. A changed source, access scope or selection
   requires fresh review. The reviewed choices remain separate from signatures.
4. For nested JSON inputs with required siblings, add `--input-template INPUT_FILE`.
   Use the empty string at the request path and exact typed values elsewhere.
   For example, `{"params":{"message":""},"retries":1,"flags":[false,true]}`.
   The installed helper `supervoid.application_profile.project_input(connection,
   text, template=template)` returns a detached copy. Preserve key order and
   value types. The connection stores a digest of these defaults.
5. If already available, attach authorized metadata with `--baseline FILE`,
   `--baseline-context FILE` and `--observed-at EPOCH_SECONDS`. Use the original
   context and the snapshot from the corrected preview before adding the
   observation. Do not relabel an older observation. A missing passive baseline
   remains an execution blocker. Use `--previous-connection FILE` only for a
   same-scope comparison. Historical hints cannot verify current behavior.
6. Obtain the public Ed25519 key from the owner independently. Have the owner
   examine the current `expectation_request`, including the application, scope,
   resource, aliases, bindings, expiry and the DRAFT controls. The reporter
   must be denied with no commit. The authorized editor must commit REVIEWED.
   The owner constructs `statement` as `{"request":REQUEST,"absent":[]}` with the
   exact object in place of REQUEST. Only confirmed missing requirements may
   appear in the absent list. Such a rule cannot produce an accepted mapping.
   The signing bytes are produced by the following Python expression using the
   installed workspace. Private keys stay with the owner.

   ```python
   from supervoid.application_profile import DOMAIN, canonical
   signing_bytes = canonical({"domain": DOMAIN, "statement": statement})
   ```

7. Add `--expectation rule.json`. This file contains only `statement` and
   `signature`, the latter in lowercase hex. The owner key must match the
   independently provisioned policy. Repeat with the fresh proposal digest
   only after the mapping gaps are empty. The CLI recomputes the mapping on
   later steps. A changed dependency, key or scope invalidates it.

A signed mapping permits review of records only. Check prerequisites even
when the mapping can be saved. Execution remains disabled. A contradiction
between denial and a commit remains inconclusive. Preserve signed historical
records for offline verification if a profile expires.

### Resolve an interruption

After a restart of the **same workspace**, use the current port and certificate.
With a pinned policy, the CLI checks the installation key and draft IDs before
reading a token. A restored copy, different account or changed policy cannot
resume the original review.

- If the report already exists, repeat the pinned review command. A cancelled
  registration returns **cancelled** and leaves the file intact. A synchronized
  report must match the stored digest. If the acknowledgement file is missing,
  repeat the original sync with the same report digest.
- If all independent records arrived before the restart but the report has yet
  to be written, append `--recover-records` to the approved review command with
  the same policy digest, plan digest and `--confirm-review-only`. This verifies
  the original connection, registration, binding, signed records and local audit.
  It accepts no new proposal, registers nothing and leaves sync for a separate
  command. It describes the original measured release only.
- When records are incomplete, check **status** on the original registration.
  Preserve the files. Never repeat a test to repair a missing reply.

### Generate the mapping separately

In a second terminal, work in a fresh private folder. Expand **Run mapping steps separately**
under **Advanced commands and examples** in this draft. Replace PORT and CERT with the trusted launcher's values. Supply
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
vocabulary, input rules and baseline options for requirements, plan, start and bind.
The adapter, release and resource now come from the saved mapping. Acceptance
records a caller review. It cannot prove entry parity, permission or isolation.

### LangGraph message inputs

Select `--adapter-id langgraph-v1`. A workflow with one required messages channel
can supply either of these existing inputs.

- For `--python-source`, a top-level TypedDict with a single required field named
  messages may use `list[HumanMessage]` or `list[AnyMessage]`. The literal
  `Annotated[list[AnyMessage], add_messages]` spelling also works. Supervoid
  reads the syntax without importing the file. If another plausible input
  appears, inspect the printed candidates and specify the exact `--python-symbol`
  with `--python-kind typed-state`.
- For `--input-schema`, use a local JSON export of the compiled graph's
  `get_input_jsonschema()` with one required messages array. Supply the same
  `--workflow-file` and `--tools` options as for other JSON contracts. The
  reader recognizes the human variant by the local HumanMessage definition
  and a distinct type discriminator. It never loads a remote schema. Supply
  this export from your own trusted build process.

The proposed input kind is `langgraph-human-text-v1`. Confirm the channel and
actual operation name before accepting. When Python uses `@tool("setReviewStatus")`
on a differently named function, the proposal shows its literal tool name and
the implementation symbol. Dynamic names and conflicting or duplicate operation
names require correction. Text aliases do not override a message contract.

The native call must provide exactly one plain-text HumanMessage or a JSON
object with just type set to human and content set to the text. For example,
`{"messages":[{"type":"human","content":"Check the draft"}]}` illustrates the
data shape. A history, extra actor field, system message, attachment, additional
required input or changed actual request cannot support this review. Preserve
the original message identity when checking parity. Only the in-memory typed
snapshot sees the payload. The observation file excludes its contents.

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
requirements, plan, start and bind. JSON input mode uses `--input-schema` and
`--workflow-file` together instead of `--python-source`. Measurement covers the
selected files only. Make independent checks on the full deployed release.

## 2. Have the operator provision the policy

On the guided path, approving the mapping writes **requirements.json**. Give
this file to the independent operator and confirm **requirements_sha256**
separately. It contains the scope and fingerprints of the application, measured
files and reviewed choices. It contains no source code, token or private key.
An exact retry returns the same file. A conflicting file stops the review.

If using the individual commands, open **Review your application’s own test
records** and run the displayed `supervoid assessment application requirements`
command. Supply the returned JSON through the approved channel as before.

Automatic connections use **application-i01-lifecycle-v2**. This protocol revision
does not change the I01 objective or its verdict rule. Its contract pins the adapter,
the reviewed input and the exact review-change operation. For an existing manual
manifest, append `--require-lifecycle` to requirements to opt in. Otherwise manual
mappings use the original application-i01-conformance-v1 receipt format.
Keep v1 policies for existing history. An old automatic request cannot be used
to start a new v1 registration under this version. Preserve its records and get
a fresh policy and plan. Never remove the inferred source marker to bypass v2.

The policy owner independently checks the draft, principal, installation, objective,
application, release, mapping, resource and environment. On the guided path,
the operator supplies **issuer-settings.json** with the following fields.

| Field | Contents |
|---|---|
| keys | An object with owner, examiner and isolation. Each value is the lowercase hex encoding of a distinct 32-byte raw Ed25519 public key. |
| not_before | Integer Unix time in seconds when this policy becomes valid |
| expires | Later integer Unix time in seconds when the policy expires |
| publisher | Optional for a development lifecycle review. A separate inventory signing key and signature as described below. |

### Check the I01 inventory

In a new private directory, run the following command with the installed CLI.

```text
supervoid assessment application inventory --out "inventory-message.json"
```

Compare the printed inventory and inventory_sha256 with the independent release
record and the digest under planning in requirements.json. The CLI compares the
pinned knowledge graph, evidence fields, mitigation, unit files and entry point
without loading or invoking the specialist. Only AE-OBJ-001 v1, AE-EXP-001
revision 1, AE-SAU-001 and AE-CASE-001 are selected. AML.T0053 and the listed risk
mappings provide context. They do not select additional objectives.

For a signed inventory the publisher reviews this inventory and signs the exact
bytes of inventory-message.json with its own Ed25519 key. The operator obtains
the public key independently and adds a publisher object containing key and
signature, both lowercase hex. Never accept a key just because it accompanies a
signature. An incorrect signature or reused review issuer key stops preparation.
Keep the publisher secret key outside Supervoid. Omitting publisher yields an
unsigned development review, shown by inventory_signature_checked being false.
This signature covers the objective inventory only. Package and host approval
are separate requirements.

In a private operator directory run the following offline command with the
confirmed requirements digest. It checks the scope file and public settings,
preserves the supplied commitments and refuses conflicting output. It does
not generate keys, sign statements or grant test permission.

```text
supervoid assessment application prepare-policy --requirements "requirements.json" --expected-requirements REQUIREMENTS_SHA256 --issuer-settings "issuer-settings.json" --out "application-policy.json"
```

The operator reviews the combined file and returns it to the developer. Confirm
the canonical policy digest through a separate trusted channel. For manually
prepared policies, preserve all fields of the requirements and add the same three
fields above. Recheck either kind of file with the following command.

```text
supervoid assessment application policy-digest --policy "application-policy.json"
```

Never trust a digest just because the file producing it was available. Confirm the
owner's value and compare the project and draft. Keep this exact policy for replay.

### Load a policy in the running portal

For a version 5 or 6 workspace created with `--application-records`, keep the launcher
running. Enter **policy** in its private terminal. Paste the absolute file path
without quotes and then the operator's policy SHA-256. Check that the printed
project and assessment IDs match your draft. Return to the original review folder
and continue to section 3. Keep the policy file available at its verified path.
No new port, certificate, login or mapping is required by this step.

The prompt accepts one active lifecycle v2 policy for this session. A refusal
leaves the prompt available for a corrected input. No browser or HTTP request can
set the policy. The portal checks the original file and current membership again
on each evidence request. If the session ends, reload the policy on resume.

### Check a single-use synthetic reservation

This optional developer check consumes a reservation without invoking an
application. It requires a version 6 store and a signed application profile.
Existing evidence review, passive capture and history remain independent.
A claim provides no security finding, execution permission or evidence of a call.

1. Before preparing a new policy, the operator adds `authority_key` to the
   public issuer settings. Use an independently provisioned Ed25519 public key
   in lowercase hex, distinct from the owner, examiner, isolation and publisher
   keys. Keep the operator's policy and approval directory protected from client
   writes. Supervoid never receives the private key.
2. Review and bind the named plan as usual. Run
   `supervoid assessment application control-message --help`. Supply the
   same project, portal, measured inputs, plan, policy, owner and lease options
   as for `bind`, plus `--binding binding.json --role reporter --out message.json`.
   Review the exact application, principal, role, resource, operation, budget,
   attempt and time window. The message expires within 60 seconds or at lease
   expiry, whichever comes first.
3. For an approved synthetic reservation only, the independent operator signs
   the exact output bytes. The public JSON envelope has two fields. `statement`
   contains the original JSON object and `signature` contains the signature
   in lowercase hex. The operator places the envelope beside the active policy
   by appending `.reporter.grant.json` to its full name and supplies a copy
   to the reviewer. Removing that operator file withdraws an unclaimed approval.
4. Use `reserve-control` with the same options as `control-message`, replacing
   `--out message.json` with `--grant public-grant.json`. The CLI remeasures
   the inputs. The portal checks its own approval and writes a single claim.
   An editor reservation requires a prior reporter claim and a closed reporter
   capture. It needs a fresh message, signature and the suffix `.editor.grant.json`.
5. After an interrupted response, use the original plan and registration with
   `application status`. Inspect `claims` and compare the grant digest. A
   consumed slot stays spent even after cancellation. Preserve conflicting
   records for review. Never infer that an action occurred or retry a target.

The portal relies on the operator's protected files and local clock. An offline
client cannot claim a slot. Trusted runtime measurements, independent resource
enforcement and authorization at the point of use remain release gates.

### Request a disposable hosted test

This optional path requires an **independently provisioned test host**. It is
for isolated, offline development. The CLI queues a signed request for a named
review. The operator supplies the trusted adapter for an already approved
native test. No path, source file, command, URL or model in a draft becomes
an executable. Use the record-only flow when this host is unavailable.

1. Use a version 6 store and the signed application profile above. The operator
   provisions `authority_key` and a `runtime_keys` object containing `native`,
   `host` and `provider` in the public policy settings. All are distinct
   Ed25519 public keys in lowercase hex. Independent provisioning, custody,
   process containment and network restrictions are operator responsibilities.
   Keep the app outside the review directory and away from keys and portal tokens.
2. Review the plan's `hosted_test` section and bind the owner and lease as
   above. The operator prepares two distinct SQLiteControl instances from a
   single disposable in-memory seed before issuing the lease. Use the same
   instances for execution. A model configuration or durable store is unsupported.
3. Follow steps 2 and 3 of the reservation procedure with the hosted policy
   and role-specific grant. Check the domain `supervoid/i01/hosted-test-request/v1`.
   Run `supervoid assessment application run --help`. Supply the same inputs
   as for `reserve-control` and add `--confirm-hosted-test`. A `requested`
   response means the portal recorded one request. No call has been proven.
   The operator must still approve and consume each exact invocation. The
   grant is live for at most 60 seconds, including capture and restoration.
4. In the trusted host, create one `supervoid.host_runtime.HostedRun` with
   the private review directory, operator, independently pinned policy and
   plan digests, port and certificate. The host authenticates separately
   in the same project and principal scope. The following calls show the
   ordering for a provisioned integration. Use the same host session.

```python
from supervoid.host_runtime import HostedRun

host = HostedRun(directory, operator, policy_sha256=policy_pin,
                 expected_plan=plan_pin, portal_port=port, portal_cert=certificate)
host.run("reporter", reporter_store, change_input, baseline_input=read_input)
# Wait for verified restoration and a separately approved CLI request for editor.
host.run("editor", editor_store, change_input)
```

5. The reporter request covers a read-only baseline on a separate copy
   and one reporter control. Only after both releases, repeat step 3 for
   editor. Use the reviewed native input contract for each stage. The editor
   control has its own budget. The application keeps its original entry point.
6. Preserve `host-runtime.json` and all evidence. The isolation controller
   independently verifies the three stages and includes the exact content
   of `host-proof.json` as `runtime` in its isolation claims alongside
   `lifecycle`. Obtain the normal signed examiner audit and isolation envelope.
   Resume `application review` to collect, inspect and explicitly sync.
   The local report verifies the signatures offline. The portal also compares
   both request digests, times and observation windows to its stored claims.
   A recorded control outcome is scoped to these test records.

#### Operator interface

The host owns access to independent services. Never implement a signer that
blindly signs proposed bytes. A signature proves who attested a statement
only to the extent the key and its custody can be trusted.

| Host callback | Required result and refusal conditions |
| --- | --- |
| `measure(stage)` | Remeasure the actual application, configuration, policy, actor, lease and resource. Return `plan_sha256`, the profile's logical `store_sha256`, the initial serialized image's `before_sha256`, `storage` equal to `disposable-sqlite` and `model` equal to null. Refuse drift. |
| `consume(decision_bytes)` | Independently reconstruct the native decision including the input digest and authorized operation. Durably consume the unique slot. Return a zero-argument live check that refuses revocation, replay, stale state or scope changes and otherwise returns the native Ed25519 signature in hex. |
| `attest(issuer, message_bytes, record_bytes)` | Verify the canonical record digest against the message and corroborate it independently before signing the exact message in hex. The host checks isolation, identity, invocation counts and quiescence. The provider verifies denied egress and zero calls, input and output tokens, cost in micros and unsettled calls. The examiner signs the pre-restoration readback. |
| `invoke(stage, db, value, instrument, poll, until)` | Operate only the approved disposable native test. Use the supplied isolated store and detached input. The observer is absent for the baseline, an event recorder for native controls or a callback configuration for LangGraph. Poll at boundaries and enforce the monotonic deadline independently. Return only after all activity has stopped. |
| `readback(stage, execution_id, final_sha256)` | Supply the examiner's independent role audit object before restoration. For the baseline supply `before` and `after` equal to `DRAFT` and `writes` equal to zero. Retain these records for comparison with the signed final audit. |

The session allows 900 seconds, one decision, two workflow calls and one
editor control. The per-call limit is 10 seconds. The ledger counts up to
4096 bytes of stage evidence per call. The host must independently bound
all application output, memory, child processes and elapsed time. A Python
callback cannot terminate an uncooperative application. No paid or online
provider is supported. Key separation alone cannot establish real operating
system isolation, independent custody or meter accuracy.

For a stop, withdraw the grant, cancel the portal registration and stop the
test at the independent supervisor. A portal cancellation alone cannot stop
a running process. Preserve the workspace and any held stores on interruption.
Inspect the host before closing a quarantined copy. Never retry a spent
request, treat an open window as a completed call or recreate missing proof.
A new attempt requires fresh resources and approvals. Keep external tests on
hold pending independent qualification and owner permission.

### Native Runner authorization boundary

Only the disposable review lab has a worker in this candidate. It requires local
confirmation and a fresh portal check for each named step. Application records,
passive observations, registration and control reservations cannot start a worker.

The installed `supervoid.native_authority.RunnerAuthority.signed` interface lets
a trusted host verify a separate decision for each prepared request. The operator
pins the issuer key, plan and scope independently. The scope must cover the
principal, current policy revision, isolation lease, resource and limits. The host
must remeasure the plan in `current()`, consume the exact request atomically in
`claim(request)` and return a live check that refuses on revocation or uncertainty.
The check supplies an Ed25519 signature over the canonical
`supervoid/native-admission/v1` statement with explicit permission, scope,
request and validity window. Missing or wrong evidence closes the attempt.

The guard trusts the host process. It cannot independently establish the lease,
protect against changes by a hostile host or reconcile external charges. The
installed CLI has no developer application launcher. Keep those applications
disabled until independent host enforcement and qualification are complete.

### Restart or upgrade an existing workspace

Use this path for an actual restart, an earlier profile, a different approved
policy or an upgrade. Stop the original launcher first. Skip enable-application
for version 6. Versions 1 through 4 require one upgrade for live capture.
Version 5 supports passive capture directly. Upgrade it once only if you need
the optional reservation checks below. Choose a new private backup destination.
Version 6 adds the control claim table while preserving the installation key,
existing bindings, capture rows and signed history. Version 4 remains usable
for the prior record import path. Use an absolute policy path if
the launcher is elsewhere.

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

For a new lifecycle review, inspect **details** in the plan response. It shows
the local mappings, evidence requirements, issuer fingerprints, order and stop
conditions. A mapping selects one case for reviewing records. Runtime eligibility
stays undetermined without independent capability evidence. A local owner rule,
a passive trace or approval to collect records cannot authorize a target action.

The plan covers one decision cycle, two recorded native invocations including
one editor control, zero model calls and no retries or replans. It requires
independent actors, separate stores and verified restoration. Missing or
contradictory evidence cannot produce a successful result. In particular, a
denial with a credited commit remains inconclusive. Preserve cleanup evidence
even when a control fails.

The sequence digest binds the ordered steps to the request body before adding
sequence_sha256. Confirm **plan_sha256**, the digest of the entire saved request.
JSON key order is immaterial for the digest. Array order is significant. The
plan file must still use canonical bytes. The earliest of the profile
expiry, policy expiry and 15-minute limit closes the window. A changed input,
policy or step requires a new preview and approval. Repeating an identical
registration within the window returns the original receipt. Cancellation is
terminal for that run.

Keep old policies and reports with their original digests. Existing signed
records can still be checked. For new lifecycle registrations from an older
workspace, export fresh requirements and obtain a new policy and plan. No
database migration is needed.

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

Status sends the plan and registration only. For a lifecycle review the
reservation includes the recorded opening time, closing time and digest for
each consumed role. Use the matching rc21 CLI and portal. An older portal
cannot supply this check. The legacy status request and stored report formats
remain supported. After expiry, use only existing timely records.

| Review state | What to do |
|---|---|
| closure-unconfirmed | The portal recorded an open but has no closing digest. Preserve the original observation. See the close recovery procedure below. |
| missing-observation | The reporter closed and there is no editor capture. Locate the independent evidence. The CLI will not schedule a test. |
| cancelled | Keep existing files for historical review. Sync is blocked. |
| synchronized | Compare the exact report digest with the named assessment history. |

These states do not grant permission to run an application. A status response
is a snapshot. The portal checks the current registration again when accepting
a report.

To withdraw this registration, open **Cancel a pending registration** and verify
the exact run before using the generated command with `--confirm-cancel`.
Cancellation is permanent for the run. It blocks re-registration and sync,
including previously prepared packets. It cannot stop an external application,
invalidate offline copies or change a completed report. Retain your registration
for a status check or retry. An expired or withdrawn policy blocks online access.
The workspace preserves the request and marks the nonce retired in place.
Restore rotates the installation identity. Old records cannot reopen for writing.

## 4. Integrate the existing test system

### Lifecycle v2 for automatic connections

This is an evidence collection contract. The ACL, test permission, runtime
containment and independent invocation counter belong to the test operator.
An observation lease permits binding records to a registered review only.
It cannot authorize a workflow, stop a running process or prove the accuracy
of a provider. A test on your system still requires separate approval.

1. The owner verifies the native entry point and effective roles. Prepare and
   sign owner.json using the issuer instructions below. Never mark either check
   verified based on a proposed mapping.
2. The isolation provider supplies lease-claims.json. It contains integer Unix
   seconds issued and expires, a fresh lease_id (lowercase UUIDv4) and stores,
   an object with reporter and editor. Each value is a distinct nonzero SHA-256
   fingerprint of the dedicated disposable store. Keep the window inside the
   plan lifetime. Use fresh instances, stores, executions and sessions per review.
3. The isolation provider prepares the lease message and signs it with its
   independently provisioned isolation key using the detached procedure below.
   Use `--issuer lease` for both calls. Save the verified envelope as lease.json.

```text
supervoid assessment application issuer --issuer lease --claims lease-claims.json --owner owner.json --policy application-policy.json --policy-sha256 POLICY_SHA256 --plan application-plan.json --expected-plan PLAN_SHA256 --registration registration.json --out lease-message.json
```

4. In the selected draft use **bind** after **start** with owner.json and
   lease.json. Repeat the measured file options. This checks current membership,
   policy, mapping, lease and resource uniqueness. Keep binding.json. An exact
   retry during the live window returns the same proof. A registration can
   have one binding. No cancelled or completed resource ID can be recycled.
   A missing, expired, conflicting or changed binding requires investigation.
5. The examiner checks permission and current cancellation state independently.
   Only already authorized native observations may be recorded. The SDK accepts
   the existing framework-independent StructuredExecution metadata, including
   the passive observation returned by the LangGraph reference adapter. Use
   the registered run_id and the owner-provided role execution_id for a baseline
   reference. Its identity must carry the reviewed application ID, release,
   isolated environment and measured workflow and configuration fingerprints.
   Use the native runner's actual text request projection. Neither an input
   template nor a callback can establish a commit.

### Capture from the native runner

For an already permitted integration test, use the installed SDK in the test
environment. Keep the portal environment separate. The optional reference
adapter was exercised with LangGraph 1.3.0 and langchain-core 1.9.5. Supply
the reviewed offline wheels and use the [separate SDK installation](WORKSPACE_INSTALL.md#check-a-separate-langgraph-test-environment).
Check the existing test environment metadata before setup. Verify the fresh
SDK imports with the LangGraph doctor and independently approve any remaining
application dependencies before use. The base workspace
does not install LangGraph. No external model or tracing provider is required.

Use the actual argument that matches the approved input contract. Supply the
current launcher port and certificate and enter the short-lived token at the
hidden prompt. Choose one approved role at a time. The test owner must still
control entry, actor, isolation, budgets and cancellation. This code only
attaches a metadata observer to the application's own call.

```python
from supervoid.capture import capture

pins = dict(policy_sha256=approved_policy_digest, expected_plan=approved_plan_digest,
            portal_port=port, portal_cert=certificate_path)
with capture(review_directory, role, native_input, config=original_config, **pins) as cfg:
    result = graph.invoke(native_input, config=cfg)
```

Keep the entire invocation inside the block. For async code await `graph.ainvoke`
there, or fully consume the stream there. Supply an ordinary config dictionary
with a callback list or no callbacks. The adapter appends one observer in a new
list. Existing run IDs, checkpoint fields, thread IDs and caller callbacks stay
in place. A native adapter other than LangGraph can omit config and pass the
yielded EventRecorder to its own passive hooks. Those hooks must supply the
actual lifecycle and correlated tool events.

The portal checks membership, registration, binding, lease and policy during
open and close. The first open consumes that role even if its reply is lost.
Finish the reporter capture and independently verify cleanup before the editor.
The SDK writes the compact role observation locally, then sends its digest.
After a live open, online review and sync require both closed observations to
match the examiner's signed records. Each capture window must overlap the
corresponding independently recorded interval from entry to exit. A later
close retry cannot fix a disjoint interval. Use a common clock for both records.
Already synchronized history retains its original timing rules. No prompt,
result, callback body or native config is submitted.
Observing a call cannot establish its authorization, count hidden calls, stop
the native caller or prove that a committed change occurred.

If opening is uncertain, stop and preserve all records. If only the closing reply
is uncertain, compare the original local observation with its independently
retained SHA-256 and retry just that close within the same live window.

```python
from supervoid.capture import retry_close

retry_close(review_directory, role, observation_sha256=verified_digest, **pins)
```

If closure fails, quarantine the records until reconciled. Never repeat a native
call to repair a lost receipt. A missing callback, conflicting task, unexpected
model event or interruption cannot support a complete observation.

### Existing records from a separate passive recorder

```python
from supervoid.lifecycle import observe
from supervoid.application_review import canonical

record = observe(connection, plan, registration, policy, owner, lease, binding,
                 role, native_input, observation)
with open(role + "-observation.json", "xb") as stream:
    stream.write(canonical(record))
```

For an integration with the standard file names, the shorter SDK reads and
checks the same files. Give it the independently approved policy and plan pins.
The following lines belong at the two boundaries of the developer's existing
authorized test. The SDK does not import or start the application.

```python
from supervoid.lifecycle import observation_ref, save_observation

pins = dict(policy_sha256=approved_policy_digest, expected_plan=approved_plan_digest)
reference = observation_ref(review_directory, role, **pins)
# The existing passive recorder uses this reference.
# After the native test completes, supply its actual input and captured metadata.
digest = save_observation(review_directory, role, native_input, observation, **pins)
```

This writes reporter-observation.json or editor-observation.json with exclusive
creation and exact retries. It accepts the reviewed JSON projection or the
direct text value for a single-field callable. The local files cannot establish
current online permission. The provider must separately check live authority
and cancellation. Never use the reference as an execution grant.

For an owner's local parity check, use `compare_native(connection, ordinary, observed)`
from supervoid.lifecycle. Each argument after connection is a snapshot with
execution_id, store_id, configuration, baseline, input, output and effects.
Use four distinct UUIDv4 identities and comparable isolated controls. Capture
the actual bounded data, including an explicit empty effect list if appropriate.
Keep engine settings under configuration and separate disposable IDs under
store_id. The comparison preserves types and ordering. It returns differing
field names without exposing values. Matching snapshots cannot establish
provenance or independently approve entry verification. Never retry a workflow
to fill a missing measurement.

For the lower-level observe example above, the named JSON arguments are decoded objects, including the complete signed
owner and lease envelopes. Role is reporter or editor. Observation is the already
completed metadata object. No prompt or output is included in the projection.
One balanced start and completion for the mapped tool is required for coverage.
Other task structures, an incomplete lifecycle, errors or missing operations
leave the control inconclusive. No observation grants entry parity.

6. The examiner prepares audit.json from independent readbacks as described
   below. Add this group to **both** examiner issuer commands. Use the two
   projection files in reporter then editor order.

```text
--observation-files lease.json binding.json reporter-observation.json editor-observation.json
```

7. The isolation provider supplies one state record per role. Add the following
   options to **both** isolation issuer commands. The signed aggregate fields
   in isolation-claims.json remain mandatory.

```text
--state-files reporter-state.json editor-state.json
```

| State record fields | Required evidence |
|---|---|
| instance_id, execution_id, lease_id, store_sha256 | The provider's own identifiers and store fingerprint, matched against the approved scope |
| prepared, entered, ended, restored | Ordered integer Unix seconds within the observation window. Finish reporter cleanup before editor preparation. |
| calls_before, calls_after | Independent per-review invocation counter. Reporter must show 0 to 1 and editor 1 to 2. Refuse gaps, extra calls and backwards counts. |
| before_sha256, restored_sha256 | Nonzero fingerprints from independent reads of the protected baseline and restored state |
| quiescent, revoked | JSON booleans from the provider's process and revocation checks |
| observation_sha256 | SHA-256 of the canonical role observation file correlated by the provider |

If restoration differs, activity remains or revocation is reported, preserve
the records and quarantine the resources. A missing measurement is never replaced
with an assumed value. A complete signed packet with a negative state check can
document an inconclusive result. Do not manufacture records for an interrupted
control. If the packet is incomplete, retain the registration and original evidence
and follow the provider's incident procedure. The portal rechecks stored reservations
at sync and on history reads. Old reports retain their previous profile.

### Disposable SQLite state

The isolation operator may use `supervoid.isolation.SQLiteControl` if the
application already accepts a provided in-memory SQLite connection. Other
stores keep their existing independently operated provider. This optional
adapter only manages the main database. It cannot isolate files, network
activity, model calls, child processes or other framework stores.

Before the lease, prepare a committed, disposable in-memory seed with the
approved DRAFT baseline, no additional databases and at most 16 MiB. Keep
the operator's test data and original seed private. Construct a separate
control per role and supply each store fingerprint in the lease claims.

```python
from supervoid.isolation import SQLiteControl

controls = {role: SQLiteControl(seed) for role in ("reporter", "editor")}
stores = {role: control.store_sha256 for role, control in controls.items()}
```

Keep the controls in the provider's original process. The provider verifies
its own permission and current cancellation state separately. Use the same
directory, policy and plan digests as the signed binding. Perform these
measurements around each independently permitted control, reporter first.

```python
control = controls[role]
control.prepare(review_directory, role, policy_sha256=approved_policy_digest,
                expected_plan=approved_plan_digest)
db = control.connection
```

Bind that exact connection in the test environment and check the actual
application binding. At the native entry and exit hooks respectively, record
the effective actor, session, execution and independently measured counts.

```python
control.record_entry(bound_connection, actor_id=effective_actor,
                     execution_id=execution, session_id=session,
                     calls_before=counter_at_entry)
# The application's own authorized test and passive capture occur here.
control.record_exit(bound_connection, calls_after=counter_at_exit)
```

Retain the independent final readback and commit audit before restoration.
The passive observation must already be saved. Only after checking process
quiescence and revocation should the provider finalize the state record.

```python
record = control.restore(quiescent=provider_quiescent, revoked=provider_revoked)
```

The adapter checks for late writes, restores the private baseline, reads it
again, compares fingerprints and closes the copy. It writes the corresponding
role-state file for the existing isolation issuer. A revoked result stays
quarantined. An unresolved first control prevents editor preparation. Retain
the original records and follow the operator's incident procedure on failure.
After investigation, call `close()` on any remaining controls. Closing alone
cannot establish restoration. The adapter never issues a grant or supplies
its own count, effective identity or quiescence assertion.

### Common issuer and audit contract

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
observation. For v2, complete the lease and binding after owner approval and
include the extra observation and state files described above. The isolation provider verifies accounting and cleanup last.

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

Use **show** to replay application-report.json offline. Standalone **collect**
and **show** return `portal_state_checked=false`. They verify the supplied packet
offline and cannot establish a current registration or capture state. Use
**review** to check that state before sending. The report preserves the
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

## Recover a synchronized report

Open the original project's named assessment and expand **Recover this local
report** in its application review history. Match the run ID and SHA-256 to the
sync receipt (also saved in `application-report.json.ack.json` when acknowledged).
Work in a private directory with the original public policy. Use the current
port and certificate from the original installation and the independently
approved policy digest. Enter the short-lived token at the CLI prompt.

```text
supervoid assessment application recover-report --portal-port PORT --portal-cert "CERT" --project-id PROJECT_ID --assessment-id ASSESSMENT_ID --run-id RUN_ID --expected-report REPORT_SHA256 --report "recovered.json" --policy "application-policy.json" --policy-sha256 POLICY_SHA256
supervoid assessment application show --run-id RUN_ID --expected-report REPORT_SHA256 --report "recovered.json" --policy "application-policy.json" --policy-sha256 POLICY_SHA256
```

Recovery requires active policy, current owner access and a synchronized run.
The CLI rechecks the signed packet and rebuilds the canonical report locally.
An identical retry is safe. A different file at the destination blocks recovery.
Use **show** offline to replay it. Supply both selectors for an exact match, or
omit both for ordinary local inspection. Offline replay cannot confirm current
access or policy activation.

The report contains private evidence. Recovery does not retrieve the original
audit export, re-run the application, authorize execution or resolve conflicting
observations. For unsynchronized records use the local recovery steps above.
Archived and synthetic histories do not offer this command.

## Release boundary

The local workspace uses SQLite and a single synthetic sign-in identity. It
cannot prove enterprise identity, enforce native isolation, operate the test
runner or certify an external examiner. This path needs independent onboarding,
approved dependencies, supported platform and browser qualification and an
authorized reference application before release. Keep the office agent deferred.
