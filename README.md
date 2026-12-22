# Supervoid

Supervoid is a local, developer-first agent security assessment research platform.
The current candidate demonstrates a synthetic review workflow. It has no qualified
native assessment of an independent application.

## Repository

- `supervoid-core` contains the assessment core.
- `supervoid-backend` contains the portal API and migrations.
- `supervoid-frontend` contains the React portal.
- `supervoid-platform` contains local deployment infrastructure.
- `packages` contains component source and the Supervoid CLI entry point.
- `release/wheelhouse` contains the eight qualified internal wheels.

The internal Python distributions and import names retain their Atlas identities
for compatibility with the qualified wheels. Directory names do not change
Python package identities. Historical evidence retains its original identifiers.

## Start here

Read [the developer guide](docs/SUPERVOID_ONBOARDING.md), [GitHub installation](docs/PRIVATE_GITHUB_INSTALL.md),
[architecture](docs/ARCHITECTURE.md), [testing](docs/TESTING.md) and
[the Phase 1 checklist](PHASE1_CHECKLIST.md).

Run `python -I -B verify_candidate.py` to check layout and release wheel hashes.
This check does not authenticate the repository or qualify a deployment.

GitHub installation currently requires the bundled internal wheels and a source checkout. See the installation guide for the exact steps.

The repository is a release candidate. Public distribution rights and license
selection remain to be confirmed. See LICENSE_PENDING.md.
