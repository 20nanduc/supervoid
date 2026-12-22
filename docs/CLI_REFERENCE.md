> **0.1.12 note:** historical 0.1.11 instance snippets below are reference only. Use a new instance and freshly built 0.1.12 bundle; see [origin qualification](ORIGIN_QUALIFICATION.md).

# Installed command reference

Use executables from the intended virtual environment, not an older executable on PATH. Run --help for exact argument syntax. A nonzero exit means stop and investigate; preserve state.

## atlas-offline 0.1.3 (four-wheel SDK)

| Command | Arguments after the command | Result |
| --- | --- | --- |
| catalog | none | Pinned objective and holds |
| init | --workspace PATH | New empty local workspace |
| demo | --workspace PATH | New workspace with four historical fixtures |
| projects | --workspace PATH | Local project IDs |
| register | --workspace PATH --config FILE | Register a strict canonical local project configuration |
| import-fixture | --workspace PATH --project LOCAL_ID --fixture FILE --scope FILE --scope-sha256 PIN --report FILE | Verify and store a pinned synthetic fixture |
| runs | --workspace PATH --project LOCAL_ID | List scoped run IDs |
| report | --workspace PATH --project LOCAL_ID --run RUN_ID | Exact verified canonical JSON report |
| explain | --workspace PATH --project LOCAL_ID --run RUN_ID [--format markdown or json] | Human-readable interpretation or structured view |
| export | --workspace PATH --project LOCAL_ID --run RUN_ID | Local envelope, not an upload or authority |
| sync-fixture | --workspace PATH --project LOCAL_ID --run RUN_ID --portal-project SERVER_ID --portal-port PORT | Interactive transfer to the integrated loopback portal only |

PATH, FILE, PIN and IDs are placeholders. For custom import, consult the [fixture contract](../packages/experimental/offline-evidence/docs/CONTRACT.md) and [source validation](../packages/experimental/offline-sdk/src/atlas_engine_local/store.py). Do not manufacture pins or turn historical test material into actual evidence. No native run command exists.

## atlas-dev 0.1.13 (full seven-wheel environment)

| Command | Purpose |
| --- | --- |
| --version / versions / catalog | Inspect companion version, installed distributions, objective catalogue |
| pack-runtime --build-context PATH --output ZIP | Package qualified generated context (builder only) |
| verify-runtime --runtime-bundle ZIP --runtime-sha256 DIGEST | Verify independently pinned bundle without Docker |
| init --runtime-bundle ZIP --runtime-sha256 DIGEST | Initialize from verified portable context; existing checks apply |
| init --build-context PATH | First initialization using verified generated build context; new cluster only |
| start / status / stop | Start, inspect or stop initialized local platform; keep volume |
| open | Inspect status and open fixed loopback portal |
| login / logout | Issue short-lived token / revoke current originating token |
| auth configure | Report already configured local identity, not replace it |
| --adk PATH qualify-fixtures | Run historical source fixture tests (PATH must be exact recovered source) |
| offline COMMAND ... | Forward to the installed offline CLI (offline must be first argument) |

Open before login. Login prints a four-minute token in a private interactive terminal; it does not modify the clipboard. Browser exchange creates an eight-hour maximum session; refresh retains it, new login or logout invalidates the previous originating token, and restart clears browser sessions. See [lifecycle guide](LOCAL_CLI_CANDIDATE.md).

## atlas-engine 1.0.0 (core)

- atlas-engine --journal PATH runs
- atlas-engine --journal PATH verify RUN_ID
- atlas-engine --journal PATH report RUN_ID
- atlas-engine --journal PATH events RUN_ID --after 0

Use an existing journal from the reference lab; these commands read/verify records and do not run an agent. A verified journal is not a proof of native evidence authenticity.

## atlas-engine-plan 0.1.1 (integration package)

- atlas-engine-plan measure --root ROOT
- atlas-engine-plan plan --root ROOT --manifest MANIFEST --facts FACTS --bindings BINDINGS --trust TRUST --approval APPROVAL --approved-digest DIGEST --base-wheel BASE_WHEEL --ske-wheel SKE_WHEEL --adv-wheel ADV_WHEEL --output OUTPUT

These are read-only experimental planning interfaces for the exact admitted fixture contract, not a general agent scanner. See the [historical integration contract and qualification](../packages/supervoid-integration/README.md). Planning eligibility does not authorize execution.

### Parallel local qualification instance (0.1.11)
Use exact global options **before** the subcommand, on **every** invocation:

```powershell
$cli = "C:\PATH\TO\builder\Scripts\atlas-dev.exe"
& $cli --instance phase1-qualification --portal-port 18766 verify-runtime --runtime-bundle RUNTIME.zip --runtime-sha256 APPROVED_SHA256
& $cli --instance phase1-qualification --portal-port 18766 init --runtime-bundle RUNTIME.zip --runtime-sha256 APPROVED_SHA256
& $cli --instance phase1-qualification --portal-port 18766 start
& $cli --instance phase1-qualification --portal-port 18766 status
& $cli --instance phase1-qualification --portal-port 18766 open
& $cli --instance phase1-qualification --portal-port 18766 login
```

`verify-runtime` performs integrity checks only; `init` creates an independent Docker project, image, database volume and ACL-protected local instance state. Stop and inspect on any refusal. The default CLI without instance flags remains bound to port 8766 and must not be used against the existing installation. Parallel deployment still requires Windows/Docker acceptance.
