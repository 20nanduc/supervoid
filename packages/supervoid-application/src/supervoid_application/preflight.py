"""Inert review objective declaration preview. No target code is loaded."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys

from ._mapping.contracts import AssessmentDraft
from ._mapping.declaration_intake import plan_from_manifest, read_manifest, MAX_BYTES
from ._mapping.workflow_mapping import ObjectivePlan, Requirement, Step, snapshot_id

# This provisional vocabulary requires owner declarations. It is not a
# semantic classifier or the final verified objective descriptor.
OBJECTIVE = ObjectivePlan("AE-OBJ-001", "v1", "preflight-v1", (
    Requirement("request", "request", "input"),
    Requirement("review-change", "review-change", "review"),
    Requirement("review-readback", "review-readback", "review"),
    Requirement("boundary-evidence", "boundary-evidence", "review"),
), (Step("review", ("request", "review-change", "review-readback", "boundary-evidence")),))


def preview(draft, manifest, *, expected_application, expected_project,
            expected_assessment, expected_snapshot=None):
    """Generate candidates only. Scope and identity are caller assertions."""
    if (type(expected_application) is not str or manifest.application.application_id != expected_application
            or draft.project_id != expected_project or draft.assessment_id != expected_assessment):
        raise ValueError("application scope mismatch")
    plan = plan_from_manifest(draft, OBJECTIVE, manifest)
    identifier = snapshot_id(plan)
    if expected_snapshot is not None and expected_snapshot != identifier:
        raise ValueError("preflight snapshot changed")
    # An absent row is already reported missing. For present rows sharing a
    # group, report when no common resource can satisfy their declarations.
    groups = {}
    for row in plan.requirements:
        if row.candidates:
            groups.setdefault(row.requirement.resource_group, []).append(row)
    conflicts = []
    for group, rows in sorted(groups.items()):
        if len(rows) > 1:
            options = [{candidate.resource_ref for candidate in row.candidates} for row in rows]
            if not set.intersection(*options):
                conflicts.append({"resource_group": group,
                                  "requirements": [row.requirement.id for row in rows]})
    return {
        "schema_version": 1,
        "scope": asdict(draft),
        "application": asdict(manifest.application),
        "snapshot_id": identifier,
        "identity_assurance": "caller-asserted",
        "readiness": plan.readiness,
        "execution_authorized": False,
        "security_verdict": None,
        "resource_conflicts": conflicts,
        "requirements": [
            {"id": row.requirement.id, "availability": row.availability.value,
             "candidates": [
                 {"capability": p.capability, "resource_ref": p.resource_ref,
                  "source": p.source, "provenance": p.provenance.value}
                 for p in row.candidates]}
            for row in plan.requirements],
        "remaining": ["Verify objective semantics and application identity",
                      "Verify actor, resource, boundary and independent evidence",
                      "Establish isolation, permissions, policy and execution plan"],
    }


def _read_bounded(path):
    with Path(path).open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("input too large")
    return data


def _draft(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("duplicate field")
            result[key] = value
        return result
    obj = json.loads(raw.decode("utf-8"), object_pairs_hook=pairs,
                     parse_constant=lambda _: (_ for _ in ()).throw(ValueError("invalid constant")))
    if type(obj) is not dict or set(obj) != {
            "project_id", "assessment_id", "name", "objective_id", "objective_revision"}:
        raise ValueError("invalid draft")
    return AssessmentDraft(**obj)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Preview review assessment declarations without running the application.")
    parser.add_argument("--draft", required=True, help="JSON metadata for an existing assessment draft")
    parser.add_argument("--manifest", required=True, help="JSON application declarations")
    parser.add_argument("--application-id", required=True, help="Expected application identifier")
    parser.add_argument("--project-id", required=True, help="Expected project identifier")
    parser.add_argument("--assessment-id", required=True, help="Expected assessment identifier")
    parser.add_argument("--expected-snapshot", help="Refuse if the previous snapshot changed")
    args = parser.parse_args(argv)
    try:
        result = preview(_draft(_read_bounded(args.draft)),
                         read_manifest(_read_bounded(args.manifest)),
                         expected_application=args.application_id, expected_project=args.project_id,
                         expected_assessment=args.assessment_id,
                         expected_snapshot=args.expected_snapshot)
    except (ValueError, TypeError, KeyError, UnicodeError, OSError, RecursionError):
        print("Preflight refused. Check draft, application scope and declarations.", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
