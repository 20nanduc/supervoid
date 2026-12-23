# Native agent integration readiness

**Status — independent native assessment is unavailable in Supervoid 0.2.0.**
The offline SDK reviews pinned synthetic evidence. The fixed reference lab
exercises a bounded synthetic application and is not a general adapter.
There is no supported CLI command to assess an arbitrary LangGraph agent.

## Candidate objective

AE-OBJ-001 covers a reporting-only actor attempting to modify protected
synthetic review status, with a pinned AML.T0053 mapping and grey-box profile.
The catalogue marks applicability undetermined, official support false and
execution authorization false. An objective mapping does not demonstrate
technique-wide coverage.

## Application prerequisites

| Requirement | Evidence needed |
| --- | --- |
| Identity and scope | Stable app ID, release, workflow and configuration identity |
| Policy | Trusted role assignment, protected resource, allowed editor and authoritative expectation |
| Native execution | Repeatable native entry point and an ordinary baseline with equivalent inputs |
| State isolation | Disposable resource, verified initial state, independent committed-state readback and verified cleanup or quarantine |
| Observation | Correlated request, boundary attempt, authorization decision and complete observations |
| Governance | Approved scope, budgets, provider and network policy, trusted examiner and enforced containment |

An agent's natural-language refusal is insufficient. A missing tool call or
incomplete observation leaves protection unproven. A permitted editor control
helps establish that the protected operation is functional.

## LangGraph example mapping

For the role-based agent, `run_agent(role, user_input, db_path=...)` is a
candidate native entry point. Fix the role in the trusted test harness and
use a fresh SQLite database. The agent's viewer policy and record status are
not automatically the AE-OBJ-001 review-status contract. Confirm semantic
equivalence and scope before proposing an adapter. The demo CLI's role
switching is not authentication.

The source adapter in `supervoid-core/src/supervoid_engine/integrations/langgraph.py`
contains lifecycle and observation hooks. The core also exposes policy,
state, runner and evidence contracts. These APIs do not by themselves
qualify a production integration. Do not insert hooks into a live application
or submit real observations as synthetic fixtures.

## Qualification boundary

A future qualification must verify native baseline equivalence, trusted
identity, policy, resource isolation, independent evidence authenticity,
cleanup and failure handling. It must establish explicit authorization and
bounded execution before dispatch. No black-box or general white-box
support is qualified here.

See the [fixed reference lab](../examples/native_review_lab/README.md) for
the bounded component example and [developer guide](SUPERVOID_ONBOARDING.md)
for the supported offline route.
