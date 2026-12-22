# Portable local runtime context — Phase 1 development candidate

The installed atlas-dev 0.1.11 companion can transport a previously qualified local portal build context. It does not publish a package, provide an image, run an agent or establish deployment qualification.

## Release builder (not the application developer)

Verify the exact cumulative source and wheels. Use the pinned Node and Python environment, and run tools/build_local.py as described in the integrated acceptance guide. Only after its full gate passes, use the installed 0.1.11 companion:

    atlas-dev pack-runtime --build-context BUILD --output RUNTIME.zip

Record the SHA256 through the independent approved delivery channel. Deliver the runtime context ZIP, exact package wheels and dependency requirements, and installation documentation separately from the source repository. The ZIP contains only the generated context (including required container code, approved wheels and built frontend) and its build receipt. It does not contain private platform state, credentials, database volumes, or the builder's frontend dependency tree. A digest is integrity, not authorization: the expected digest must be independently obtained from the approved release owner.

## Application developer (fresh environment only)

Install the verified seven-wheel candidate in a fresh Python 3.12 environment with approved pinned platform dependencies. Set PATH to the installed atlas-dev executable or invoke its exact path. No Node or React build is needed when using a qualified bundle. Docker Desktop Linux amd64, the pinned postgres image and access to the approved base image and platform Python dependencies are still required: the existing initialization builds and tests the Docker image locally. This is not a fully offline image installer.

    atlas-dev verify-runtime --runtime-bundle RUNTIME.zip --runtime-sha256 AUDITED_DIGEST
    atlas-dev init --runtime-bundle RUNTIME.zip --runtime-sha256 AUDITED_DIGEST
    atlas-dev start
    atlas-dev open
    atlas-dev login

Replace placeholders; stop on any nonzero exit. Do not compute a digest from an untrusted ZIP and treat it as approval. Verification refuses unsafe paths, duplicate/case-colliding members, excess size, invalid receipt/inventory and digest mismatch. The temporary extracted context is removed after verification or initialization. The existing Windows ACL, Docker endpoint, port, fresh-state, image, regression, cluster and receipt checks remain in force. No migration, override, or deletion of existing initialized state is authorized. Default project and port remain unchanged for legacy compatibility. To install another isolated instance alongside the existing portal, every lifecycle invocation MUST include the same validated options, e.g. `atlas-dev --instance phase1-qualification --portal-port 18766 init --runtime-bundle RUNTIME.zip --runtime-sha256 AUDITED_DIGEST`; subsequently `atlas-dev --instance phase1-qualification --portal-port 18766 start`, `status`, `login`, `open`, `logout`, `stop`. Do not invoke unqualified default `init`, `start` or `stop` in an occupied legacy deployment. A custom instance receives its own Docker project, private state and secrets, image tag, database volume, browser URL and localhost Host/Origin gate. Mismatched instance names or ports fail closed; a single command's flags are not persisted into future shell invocations. The actual Windows Docker coexistence test is pending. Follow the integrated acceptance guide for controlled stop/logout and persistence tests.

## Current limits

The transport and CLI dispatch have component tests. Actual runtime bundle creation from the pinned production frontend build, Windows ACL/Docker deployment, PostgreSQL and browser acceptance remain pending. No production runtime bundle is supplied until that build succeeds. Native assessment, actual evidence ingestion and report synchronization remain on hold. Registry choice/publishing is explicitly deferred to MVP Phase 2.
