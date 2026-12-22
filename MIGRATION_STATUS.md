# Supervoid naming migration — source draft

This is an unqualified migration workspace. Do not publish or install as a release.

Active source identifiers and paths were mechanically migrated. Historical
documents and Stage 9 wheel bytes are preserved for comparison in
stage9-reference-release. These wheels cannot satisfy the renamed dependencies.

The original build scripts enforce frozen Stage 9 hashes and source identity.
They require a versioned migration verifier and new wheel assembly before use.
Review CLI naming, runtime identity strings, imports, package metadata, test
fixtures, provenance mappings and database compatibility. Rebuild wheels and
run full Windows, container and browser qualification before publication.

Local draft checks: eight wheels built, pip check passed in a system-site-packages venv, CLI version and versions passed, four entry tests and 58 companion tests passed. This is not a clean environment or Windows qualification. The build and release verification scripts still require migration.

Stage 10 draft: tools/verify_migrated_sources.py verifies all eight wheel payloads against migrated sources. Legacy build and runtime tooling remains unqualified.

Stage 11: build_wheels.py builds all eight renamed distributions in an external directory. Local wheel build and source comparison passed. Full portal build and Windows qualification remain pending. Wheel hashes may vary on rebuild. Use the included release inventory for this candidate.
