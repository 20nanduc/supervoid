# Offline fixture quickstart

Install the eight bundled wheels using [GitHub installation](PRIVATE_GITHUB_INSTALL.md).
Then follow [section 5 of the external developer guide](SUPERVOID_ONBOARDING.md#5-review-a-local-example)
to create a new workspace and inspect a report.

**Known issue in 0.2.0** — the bundled demo refuses because the installed schema hash differs from its pin. Preserve the workspace and obtain a corrected, qualified release before proceeding. Do not edit the pin.

No Docker, model key or portal is required for local fixture review after
installation. The demo uses pinned historical synthetic evidence. The actual
application security verdict remains unset. A successful command indicates
that the operation completed, not that an agent is secure.

For optional portal transfer, follow [Verified fixture transfer](VERIFIED_FIXTURE_SYNC.md).
