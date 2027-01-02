# Supervoid

**Current development candidate 0.2.1rc21** · [Install the workspace](docs/WORKSPACE_INSTALL.md) · [Windows trial](release/rc21/README.md) · [Check application compatibility](docs/APPLICATION_REVIEW.md#check-compatibility-before-accepting-a-mapping)
and [review your application's own test records](docs/APPLICATION_REVIEW.md).
The [offline installer](docs/WORKSPACE_INSTALL.md#check-a-separate-langgraph-test-environment)
can compare an existing test environment and install the optional LangGraph
adapter in a new venv. A checkout alone does not include an approved dependency
supply. Open **Assessments**, select the review status objective and save a named draft.
Under **Agent integration**, choose the adapter and copy the guided command.
It prompts for local details privately. Summary sharing is optional. It stops for the mapping,
plan and sync decisions and reports missing records. The
[review plan](docs/APPLICATION_REVIEW.md#3-review-and-register) shows the ordered
evidence checks, limits, expiry and separate approvals. The CLI saves
`requirements.json` for the independent operator. In a new application workspace,
enter `policy` at the private portal terminal to load the reviewed policy
without restarting or repeating the mapping.
The [versioned profile](docs/APPLICATION_REVIEW.md#bind-an-application-profile)
binds these choices to the owner's signed review rule and the supplied environment.
The installed CLI proposes mappings from selected Python or JSON contracts and
checks the named draft, application, release, policy, measured inputs and signed
review-status records from a developer's native test system. The CLI starts a
read-only review. The application owner operates the native runner independently.
For automatic connections the portal reserves separate observation resources
and verifies the signed native metadata, invocation counts and restoration
evidence. The [installed capture SDK](docs/APPLICATION_REVIEW.md#capture-from-the-native-runner)
can attach to an existing LangGraph call without changing the workflow or
replacing the caller's thread, checkpoint or callbacks. It accepts a single
human text message in a supported LangGraph messages channel. Operators can
verify restoration of disposable in-memory SQLite copies with the
[SQLite state adapter](docs/APPLICATION_REVIEW.md#disposable-sqlite-state).
An independent operator can accept a
[disposable hosted test request](docs/APPLICATION_REVIEW.md#request-a-disposable-hosted-test)
and supply signed native admission, isolation, zero-use metering and examiner
evidence. The separate disposable lab monitors cancellation and stops its own worker. This candidate still requires
qualification before external testing or release.

For the previous checkout-based workflow see the [I01 walkthrough](docs/I01.md).
The previous installation profile is documented below.

Supervoid is a local, developer-first agent security assessment research
candidate. Version 0.2.0 supports historical synthetic evidence review and an
optional local portal. Independent native agent assessment is not qualified.

## Earlier eight-wheel installation

1. [Install from GitHub](docs/PRIVATE_GITHUB_INSTALL.md) using Python 3.12 and
   the eight bundled internal wheels.
2. [External developer guide](docs/SUPERVOID_ONBOARDING.md) explains the
   objective, prerequisites, local example and limits.
3. [Known issues](docs/KNOWN_ISSUES.md) records the offline demo blocker.
4. [Portable runtime](docs/PORTABLE_RUNTIME.md) explains the separately
   delivered bundle required for the optional portal.
5. [Native integration readiness](docs/NATIVE_INTEGRATION.md) describes the
   requirements for future qualification of your own agent.

## Repository

| Directory | Purpose |
| --- | --- |
| `supervoid-core` | Core contracts and assessment components |
| `supervoid-backend` | Portal API and migrations |
| `supervoid-frontend` | React portal |
| `supervoid-platform` | Local Docker platform |
| `packages` | Component sources and CLI entry point |
| `release/wheelhouse` | Eight internal release wheels |
| `examples/native_review_lab` | Fixed synthetic reference lab |

Python distribution names, import names and CLI names serve different roles.
Use the installed `supervoid` or `supervoid-offline` commands shown in the
developer guide. Historical documents may retain earlier identifiers.

Run `py -3.12 -I -B .\verify_candidate.py` from the checkout to check layout
and wheel hashes. Compare the commit and artifact hashes with values from the
release owner through a trusted channel. Inventory checks alone do not
authenticate the publisher.

See [testing](docs/TESTING.md) and [release readiness](docs/RELEASE_READINESS.md)
for engineering qualification details. Public distribution rights and license
selection remain pending. See [license status](LICENSE_PENDING.md).
