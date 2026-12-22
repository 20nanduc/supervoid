# Supervoid developer guide

## Install

Start with the [GitHub installation guide](PRIVATE_GITHUB_INSTALL.md). It
creates a Python 3.12 virtual environment, installs the eight bundled wheels,
and checks the Supervoid CLI. The Supervoid packages and
`supervoid-offline` command remain available for compatibility. Use the installed
CLI from that environment for the steps below.

The local portal needs Docker Desktop with Linux containers. Use the runtime bundle and its separately supplied SHA-256. Initialize a fresh named instance with a free loopback port. Use the same instance name and port for start, status, open, login, logout and stop. Stop preserves the database volume.

## Set up a project

Open the portal, issue a login token using the local CLI, and enter it in the browser. Keep tokens private. Create a project and retain its portal project ID. Open Agent integration for the current steps. The local workspace ID and portal project ID identify different records.

## Review an example

Create a new directory path for the workspace. Replace WORKSPACE, LOCAL_ID and RUN_ID below with your own values. Read the IDs from the preceding command output.

    supervoid-offline demo --workspace WORKSPACE
    supervoid-offline projects --workspace WORKSPACE
    supervoid-offline runs --workspace WORKSPACE --project LOCAL_ID
    supervoid-offline explain --workspace WORKSPACE --project LOCAL_ID --run RUN_ID

To transfer the example, use the portal project ID and the actual port of your instance.

    supervoid-offline sync-fixture --workspace WORKSPACE --project LOCAL_ID --run RUN_ID --portal-project SERVER_ID --portal-port PORT

Enter the current token at the private prompt. Open Reports to review the example. Fixture results describe synthetic evidence. Owner-submitted references have unverified provenance. Neither establishes your agent's security.

## Assessment readiness

Open Assessments to see the current objective and missing prerequisites. AE-OBJ-001 concerns review status. Native assessment is unavailable in this candidate. Application integration, permissions, isolated state and independent evidence need qualification before execution.

## Read a report

Read the expected behavior, observations, scope, coverage and recovery. Check evidence references and report digest. Review the affected component and recommended action. A source location may be unknown. A reported PASS applies only to the stated evidence and scope.

## Troubleshooting

- If installation fails, check Python 3.12, wheel hashes and the requirements supplied with the candidate.
- If initialization refuses, check the instance name, free port, Docker availability and CLI error. Preserve existing state.
- If login fails, request a fresh token in the same instance and enter it privately.
- If a report is missing, check the portal project ID, port and transfer result. Review history before retrying an uncertain submission.
- If the portal is stopped, start the same instance. Never delete its volume to recover a report.

## Update and rollback

Keep the previous verified package, runtime bundle and database backup. Use a new qualification instance to test a candidate. An in-place upgrade and database rollback require separate qualification. Preserve the old instance until recovery has been verified.
