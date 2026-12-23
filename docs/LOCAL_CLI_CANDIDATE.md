# Local developer CLI — 0.1.9 authentication, offline SDK and evidence reporting correction candidate

The portable Windows candidate no longer uses historical patch paths or a fixed owner database identifier. The delivery contains seven private wheels and tooling to build a portal context from source; the build context is an explicit input to first initialization. Subsequent installed CLI lifecycle commands use per-user protected state, not the source tree. Docker Desktop Linux amd64 is the target for this stage; other platforms and remote hosting are not yet claimed.

The first build requires Python 3.12, the platform's pinned dependencies, Node 22.22.0, and Docker. Prepare wheels with tools/build_wheels.py --frozen-wheelhouse pointing at the verified candidate wheelhouse and the portal context with tools/build_local.py --wheels pointing at the wheel output (or the extracted candidate root), into separate external directories. Install all seven local wheels together after installing the platform's dependency pins. Then use:

    atlas-dev init --build-context <generated-build-output>
    atlas-dev start
    atlas-dev open
    atlas-dev login
    atlas-dev logout
    atlas-dev status
    atlas-dev stop

Initialization generates a new cluster and identity. Do not import a historical volume or secrets; the legacy environment must release port 8766 first. Open the fixed loopback portal, then run login in a private interactive terminal. Copy the displayed four-minute login token into the form. The command does not change the clipboard. Do not record, redirect or share the credential. The portal exchanges it for an HttpOnly, SameSite=Strict, host-only browser session with an eight-hour absolute limit. Refreshing the page retains authentication; signing out invalidates the browser handle, CLI logout or a new CLI login revokes its originating token ID, and a portal restart clears all browser sessions. A login token can still be used with the existing short-lived bearer API until its expiry or CLI revocation. Token exchange is single-use within the running service; a restart clears both sessions and in-memory exchange state. This candidate is restricted to trusted local loopback HTTP; cookies are not port-scoped, and remote deployment requires TLS and a separate security review. The auth configure command reports the identity configured during initialization; it does not replace identities.

Use atlas-dev --adk <clean-source-root> qualify-fixtures to run offline synthetic fixture tests from recovered source. Actual native assessment and native report ingestion remain on hold; verified synthetic fixture transfer has a separate integrated candidate contract. This is a candidate local workflow, not a public release. The Windows Docker lifecycle must pass live owner acceptance before it is called qualified.

The Windows CLI isolates the built-in PowerShell module path and probes the Security module before creating or changing private state. This preflight is local and read-only.

This is a **source candidate**, not an upgrade instruction for an existing initialized R5 platform. Do not replace the running image, receipt or private state until the versioned upgrade path and Windows/browser acceptance have been qualified.

For source-independent historical evidence review, see [Offline developer quickstart](OFFLINE_QUICKSTART.md).

Authenticated fixture transfer is integrated in the new candidate source; see [Verified fixture sync](VERIFIED_FIXTURE_SYNC.md). Real PostgreSQL and Windows deployment remain unqualified; see [Integrated owner acceptance](INTEGRATED_ACCEPTANCE.md).

The Phase 1 companion 0.1.11 additionally supports the [portable runtime context](PORTABLE_RUNTIME.md) route without a developer-side Node build; other lifecycle behavior is unchanged.
