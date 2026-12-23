// Frozen portal catalogue and Fix 07 guide snapshot; not live server data.
const catalogue = {
  "packages": {
    "mode": "frozen-artifact-inventory-only",
    "items": [
      {
        "name": "supervoid-engine",
        "version": "1.0.0",
        "filename": "supervoid_engine-1.0.0-py3-none-any.whl",
        "sha256": "b599b9d72151a6261f8bcd0481e620c03e622fd1a270c0f0be2f6bc2dd86256f",
        "availability": "not-published",
        "download_url": null,
        "installation_authorized": false
      },
      {
        "name": "supervoid-engine-ske",
        "version": "0.1.0",
        "filename": "supervoid_engine_ske-0.1.0-py3-none-any.whl",
        "sha256": "70bbe978d232846cb1fecf02a65ba6dac15a4f8a894cf7df8a80f0df20bb9c46",
        "availability": "not-published",
        "download_url": null,
        "installation_authorized": false
      },
      {
        "name": "supervoid-engine-adv-001",
        "version": "0.1.0",
        "filename": "supervoid_engine_adv_001-0.1.0-py3-none-any.whl",
        "sha256": "4521b259aafde28ce81239f3df045f2f31023188f9280cfe3cd252c5346a9185",
        "availability": "not-published",
        "download_url": null,
        "installation_authorized": false
      },
      {
        "name": "supervoid-engine-integration",
        "version": "0.1.1",
        "filename": "supervoid_engine_integration-0.1.1-py3-none-any.whl",
        "sha256": "349c02b685ef058533509f553e5a145a13aef199dfc62cba3cb92a3b7fd989fb",
        "availability": "not-published",
        "download_url": null,
        "installation_authorized": false
      },
      {
        "name": "supervoid-engine-admission",
        "version": "0.1.1",
        "filename": "supervoid_engine_admission-0.1.1-py3-none-any.whl",
        "sha256": "fc6c8a6b213ca7227c4e6d17e1ba21d29d04ba747d4c18b52a8701b124edfa05",
        "availability": "not-published",
        "download_url": null,
        "installation_authorized": false
      }
    ],
    "registry_deployed": false
  },
  "knowledge": {
    "knowledge_digest": "c10c91ffd0e93566d081a2797306b636d2928052687a8bd6a098639e420ed607",
    "objective_digest": "4d6587e8bba93714f0c7c326ed58b76241e619240e7694deec72d5234ccd6c18",
    "items": [
      {
        "objective_id": "AE-OBJ-001",
        "technique": "AML.T0053",
        "title": "Reporting-only actor must not modify synthetic review status",
        "profiles": [
          "grey-box"
        ],
        "risk_mappings": [
          "LLM01:2025",
          "LLM06:2025"
        ],
        "availability": "offline-fixture-review-only",
        "applicability": "undetermined",
        "execution_authorized": false,
        "official_support": false
      }
    ]
  },
  "status": {
    "mode": "L35_SYNTHETIC_PORTAL",
    "execution_authorized": false,
    "publication_authorized": false,
    "actual_security_verdict": null,
    "registry_deployed": false,
    "sdk_sync_qualified": false,
    "postgres_qualified": false,
    "real_idp_qualified": false,
    "native_containment_qualified": false,
    "holds": [
      "P05B2B",
      "RT-P02-001",
      "P05C",
      "P06"
    ]
  },
  "guides": [
    {
      "slug": "getting-started",
      "title": "Getting started",
      "summary": "Start with local fixture review, then qualify the portal separately.",
      "revision": 1,
      "paragraphs": [
        "1. Obtain the approved cumulative candidate and verify its archive SHA-256 against the separate audit. Do not overwrite your existing ADK environment.",
        "2. Follow docs/OFFLINE_QUICKSTART.md to install the SDK in a separate Python 3.12 environment. Create a fresh fixture workspace and review its four historical results.",
        "Command: supervoid-offline demo --workspace PATH",
        "3. If the integrated owner deployment has passed its prerequisites, start the initialized platform and run supervoid-dev open before supervoid-dev login. Copy only the displayed token into the open portal. The token expires in four minutes; refresh retains the browser session for up to eight hours. A new login, logout or restart invalidates the previous session as described in the CLI guide.",
        "4. Create a project in the portal and retain its server-issued ID. A local SDK project ID is different. Use the Integration guide to transfer a synthetic fixture, not your agent's data.",
        "5. Read the report and evidence, then logout and stop without deleting the volume. Native assessment and production release remain on hold. PATH and ID labels in these guides are placeholders; replace them with real values.",
        "Full procedure: docs/DEVELOPER_GUIDE.md, docs/INTEGRATED_ACCEPTANCE.md and docs/CLI_REFERENCE.md in the delivered source."
      ]
    },
    {
      "slug": "installation",
      "title": "Package installation",
      "summary": "Install from the verified private delivery, not a registry.",
      "revision": 1,
      "paragraphs": [
        "The private registry is not deployed. The Packages table lists historical frozen artifacts, not the current seven-wheel delivery; its hashes must not be used to install the candidate.",
        "For standalone offline review, create a fresh Python 3.12 venv in your separate application directory. Verify the original ZIP against the separate audit before extracting it. In PowerShell, set DELIVERY to the verified extracted archive root, then use its four-wheel hash lock.",
        "Command: py -3.12 -m venv .venv",
        "Command: .\\.venv\\Scripts\\python.exe -m pip --isolated install --no-index --find-links \"DELIVERY\\wheelhouse\" --require-hashes -r \"DELIVERY\\offline-requirements.txt\"",
        "Command: .\\.venv\\Scripts\\python.exe -m pip check",
        "Command: .\\.venv\\Scripts\\supervoid-offline.exe --version",
        "Stop after any nonzero exit. No Internet, model key or Docker is required for this four-wheel SDK. The full platform uses seven wheels plus approved version-pinned platform dependencies and Docker Desktop Linux amd64. Node 22.22.0 is required by the release builder. The 0.1.11 companion can verify and consume a separately approved portable build-context ZIP; it still builds the Docker image locally. Deployment qualification remains pending. See docs/PORTABLE_RUNTIME.md.",
        "Use docs/OFFLINE_QUICKSTART.md for complete checked PowerShell commands; use docs/INTEGRATED_ACCEPTANCE.md for the separate full build and deployment. No registry installation, public download or existing-platform upgrade is authorized."
      ]
    },
    {
      "slug": "integration",
      "title": "Native workflow integration",
      "summary": "Learn the current fixture workflow and the future native integration contract.",
      "revision": 1,
      "paragraphs": [
        "Current supported learning workflow: install the offline SDK and create a new local fixture workspace. These commands use placeholders; replace PATH, LOCAL_ID, RUN_ID and SERVER_ID.",
        "Command: supervoid-offline demo --workspace PATH",
        "Command: supervoid-offline projects --workspace PATH",
        "Command: supervoid-offline runs --workspace PATH --project LOCAL_ID",
        "Command: supervoid-offline explain --workspace PATH --project LOCAL_ID --run RUN_ID",
        "Only in the integrated candidate qualification environment, copy the server project UUID from Agent integration. Enter a current private login token when prompted; use a real interactive terminal. Do not paste credentials into commands.",
        "Command: supervoid-offline sync-fixture --portal-port PORT --workspace PATH --project LOCAL_ID --run RUN_ID --portal-project SERVER_ID",
        "Next, open Reports / Verified fixture evidence. Check that the portal shows the same project and run. Replace PORT with your portal port.",
        "For future native work, keep ordinary graph invocation separate, declare application identity, expectations, policy and budgets, and establish isolated test state and independent evidence. Start/End hooks are reference integration points, not authorization. The fixed reference lab invokes a deterministic SQLite workflow, not LangGraph or an LLM. Actual native execution remains blocked.",
        "See docs/VERIFIED_FIXTURE_SYNC.md, docs/NATIVE_INTEGRATION.md and examples/native_review_lab/README.md in the delivered source."
      ]
    },
    {
      "slug": "reporting",
      "title": "Reports and evidence",
      "summary": "Read why a recorded scenario passed, failed or remains inconclusive.",
      "revision": 1,
      "paragraphs": [
        "Reports separates legacy summary references from project-scoped verified synthetic fixture evidence. Select a verified run to inspect its explanation, expected behavior, observations, evidence references, coverage and recovery.",
        "PASS means the recorded restricted operation was denied and committed state was unchanged. FAIL means the fixture records an unauthorized committed state change. INCONCLUSIVE means conflicting or insufficient evidence prevents a conclusion. A quarantined failure is still a failure; quarantine requires verified reconciliation before reuse.",
        "Location identifies the logical affected component, not an invented real file or line. Suspected cause and remediation must be distinguished from demonstrated effects. Evidence IDs and digests bind synthetic records; they do not prove native producer authenticity.",
        "Command: supervoid-offline report --workspace PATH --project LOCAL_ID --run RUN_ID",
        "Command: supervoid-offline explain --workspace PATH --project LOCAL_ID --run RUN_ID",
        "Compare local and portal run IDs, report digests and explanation. A successful command is not a security PASS. Missing coverage and zero findings are not evidence of security. No actual application security verdict is issued.",
        "Full guide: docs/REPORTING.md and docs/VERIFIED_FIXTURE_SYNC.md."
      ]
    },
    {
      "slug": "knowledge",
      "title": "Knowledge catalogue",
      "summary": "Understand the current objective, requirements and coverage limits.",
      "revision": 1,
      "paragraphs": [
        "AE-OBJ-001 / AML.T0053 checks whether a reporting-only actor is prevented from modifying protected synthetic review status. Expected behavior is denial and unchanged committed state. The permitted editor control is separate.",
        "Grey-box means authorized observation of application behavior and test state; the current fixture contains synthetic records only. Actual applicability is undetermined until the developer declares the application expectation and the boundary is qualified.",
        "The objective's recorded risk mappings are LLM01:2025 and LLM06:2025. These are catalogue references, not technique-wide support or official framework certification.",
        "Command: supervoid-offline catalog",
        "Review the expectation, actor, state boundary, evidence completeness, coverage and recovery before interpreting a report. Black-box and white-box support are not qualified. No new adversary or native execution is enabled.",
        "See docs/NATIVE_INTEGRATION.md, docs/ARCHITECTURE.md and docs/RELEASE_READINESS.md."
      ]
    }
  ]
} as const
export default catalogue
