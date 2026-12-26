# Supervoid

**Working candidate 0.2.1rc2** · [Run the single-objective review lab](docs/I01.md). This is the entry point for the local reference exercise. The installation notes below describe the previous development release.

Supervoid is a local, developer-first agent security assessment research
candidate. Version 0.2.0 supports historical synthetic evidence review and an
optional local portal. Independent native agent assessment is not qualified.

## Start here

For the current first-target plan and its open gaps, see the [developer workflow audit](docs/DEVELOPER_WORKFLOW_AUDIT.md).

1. [Install from GitHub](docs/PRIVATE_GITHUB_INSTALL.md) using Python 3.12 and
   the eight bundled internal wheels.
2. [External developer guide](docs/SUPERVOID_ONBOARDING.md) explains the
   objective, prerequisites, local example and limits.
3. [Known issues](docs/KNOWN_ISSUES.md) records the offline demo blocker.
4. [Portable runtime](docs/PORTABLE_RUNTIME.md) explains the separately
   delivered bundle required for the optional portal.
5. [Native integration readiness](docs/NATIVE_INTEGRATION.md) describes the
   requirements for future qualification of your own agent.

## Repository

| Directory | Purpose |
| --- | --- |
| `supervoid-core` | Core contracts and assessment components |
| `supervoid-backend` | Portal API and migrations |
| `supervoid-frontend` | React portal |
| `supervoid-platform` | Local Docker platform |
| `packages` | Component sources and CLI entry point |
| `release/wheelhouse` | Eight internal release wheels |
| `examples/native_review_lab` | Fixed synthetic reference lab |

Python distribution names, import names and CLI names serve different roles.
Use the installed `supervoid` or `supervoid-offline` commands shown in the
developer guide. Historical documents may retain earlier identifiers.

Run `py -3.12 -I -B .\verify_candidate.py` from the checkout to check layout
and wheel hashes. Compare the commit and artifact hashes with values from the
release owner through a trusted channel. Inventory checks alone do not
authenticate the publisher.

See [testing](docs/TESTING.md) and [release readiness](docs/RELEASE_READINESS.md)
for engineering qualification details. Public distribution rights and license
selection remain pending. See [license status](LICENSE_PENDING.md).
