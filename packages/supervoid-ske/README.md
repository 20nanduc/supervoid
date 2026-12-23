# ATLAS ENGINE — P02 Security Knowledge Engine 0.1.0

> **Historical qualification record:** The owner-specific patch and
> checkpoint procedures below describe earlier development qualification.
> They are retained for provenance, not as current installation instructions.
> For the consolidated local developer workflow, see
> [Local CLI guide](../../docs/LOCAL_CLI_CANDIDATE.md) and
> [Developer guide](../../docs/DEVELOPER_GUIDE.md).
> Historical acceptance does not authorize native assessment or publication.

Development candidate, 11 December 2026. Separate package; frozen base 1.0.0 unchanged.

## What is implemented
Strict bounded JSON and closed typed versioned schema; pinned local knowledge release (one candidate objective, four references, three capabilities, expectation/ERP/ARP/AEM design); deterministic applicability and synthetic qualification-aware candidate selection; separate trusted fixture approver context and pinned inputs; loss-aware core constructor projection. No plugin loading, target execution, network, LLM, actual SAU, production authority or verdicts. Only P02_FIXTURE accepted; outputs always synthetic and non-authorizing. Qualification metadata in test fixtures is fictional, not evidence of actual official support.

The core integration is intentionally a data projection, tested with the unchanged core Objective and Expectation constructors. P03–P06 gates remain independent. Preserve the complete input snapshots and returned resolution envelope together to interpret the external pins; caller storage, authentication and execution coordination belong to later phases. No hosted UI or service assumed.

## Contents
- src/supervoid_engine_ske — source, curated knowledge, attribution notice.
- dist/ — independent wheel, no runtime dependency declaration.
- tests/ — 50 DOC-16 mandatory methods + six hardening methods.
- evidence/ — source/installed logs, supplementary base regression, build and integrity evidence.
- docs/ — controlling contract, test manifest and entry audit.
- verify_owner.py / qualify_owner.ps1 — owner-side qualification procedure.

## Owner verification (Windows)
Extract to a new directory outside the ATLAS ENGINE project (e.g. D:\ADK\patches\P02-SKE-0.1.0). Do not overlay core source or dist. Verify bundle archive SHA256 from delivery, then activate the existing approved Windows venv (Python 3.12.10, LangGraph 1.3.0). From the extracted directory run .\qualify_owner.ps1. It checks the stable checkpoint and actual RC8 rollback, reviewed working source, historical wheels, base provenance and 42 dependency entries before installing ONLY this SKE wheel with --no-index --no-deps. It then runs the new installed suite (56) and full base suite (155), rechecks integrity and hashes logs. Any failure holds qualification. Do not rerun the whole script if installation has already occurred; preserve the evidence and return the failure for diagnosis. The Windows script has not been executed here; a clean Linux test environment was used to qualify the candidate build. The symlink test will explicitly report a mocked detection branch if the host denies real symlink creation.

## Build and testing in an independent environment
Python >=3.10. Build tooling must already be approved; candidate was built offline from clean staging with setuptools and wheel. Use a venv containing the exact approved stable wheel, set ATLAS_CORE_WHEEL to its absolute filename, and run python -m unittest discover -s tests -v after installing the separate SKE wheel. Pure source tests can set PYTHONPATH=src, but installed tests must run without it. Explicit core projection requires a clean process with no supervoid_engine already loaded. No official support or application assurance claim.
