# Installed command reference

Use the executables in the Python 3.12 virtual environment from the
[GitHub installation](PRIVATE_GITHUB_INSTALL.md). Run `--help` for exact
arguments. Stop on nonzero exit and preserve existing state.

## Supervoid

| Command | Purpose |
| --- | --- |
| `supervoid --version` | Entry package version |
| `supervoid versions` | Installed internal package versions |
| `supervoid catalog` | Pinned objective and availability |
| `supervoid verify-runtime --runtime-bundle ZIP --runtime-sha256 DIGEST` | Verify a separately delivered runtime |
| `supervoid pack-runtime --build-context BUILD --output ZIP` | Release-owner packaging of a qualified build context |
| `supervoid --instance NAME --portal-port PORT init --runtime-bundle ZIP --runtime-sha256 DIGEST` | Initialize a fresh named instance |
| `supervoid --instance NAME --portal-port PORT start` | Start the same instance |
| `supervoid --instance NAME --portal-port PORT status` | Inspect instance status |
| `supervoid --instance NAME --portal-port PORT open` | Open the local portal |
| `supervoid --instance NAME --portal-port PORT login` | Issue a private short-lived token |
| `supervoid --instance NAME --portal-port PORT logout` | Revoke the originating token |
| `supervoid --instance NAME --portal-port PORT stop` | Stop while preserving the database volume |

NAME, PORT, ZIP, BUILD and DIGEST are placeholders. Repeat instance and port
before the subcommand on every lifecycle invocation. Follow
[Portable runtime](PORTABLE_RUNTIME.md) before initialization.

## Offline fixture review

| Command | Purpose |
| --- | --- |
| `supervoid-offline catalog` | Inspect the fixture catalogue |
| `supervoid-offline demo --workspace PATH` | Create a new workspace with four historical fixtures |
| `supervoid-offline projects --workspace PATH` | List local project IDs |
| `supervoid-offline runs --workspace PATH --project ID` | List scoped runs |
| `supervoid-offline report --workspace PATH --project ID --run ID` | Read canonical report |
| `supervoid-offline explain --workspace PATH --project ID --run ID` | Read the explanation |
| `supervoid-offline sync-fixture --workspace PATH --project ID --run ID --portal-project SERVER_ID --portal-port PORT` | Transfer verified synthetic evidence to the selected local portal |

The 0.2.0 demo is blocked by a schema pin mismatch in the bundled wheel. Stop on REFUSED and preserve the workspace. The release owner must qualify a corrected release before the demo and transfer walkthrough can proceed.

IDs are obtained from preceding commands. Local and portal project IDs differ.
See [the walkthrough](SUPERVOID_ONBOARDING.md). There is no qualified native
agent execution command.
