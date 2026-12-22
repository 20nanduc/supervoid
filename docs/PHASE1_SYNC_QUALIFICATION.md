# Phase 1 synchronization correction — 0.1.13

This candidate corrects destination selection for synthetic fixture transfer. The offline SDK 0.1.3 requires an explicit `--portal-port` for `sync-fixture`. The developer companion 0.1.13 pins that SDK. Only IPv4 loopback is supported. The selected port is a routing choice, not proof of server identity. Confirm the portal and its server-issued project ID before entering a token.

The CLI refuses missing or out-of-range ports before requesting a token. Existing enrollment, project scoping, packet verification and synthetic-only restrictions remain in force. No native execution or actual security verdict is enabled.

See [verified fixture transfer](VERIFIED_FIXTURE_SYNC.md) for the workflow. The explicit port must match the intended portal. A new build, fresh isolated instance and live Windows/PostgreSQL/browser acceptance are required for this candidate. Existing instances and volumes must be preserved. No in-place upgrade is qualified.

The prior 0.1.12 Windows tests and browser observations remain historical evidence for that version. The current correction has in-process and loopback test evidence only. Independent developer integration, authentic native evidence and release remain on HOLD.
