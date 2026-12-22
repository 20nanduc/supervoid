# Architecture reconciliation and acceptance

**Current decision: stable-version promotion candidate — HOLD final freeze pending stable qualification and owner acceptance.**

The sections below preserve historical phase assessments; pending statements in those sections are historical, not current release gates. RC2.4 passed 102/102, RC2.5 passed 135/135 after HF01, RC2.6 passed 148/148, and RC2.6-HF02 passed 155/155 on owner Windows Python 3.12.10 with LangGraph 1.3.0. RC8 artifact equivalence and rollback checkpoint preservation passed. Stable version qualification is not yet executed. The base remains limited to trusted synthetic fixtures and supported interfaces; production use, real technique modules, live LLMs and external workflows remain unqualified.

This candidate incrementally updates the first version of the central base architecture, with
all technique-specific fixture scenarios confined to internal tests. No previous
package was overwritten. No independent external developer agent, networked LLM,
or real organization resource was exercised.

| Decision | Candidate implementation | Remaining qualification |
|---|---|---|
| D01/D12/D13 | Independent Runner, native adapter boundary | Actual pinned LangGraph invocation and callback fidelity |
| D02 | Start/End and fallback finalization | Actual graph lifecycle/error/interrupt testing |
| D03 | Declared capabilities and observed event/node facts | Validated topology/branch discovery and provenance coverage |
| D04 | Passive metadata observer; normal input intervention | Native callback qualification; richer intervention deferred |
| D05 | Unit contract, independent objective mapping, registry | Separate fixture wheel discovery verified; full module validation remains |
| D06 | Explicit selection, expectation requirement, supported capability matching | Richer autonomous invariant discovery deferred |
| D07 | Bounded adaptive attempts, per-technique and model caps | In-flight cancellation, hard timeout, token budget not implemented |
| D08 | Versioned objective catalogue with selector mapping | Real ATLAS/OWASP catalogue supplied by incremental modules |
| D09 | Objective-based assessment; no compositional engine | WSAE future scope |
| D10 | Verified prepare/readback/cleanup; leases | Real native checkpoints and external state adapters |
| D11 | SDK-first API and local CLI | Developer usability qualification deferred by owner |
| D14 | Separate deterministic policy and normative expectations | Policy enforcement at actual target-side resource boundary remains owner's duty |
| D15 | Identity-scoped run history and caller fingerprints | Automatic scoped fingerprints; replay of scenarios not complete |
| D16 | Explicit scoped coverage states and counts | Full topology/expectation/evidence coverage models |
| D17 | Evidence gates and mandatory guidance on FAIL | Technique-specific mitigation quality and remediation reassessment |

RC1 passed the actual native LangGraph lifecycle and installed extension tests on
the owner Windows environment (35/35). RC2.2 passed 61/61 on owner Windows with native dependency and independent extension.
RC2.3 passed 77/77 on owner Windows. RC2.4 requires fresh native regression on that environment; the optional package is unavailable in this build environment.
Internal fixture tests do not substitute for native tests.

## Red team findings

1. The package is a trusted local orchestration engine, not a sandbox. Malicious
   extensions or a target with unrestricted resources can act outside the declared
   labels. Do not deploy against production. Stronger containment is needed to
   support untrusted modules.
2. The assessment LLM selects a permitted scenario/refinement or stops, with
   correlated prior observation metadata. Free-form adaptive input generation is not implemented. The future technique module owns
   scenario generation, and any additional model requests must be routed through
   controlled interfaces. Direct model calls by an extension cannot be metered.
3. Time limits and cancellation are cooperative. A synchronous native call may
   block; hard preemption and target-internal tool/token budgets are not guaranteed.
4. Native semantics for the RC2.2 supported fixtures passed on owner Windows; RC2.4 regression remains pending. The default adapter assumes a supported
   invoke/config contract, creates a separate checkpoint thread, and requires both
   lifecycle callbacks for a completed result.
5. Evidence provenance relies on trusted producers. The engine projects required
   fields and permits only declared evidence string values; it is not a complete
   secret-redaction system or tamper-resistant audit store.
6. Historical results can be retrieved; executable replay, richer workflow models,
   native checkpoint cleanup and model-provider qualification must be completed
   before accepting the full core architecture.
7. Separate installed fixture entry-point discovery passed. Full independent red team
   audit remains required before tagging a final base release. This document is a self-review.

Official framework reference used during design:
https://docs.langchain.com/oss/python/langgraph/graph-api
https://docs.langchain.com/oss/python/langgraph/interrupts

## Historical release disposition

Use this candidate as a development checkpoint. Do not claim final architecture
closure, public technique coverage or security assurance. Continue the agreed
core acceptance gates before developing real technique modules or testing an
external developer workflow.

## Executed verification

Fresh Python 3.12.16 virtual environment, offline installation of the base wheel
and separately built internal fixture extension. Package dependency check passed.
RC2.4: see patch verification/installed-tests.txt and docs/RC2.4.md; RC2.3 passed 77/77, RC2.2 passed 61/61 and RC2.1 passed 49/49 on owner Windows. No external
agent workflows or network model requests were used. See verification/installed-tests.txt,
verification/SHA256SUMS and verification/cli-help.txt.


RC2.4 strengthens deterministic admission at the supported input boundary
and adopts session receipts. This is not a sandbox, distributed lease system,
hard timeout, or proof of actual target-side resource enforcement. Unsupported
opaque input objects are explicitly refused during assessment; normal graph
execution is unchanged. Native regression and final integrated acceptance remain
required; external workflow and real technique testing remain deferred.

## RC2.5 acceptance — historical entry gate

Scope: RT-009 and RT-015; D03, D08, D14–D17. Preserve 102 previous tests and
qualify 33 new tests in test_evidence_intelligence.py. Full installed regression
135 tests; require no skips. RC2.4 owner Windows qualification: 102/102.
Cloud offline qualification does not substitute for native LangGraph tests.
No final base freeze, actual technique payloads, external workflow or live model
traffic. Remaining scope limitations: local integrity without external anchor;
owner-declared incomplete fingerprints; standalone reference-only replay;
trusted sanitized producer metadata; no automatic remediation or universal
coverage measurement. See docs/RC2.5.md.

## RC2.6 final base qualification gate

RC2.5 accepted with 135/135 owner Windows after HF01 (test-only SQLite
connection closure; unchanged production wheel). RC2.6 1.0.0rc7 adds 13 tests
and a second separately installed fixture package. Require 148/148 installed
regression (no skips), including real native vertical slice and native message
compatibility; explicit owner approval and verified checkpoint (not immutable storage). Cloud offline
results have optional native skips and cannot prove this gate. All previous phase
regressions retained. See docs/RC2.6.md for RT/D disposition and residual limits.
No real technique module, external workflow, live model or production use.

## HF02 freeze gate

RC2.6 owner Windows passed 148/148, then exit audit reproduced RT-017 and RT-018. HF02 corrects these in the Runner only; API and contract revision remain unchanged. Seven added regression tests cover invalid and one-shot selectors, later failures, cancellation, deadline and cross-objective failure. Final freeze requires 155/155 installed tests in the owner environment, artifact verification and preserved rollback checkpoint. No native qualification claim from offline skips.
