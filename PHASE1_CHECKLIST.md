# Supervoid Phase 1 release checklist

## Evidence and scope
- [x] Windows 0.1.14 installation and source-free startup (owner logs)
- [x] Project creation, persistence and switching (owner confirmation)
- [x] Developer documentation deployed (owner log, provisional acceptance)
- [x] Stage Supervoid root and visible UI branding in a separate workspace copy
- [x] Build staged frontend locally
- [x] Windows build and visible logo/name reviewed (owner confirmation)
- [ ] Review remaining visible labels
- [ ] Inventory and migrate Python distribution names, imports, entry points, dependencies and CLI together
- [ ] Update build tools, runtime configuration, tests, guides and examples for new identities
- [ ] Preserve historical report identifiers, AE-OBJ-001 and AML.T0053
- [ ] Run full backend, frontend, integration and compatibility regressions
- [ ] Audit source ownership, secrets, dependencies and release permissions
- [ ] Prepare private GitHub repository and tagged release
- [ ] Verify clean private Git installation and offline wheel installation
- [ ] Verify developer website and manual integration walkthrough
- [ ] Record independent developer acceptance and remaining issues
- [ ] Review public release rights, licenses, package name availability and security reporting
- [ ] Obtain public release approval
- [ ] Publish public GitHub and PyPI releases and verify clean installation

## Current change
The staged frontend and guide use Supervoid branding. Technical package names and CLI remain unchanged until the coordinated migration. The frontend build passed using existing local dependencies. No GitHub or PyPI publication has occurred. The staged source combines the product integration copy with the onboarding UI and documentation update. Full integration qualification remains open.

## Guardrails
Keep old installations and report provenance intact. Preserve offline support and framework independence. Public release requires clearance of confidential material and rights. Record exact artifact hashes and test results at each gate.

## Entry package migration
- [x] Built supervoid 0.1.0 entry wheel locally
- [x] Two CLI forwarding tests passed with source dependencies
- [ ] Qualify installed entry wheel with complete legacy dependencies
- [ ] Integrate entry wheel into release build and private Git delivery
- [ ] Decide future internal package migration after compatibility review

## Private GitHub delivery
- [x] Stage 4 Windows clean wheel installation passed (owner log)
- [x] Private repository candidate and release wheels prepared
- [ ] Review candidate for confidential content and ownership
- [ ] Create private GitHub repository and tag v0.1.1
- [ ] Upload approved release asset and checksum
- [ ] Verify authenticated Git installation on Windows
- [ ] Complete independent developer walkthrough
- [ ] Review public release rights and package names before publication

## Folder naming candidate

- [x] Rename four product directories and six component directories.
- [x] Preserve qualified distribution names, imports and wheel bytes.
- [x] Update build path resolution and repository layout verification.
- [ ] Run Windows full build and regression on this candidate.
- [ ] Review remaining active documentation paths and compatibility.
- [ ] Decide future Python distribution migration separately.
- [ ] Confirm public distribution rights and license.
- [ ] Commit, push, tag and test clean GitHub installation.
- [ ] Complete independent developer walkthrough.

Qualification notes
- Layout and eight wheel hashes checked locally.
- Five frozen wheel source comparisons and 15 refusal checks passed locally.
- Existing documentation verification fails with portal guide content drift on both HF01 and this candidate. Resolve before release.
- Full Windows build, portal acceptance and GitHub installation remain pending.
- Use the release directory as the build tool's wheel input.

## Stage 6 guide correction
- [x] Stage 5 Windows build: 124 backend and 55 frontend tests passed (owner log).
- [x] Correct two Integration guide entries for backend/frontend parity.
- [x] Check five guides, nine offline examples, fourteen lifecycle examples and 57 links locally.
- [x] Check layout, eight wheel hashes and five frozen sources locally.
- [ ] Repeat Windows build and documentation check for Stage 6.
- [ ] Browser acceptance, release review and GitHub delivery.

## Stage 7 runtime correction
- [x] Diagnose Stage 6 packaging refusal before initialization.
- [x] Align runtime receipt counts with 55 frontend tests and 44 backend files.
- [x] Use the companion Compose template in generated runtime context.
- [x] Build companion 0.1.15 and Supervoid entry 0.1.2 wheels.
- [x] Local companion tests and synthetic receipt round trip passed.
- [ ] Windows full build, runtime packaging and browser acceptance.
- [ ] Public release review and GitHub installation.

## Stage 8 initialization correction
- [x] Port collision refused before instance state creation (owner log).
- [x] Align container initialization test count with 124 backend tests.
- [x] Build companion 0.1.16 and entry 0.1.3 wheels.
- [ ] Windows initialization and browser acceptance.
- [ ] Public release review, GitHub delivery and clean installation.

## Stage 9 documentation correction

- [x] Stage 8 Windows initialization, health and authentication passed (owner log).
- [x] Portal login and two project creations and persistence confirmed by owner.
- [x] Developer Guide opened and reviewed by owner.
- [x] Audit entry package and legacy dependency names.
- [x] Document public GitHub checkout and exact-commit entry installation.
- [x] Document third-party dependency downloads and runtime prerequisites.
- [ ] Confirm Stage 8 project switching and exposed-token revocation.
- [ ] Review source ownership, secrets, license and public distribution rights.
- [ ] Commit and push the qualified candidate to the public repository.
- [ ] Verify fresh GitHub installation and record the commit.
- [ ] Complete independent developer walkthrough.
- [ ] Decide whether to migrate internal distribution names or publish to PyPI.

## Stage 11
- [x] Stage 10 Windows source verification (owner log).
- [x] Build eight renamed wheels locally.
- [x] Verify wheel payloads against migrated sources.
- [ ] Windows clean install and portal qualification.
- [ ] Final onboarding and GitHub delivery.
