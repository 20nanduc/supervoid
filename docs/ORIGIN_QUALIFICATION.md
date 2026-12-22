> **Historical 0.1.12 and earlier record.** For the current candidate see [Phase 1 synchronization qualification](PHASE1_SYNC_QUALIFICATION.md). Do not apply the historical commands to existing installations.

# Phase 1 origin guard correction — 0.1.12

**Candidate; live Windows/Docker/browser acceptance remains HOLD.** A fixed frontend origin blocked the previously qualified instance at port 18766. The corrected application accepts `http://127.0.0.1:<port>` for ports 1024–65535; the container independently enforces the selected exact Host and Origin. No remote address or alternate host is supported. Existing authorization, instance and database boundaries remain unchanged.

The old 0.1.11 bundle has 52 frontend tests and is refused by the 0.1.12 build-receipt gate, which requires 53. Build a new 0.1.12 context using the release tools; do not use earlier image or bundle bytes for acceptance. The 0.1.12 companion uses a distinct image tag but cannot safely replace an already initialized 0.1.11 instance in place: its receipt binds the old image. A migration/upgrade path remains unqualified. For non-destructive acceptance, use a fresh explicitly named instance and free port, retaining both existing volumes, private states and Docker resources. A candidate is not an authorized upgrade of either instance.

The browser must be tested at 8766 and the new chosen qualification port using matching instance tokens, including login, reload, logout, origin refusal and distinct cookies. Credential, project and persistence isolation must be verified by actual Windows/Docker/browser testing; component tests do not substitute. Never post tokens or private state.

**Known separate blocker:** `atlas-offline sync-fixture` currently targets port 8766 and has not been adapted for a named instance. Do not point it at another instance or infer report synchronization qualification. Native assessment and actual report ingestion remain on hold. Private/public registry selection is deferred.
