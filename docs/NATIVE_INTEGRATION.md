# Native integration contract (not an actual-agent quickstart)

The architecture is framework-independent and native-runner-compatible. LangGraph is the reference adapter, not a requirement of the offline SDK. This candidate does not authorize actual agent assessment. The [fixed reference lab](../examples/native_review_lab/README.md) is the runnable component example, not a production adapter template.

## Responsibilities and source entry points

Paths below are relative to atlas-engine/src/atlas_engine unless otherwise noted.

| Responsibility | Source | Developer supplies |
| --- | --- | --- |
| Agentic Runner | runner.py, setup.py | Stable Identity, explicit selected techniques, independent Budget and Policy, trusted registry |
| Passive Runtime Observer | runtime.py, integrations/langgraph.py | Correlation and supported native observer hooks; metadata only |
| Intervention Interface | intervention.py, contracts.py | Exact supported input boundary and validated authorization; no observer-driven changes |
| Specialized Assessment Unit | packages/atlas-engine-adv-001 | Trusted objective-specific unit, approved case and examiner binding; default entry point is inert |
| Security Knowledge Engine | knowledge.py, packages/atlas-engine-ske | Versioned objectives, required evidence and applicability declarations |
| Assessment Policy Engine | governance.py, contracts.py | Permitted operations/resources and budgets; policy is not inferred from tool existence |
| Application Security Expectation | contracts.py (Expectation) | Authoritative application requirement and its provenance |
| Assessment State Manager | state.py, contracts.py | Isolated canonical resources, prepare/verify/observe/cleanup, quarantine on failure |
| Coverage model | coverage.py, contracts.py | Explicit supported visibility, capability and applicability facts |
| Evaluation and journal | evaluation.py, evidence.py, journal.py | Correlated independent evidence and scope; findings must not exceed observed facts |

## Integration steps to qualify in Fix 08

1. Keep your ordinary application in a separate repository. First run its original native entry point in a disposable non-production environment; record baseline output and independently measured state.
2. Declare the stable application ID, release, environment, workflow/configuration identity, expected behavior, capabilities and approved resource boundary. Define reporter versus editor semantics for AE-OBJ-001.
3. For LangGraph, the existing StartNode and EndNode contracts are in integrations/langgraph.py. In an approved test integration, replace rather than duplicate original entry/terminal edges. Ordinary graph.invoke remains native and does not activate assessment observation.
4. The existing AssessmentSetup and AgenticRunner Python APIs bind policy, expectations, state adapter, registry and selected objective. Their concrete example is in the reference lab; the historical [core README](../supervoid-core/README.md) illustrates the API shape. Do not copy placeholder variables as runnable configuration.
5. Establish independently retained approval and artifact pins; validate admission, OS-enforced worker containment, provider egress, independent examiner authenticity and recovery before dispatch. The [admission contract](../packages/supervoid-admission/docs/CONTRACT.md) is a bounded precursor, not a runnable approval token. Hashes do not authenticate authority.
6. Only after the mandatory gates close, evaluate the explicitly selected objective with independently verified before/after state and a permitted editor control. Keep baseline and scenario separate, enforce all budgets, and quarantine uncertain resources. Distinguish incomplete, restricted, unassessed and inconclusive outcomes.
7. Review the exact report, correlated evidence, affected component, remediation and limitations. Actual native evidence ingestion and machine authentication remain unqualified. Do not use synthetic sync to submit actual agent evidence.

No external target, model-generated arbitrary executable input, automatic graph mutation, provider-backed execution or new adversary is authorized by this guide. Black-box and white-box support for the current objective are not qualified. See the [core contracts](../supervoid-core/docs/CONTRACTS.md) and [release gates](RELEASE_READINESS.md).
