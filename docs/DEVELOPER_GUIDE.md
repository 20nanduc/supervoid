# Developer workflow — 0.1.9 / Fix 08

**Private qualification candidate — HOLD.** Start with the [offline quickstart](OFFLINE_QUICKSTART.md). You can install the SDK into a separate application environment and review four historical fixtures without Docker, a model or a network. No existing ADK installation is required.

## Choose your workflow

| Goal | Route | Qualification limit |
| --- | --- | --- |
| Learn the assessment result format | Install the four private SDK wheels; run demo, report and explain | Historical synthetic fixtures only |
| Understand native integration | Follow the [reference lab](../examples/native_review_lab/README.md) in a separate directory | Fixed deterministic SQLite workflow; no LLM, LangGraph or OS sandbox |
| View verified fixture evidence in a portal | [Integrated owner acceptance](INTEGRATED_ACCEPTANCE.md), then explicit fixture transfer | SQLite HTTP lab tested; PostgreSQL, Windows deployment and visual browser acceptance still open |
| Assess your independently developed agent | [Native integration contract](NATIVE_INTEGRATION.md) | Not authorized or qualified in this candidate |
| Review existing core records | Installed atlas-engine CLI with an explicit journal path | Reads records; does not launch tests |
| Inspect planning input | Installed atlas-engine-plan CLI | Read-only experimental planner; no execution authorization |

## Developer journey

1. Obtain the private candidate archive and its independently supplied SHA-256. Verify before extraction. Keep source, virtual environment, application, fixture workspace and platform private state separate.
2. Install the four hash-pinned SDK wheels. Use the quickstart commands to reproduce the historical reports.
3. Learn to interpret the expectation, observed facts, evidence references, coverage and recovery using [Reporting](REPORTING.md).
4. If qualifying the integrated platform, use a separate fresh Windows environment and the seven-wheel installation procedure. Initialize once, start, open the browser, then request the login token. Create a portal project and retain its server UUID; it is different from your offline workspace project ID.
5. Transfer only a verified synthetic fixture through the documented command. Compare local and portal evidence and verify persistence as part of the owner acceptance procedure.
6. For a future independent agent, first establish an ordinary native baseline and explicit application security expectation. Define the approved isolated state, adapter, examiner, authority and budgets. Do not dispatch until Fix 08 admission and containment qualification is complete.
7. Revoke the session and stop the platform, keeping the volume. Never place provider keys in code, URLs, terminal history or reports.

See [CLI reference](CLI_REFERENCE.md), [architecture](ARCHITECTURE.md), [release gates](RELEASE_READINESS.md) and [testing](TESTING.md). A successful installation, fixture PASS or healthy portal is not an application security verdict.
