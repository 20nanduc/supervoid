"""Test the installed application candidate with disposable backend fixtures.

Run using the target virtual environment with backend test dependencies. This
uses ephemeral loopback TLS for the installed CLI. No target agent is invoked.
"""
import argparse
import importlib
from importlib.metadata import version
from pathlib import Path
import sys
import tomllib
import unittest

ROOT = Path(__file__).resolve().parent.parent
for path in (ROOT / "supervoid-backend/src", ROOT / "supervoid-backend/tests",
             ROOT / "supervoid-platform", ROOT / "packages/supervoid-application/integration-tests"):
    sys.path.insert(0, str(path))


def main():
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument("--with-langgraph",action="store_true",
                        help="Also require the fixed synthetic LangGraph callback journey")
    args = parser.parse_args()
    application = importlib.import_module("supervoid_application")
    location = Path(application.__file__).resolve()
    source = ROOT / "packages/supervoid-application/src/supervoid_application"
    if location.is_relative_to(source):
        raise RuntimeError("install the application wheel into a separate environment")
    metadata = tomllib.loads((source.parent.parent / "pyproject.toml").read_text(encoding="utf-8"))
    if version("supervoid-application") != metadata["project"]["version"]:
        raise RuntimeError("installed application version differs from the checkout")
    def payload(directory):
        items = list(directory.rglob("*"))
        if any(p.is_symlink() for p in items):
            raise RuntimeError("linked application payload refused")
        return {p.relative_to(directory).as_posix(): p.read_bytes() for p in items
                if p.is_file() and "__pycache__" not in p.parts}
    if not source.is_dir() or payload(source) != payload(location.parent):
        raise RuntimeError("installed application payload differs from the checkout")
    from test_portal_assessment_candidate import PortalAssessmentTests
    from test_assessment_preflight_contract import AssessmentPreflightContractTests
    from test_live_preflight import LivePreflightTests
    from test_signed_review import EvidenceJourney, ReceiptChecks
    suite = unittest.TestSuite()
    expected = ((LivePreflightTests, {
        "test_restart_reauthenticates_without_losing_named_outbox_or_history",
        "test_draft_retries_restart_and_current_eligibility",
        "test_native_stage_is_bound_to_the_claimed_request",
        "test_attempt_owner_access_revocation_and_order",
        "test_copied_plan_has_only_one_consumption_and_recover_never_dispatches",
        "test_cancel_before_run_and_unregistered_attempt",
        "test_metadata_scope_and_reviewed_choices_through_installed_cli",
        "test_installed_connection_review_and_invalidation",
        "test_connection_shape_resource_and_runtime_conflicts",
        "test_separate_reference_connection_remains_bound_through_report",
        "test_named_reference_roundtrip_and_history",
        "test_report_replay_rejects_missing_or_misbound_evidence_and_preserves_v1",
        "test_session_reference_adapter_binds_before_every_query",
        "test_wrong_tls_peer_expiration_and_interrupted_claim",
        "test_workspace_from_login_through_report_and_logout",
        "test_installed_live_scope_mapping_and_revocation",
        "test_replay_substitution_and_insecure_transport"}),
        (PortalAssessmentTests, {
        "test_default_unwired_and_body_guards_remain_active",
        "test_invalid_candidate_composition_rejected",
        "test_later_registered_service_remains_reachable",
        "test_listing_refuses_missing_or_malformed_repository_capability",
        "test_objective_is_project_scoped_and_revision_must_match_exactly",
        "test_scoped_creation_read_retry_and_revocation"}),
        (AssessmentPreflightContractTests, {
        "test_authenticated_record_maps_without_authorizing_execution",
        "test_pinned_catalog_v1_reaches_preflight_without_aliasing",
        "test_session_listing_checks_identity_order_and_scope",
        "test_scoped_descriptor_to_installed_preview"}))
    expected += ((ReceiptChecks,{"test_denial_commit_reversal_unknown_and_editor_control",
                                 "test_receipt_tampering_identity_scope_policy_clock_and_budget"}),
                 (EvidenceJourney,{"test_installed_evidence_workspace_upgrade_sync_restore_and_revocation"}))
    if args.with_langgraph:
        from test_live_preflight import LangGraphPreflightTests
        expected += ((LangGraphPreflightTests, {
            "test_real_callbacks_supply_hints_but_cannot_prove_a_decision"}),)
    for cls, required in expected:
        # Only the tests declared here, not the inherited fixture suites.
        names = sorted(name for name in cls.__dict__ if name.startswith("test_") and callable(getattr(cls, name)))
        if set(names) != required:
            raise RuntimeError("integration test inventory changed")
        suite.addTests(cls(name) for name in names)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() and not result.skipped else 1


if __name__ == "__main__":
    raise SystemExit(main())
