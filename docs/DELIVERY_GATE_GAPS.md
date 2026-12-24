# Candidate delivery gate gaps

This record applies to the staged development candidate after the increment 17
changes. It does not change any release gate or authorize a new runtime bundle.
The Windows increment 17 disposable API/database experiment passed with test
identities; it was not a production migration or an external agent assessment.

## Current release profile is for an earlier source snapshot

`tools/build_local.py` requires exactly 44 backend source files and 124 backend
tests. It explicitly runs five frontend test files and requires 55 frontend
tests. The staged backend snapshot now contains 61 files and its backend suite
ran 187 tests. The frontend now has six test files; the new knowledge-view
suite adds three tests, for 58 in the local diagnostic run. Counts reflect this
specific tree and must be re-evaluated whenever files or tests change.

The installed companion's `verify_build` also requires 44 backend files and 55
frontend tests, and its container regression expects 124 backend tests. The
existing `tools/test_runtime_receipt.py` currently fails at its 44-file
assertion against this candidate. Thus a source-only frontend build is not a
qualified runtime build, and the earlier I01 runtime bundle does not contain
these newer changes.

## Required work before delivery

1. Define an explicit, versioned candidate build profile with reviewed source
   inventory, test registration, expected results and receipt semantics. Every
   added test must be included; do not silently weaken the previous profile.
2. Update and version the builder, companion source and released wheel as a
   coherent set. Verify both the earlier profile's intended behavior and the
   new profile, including tampering, missing files, skipped tests, mismatched
   receipts and wrong wheel versions. Preserve independent publisher and bundle
   integrity checks.
3. Run a clean Windows build with the required Node version and Python
   environment, then verify runtime packing, initialization and browser
   behavior on a fresh isolated instance. Do not upgrade or delete an existing
   volume during the trial.
4. The experimental objective preview remains opt-in and unavailable in the
   running container. Its `/api/v2` path is outside the current browser cookie's
   `/api/v1/` path and outside the container route allowlist. Resolve API
   versioning, authentication, CSRF/origin gating and contract tests together
   before exposing it; do not broaden the transport gate merely to make the
   preview respond.

Assessment persistence still requires a qualified identity/credential boundary,
production migration and recovery. Neither the session-login trial nor this
record constitutes an actual agent assessment or a production release.

## Foundation 18 profile candidate

A new `foundation-18-v1` profile has been implemented as a development
candidate. Its frozen backend path inventory and registered frontend test files
bind this snapshot to 187 backend and 58 frontend tests. The builder refuses
unregistered or missing frontend tests and a changed backend inventory. The
updated companion validates this explicit profile and still accepts the earlier
unmarked receipt under the original 44-file/55-test checks. Container
regression uses the test count associated with the verified profile.

The companion is version `0.1.18` and the entry package is `0.2.1rc2`; they
must be installed together in a **new** environment. Keep the `0.1.17`
environment for managing any instance it initialized. An upgrade of an
existing instance has not been qualified. The new profile and wheels have local
synthetic tests only until a clean Windows build, runtime packaging and fresh
instance qualification pass. The profile detects inventory drift; independent
release-origin authentication is still required.
