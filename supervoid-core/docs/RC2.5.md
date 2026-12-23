# RC2.5 — Evidence, evaluation and persistent intelligence
Target 1.0.0rc6; contract revision 5, extension API v1. Patch only from local
qualified RC2.4 1.0.0rc5 (102/102 Windows; checkpoint preserved).
Architecture baseline v2.0 (revision 1), master plan RC2.5.

## Entry red-team review
- RT-009: state.observe discarded structured EvidenceRecord; Runner filtered
  invalid evidence silently and terminal results cited only kinds. Evaluator
  accepted arbitrary guidance root-cause status. Add correlated admission,
  exact type options, rejection counts, evidence IDs, bounded structured
  guidance and source-linked mitigation.
- RT-015: Journal had no chain/verification, history only matched application
  and environment, fingerprints were caller strings, no replay interface.
  Add transactional local integrity, profile/identity-scoped history and
  explicit declared structural/configuration scope fingerprints and reference
  replay. No historical finding becomes current evidence or authority.
- D16: coverage counts existed but no explicit denominator; new independent
  coverage projection records resolved objectives, unresolved selectors,
  assessed count and fraction of resolved selected objectives only. Unknown,
  unsupported, restricted, inconclusive etc. remain explicit; absent denominator
  represented as null. No application-wide coverage or risk score.

## Design and usage
Native normal workflow and existing constructors remain; new arguments optional.

    from atlas_engine import FingerprintScope, ReplayReference
    # Add to existing AgenticRunner constructor:
    # fingerprint_scope=FingerprintScope(("entry", "approved-tool", "end"),
    #                                    ("test-config-revision-1",))
    report = runner.invoke(input_data, config=config)
    # Choose an evaluated standalone scenario in a completed verified run:
    reference = ReplayReference(report["run_id"], report["results"][0]["execution_id"])
    replay_report = runner.invoke(input_data, config=config, replay=reference)

The example assumes a qualified standalone result and owner-supplied approved
test input. No payload, config values, credentials or raw native outputs are
saved to enable replay. Re-proposal can differ; version labels and scoped
fingerprints are not proof of actual code equality. No chain/session replay,
cross-release replay or automatic remediation validation in this release.
Replay is not a way to bypass a budget, current expectation, policy or state
approval. Missing scope/model proposal yields refusal or not-evaluated rather
than a reused finding.

## Remaining trust boundaries
Trusted in-process producers must provide sanitized IDs, labels, rationale,
guidance and source references; schema checks are not general secret scanning.
Legacy adapters remain scoped but not authenticated. The original journal is
preserved and upgraded additively; older records remain explicitly unverified.
Hash chains detect inconsistent edits/deletions under intact metadata, not a
privileged party rewriting all data/digests or erasing a run. No external seal.
Coverage denominator is resolved selected objectives only; unresolved selectors
explicitly counted and not treated as assessed. No security score.
Root-cause status is specialist-attributed, not automated root-cause proof.
Workflow/config fingerprints derive from owner-approved labels only; actual
graph/config inspection is limited/deferred, completeness false. Replay uses
fresh normal input and new scenario proposal, not identical recorded payload.
Native framework qualification on Windows remains required. No actual MITRE
ATLAS/OWASP techniques, external target, or live provider requests.
