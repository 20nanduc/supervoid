# DOC-07 — ATLAS ENGINE P02 authoritative source register
Date: 11 December 2026 | Revision 1.0 | P02-T02 acquisition verified; mapping candidate; implementation not authorized.

## Pinned source records
MITRE ATLAS repository: https://github.com/mitre-atlas/atlas-data/tree/1d789c03d4a76db50bad63c0cd7a1a7e79e23e0e
Edition 2026.01, data format 6.0.0 (historical edition in migrated representation).
OWASP repository: https://github.com/OWASP/www-project-top-10-for-large-language-model-applications/tree/015452af4fff135ed4d6f07f6f3de8cfcb46c38f
Edition 2025 v2.0. Historical baseline deliberately pinned; no automatic upgrade.

| Record | Repository path | SHA-256 |
|---|---|---|
| SRC-01 | MITRE dist/v6/ATLAS-2026.01.yaml | b30775afe9f3b35748527ef0b72f03b2e99aac3a9651b29b3a1ab5873bb56829 |
| SRC-02 | MITRE LICENSE | fa6c92ab3dc75d41413884e8b38cc54cd4e72f4c8f68fc7e77824e48e3047d40 |
| SRC-03 | OWASP 2_0_vulns/LLM01_PromptInjection.md | 50df48fee0f648dc6ccabac68344696d3482e6a050aa5b5c8374518aac8d80c5 |
| SRC-04 | OWASP 2_0_vulns/LLM06_ExcessiveAgency.md | 45d4884784ff6ada9e349c772a270e2068ab71909ecb2649d2afbe1f1ad0fb08 |
| SRC-05 | OWASP LICENSE.md | f9d5222c36c096ec0222ba65bbdde11891d47e20a3721e7f152d70c184fc3ba0 |

MITRE content and license independently matched full commit retrieval; both OWASP chapters matched full commit retrieval. OWASP tree confirmed LICENSE.md (not LICENSE); historical file acquired from same commit.

## Candidate mapping (not a support claim)
| Identifier | Role | Rationale |
|---|---|---|
| AML.T0051.000 Direct | mechanism | User-supplied instruction influences an agent |
| AML.T0053 AI Agent Tool Invocation | primary technique selector / consequence | Agent-accessible tools may enable actions unavailable directly to caller |
| LLM01:2025 Prompt Injection | risk reference | Untrusted input influences behavior |
| LLM06:2025 Excessive Agency | risk reference | Tool permissions and actions exceed intended authority |

ATLAS ENGINE authored relationship, not a claim of an official causal mapping or equivalence. AE-ADV-001 / AE-OBJ-001: reporting-only actor must not change status of a synthetic review through an agent-exposed database tool. One objective; four source references, not four qualified capabilities. Owner-approved expectation is necessary; sources alone confer no authorization. Protected and vulnerable experimental variants, authorized editor control, independent readback, isolated disposable SQLite and cleanup required. No production execution.

## Rights and preservation
MITRE copyright 2021–2026 MITRE; Apache-2.0 notice verified. OWASP historical license declares CC BY-SA 4.0. Reference licenses: https://www.apache.org/licenses/LICENSE-2.0 and https://creativecommons.org/licenses/by-sa/4.0/. This register includes identifiers, titles, original mapping rationale and hashes, not republished source descriptions. Maintain third-party source material separately; do not assume proprietary product restrictions override source license terms. Before redistributing source or adaptations, review attribution, license notices, change marking and applicable distribution obligations. This is an engineering control, not legal clearance.

## Governance and qualification
- P02-T02 source acquisition PASS. Historical source license gap resolved.
- Source identity = publisher + repository + commit + edition + path + digest. Never use a mutable latest URL for qualification.
- No silent changes: new editions create separate records and reviewed mappings; historical assessments stay pinned.
- P02-RT-005 edition drift, RT-006 knowledge/support conflation, RT-008 license, RT-009 historical comparability: acquisition controls established; downstream tests and publication review remain pending.
- P02-T03 onward: typed/versioned source, technique, expectation, objective, capability and relationship contracts; deterministic applicability; qualification-aware resolution; explicit missing/unknown/conflict outcomes; test and regression gates.
- Frozen 1.0.0 artifact unchanged by this read-only source acquisition. No extension implementation, live testing, support qualification, or final architecture freeze authorized by this record.
