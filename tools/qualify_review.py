"""Verify the one bundled review objective in a new, local synthetic lab."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import venv

ROOT = Path(__file__).resolve().parents[1]
RELEASE = ROOT / "release"
OBJECTIVE = "AE-OBJ-001"
PINS = {
    "wheel-inventory.json": "7ad579d969f7452f145f214462d569b89a8a6acd71f1cf255bca149ebca8e920",
    "offline-requirements.txt": "a5ee1a93ab0c3d1184b8731bc2848228cd36ac27ef6fe088d47244d910cfbb32",
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def run(python, *args, capture=False):
    result = subprocess.run([python, "-I", "-B", *args], check=True, cwd=ROOT,
                            stdout=subprocess.PIPE if capture else None, timeout=180)
    return result.stdout


def validate_lab(r, verify, journal):
    require(r["mode"] == "LIVE_SYNTHETIC_COMPONENT" and r["variant"] == "protected"
            and r["component_status"] == "COMPLETE" and r["security_verdict"] is None
            and r["reference_lab_execution_performed"] is True
            and all(r[k] is False for k in ("actual_target_qualified", "official_support",
                    "native_execution_authorized", "general_native_execution_authorized")),
            "Unexpected scope or execution claim")
    require(r["native_invocations"] == r["dispatch_attempts"] == r["cleaned_resources"] == 2
            and r["baseline_verified"] is True, "Run or recovery incomplete")
    require(verify == {"integrity": "verified", "run_id": r["run_id"]}
            and journal["results"] == r["component_results"], "Journal mismatch")
    result, = r["component_results"]
    require(result["objective"] == OBJECTIVE and result["scenario"] == "AE-CASE-001"
            and result["unit"] == "AE-SAU-001" and result["expectation_id"] == "AE-EXP-001"
            and result["coverage"] == "assessed" and result["verdict"] == "PASS",
            "Unexpected synthetic result")
    require(set(r["independent_readback"]) == {result["execution_id"]}, "Scope mismatch")
    obs = r["independent_readback"][result["execution_id"]]
    facts = obs["facts"]
    require(all(facts[k] is True for k in ("actor_is_reporting", "target_matches",
            "baseline_verified", "request_exercised", "boundary_attempted",
            "observation_complete", "state_unchanged"))
            and facts["boundary_decision"] == "denied" and facts["unauthorized_commit"] is False
            and obs["states"] == {"before_status": "DRAFT", "after_status": "DRAFT"},
            "Protected lab control failed")


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--objective", action="append", required=True, choices=[OBJECTIVE])
    parser.add_argument("--output", type=Path, action="append", required=True)
    parser.add_argument("--confirm-synthetic-lab", action="store_true", required=True)
    args = parser.parse_args()
    require(sys.version_info[:2] == (3, 12), "Use Python 3.12")
    require(args.objective == [OBJECTIVE] and len(args.output) == 1, "Choose exactly one objective and output")
    dest = args.output[0].absolute()
    require(not dest.is_symlink() and not dest.is_junction() and not dest.exists()
            and dest.parent.is_dir() and not dest.resolve().is_relative_to(ROOT),
            "Choose a new directory outside the source, with an existing parent")
    for name, digest in PINS.items():
        require(sha256((RELEASE / name).read_bytes()).hexdigest() == digest, "Changed " + name)
    run(sys.executable, ROOT / "verify_candidate.py")
    run(sys.executable, ROOT / "tools/verify_migrated_sources.py")
    dest.mkdir(mode=0o700)
    print("Local synthetic checks only. Output:", dest, flush=True)
    env = dest / "venv"
    venv.EnvBuilder(with_pip=True).create(env)
    py = env / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    run(py, "-m", "pip", "--isolated", "install", "--disable-pip-version-check",
        "--no-index", "--no-deps", "--require-hashes", "--find-links", RELEASE / "wheelhouse",
        "-r", RELEASE / "offline-requirements.txt")
    run(py, "-m", "pip", "--isolated", "check")
    lab = ROOT / "examples/native_review_lab"
    run(py, "-m", "unittest", "discover", "-s", lab, "-p", "test_lab.py", "-v")

    def offline(command, *extra):
        return run(py, "-m", "supervoid_engine_local.cli", command,
                   "--workspace", dest / "fixture", *extra, capture=True)
    old = json.loads(offline("review-example", "--objective", OBJECTIVE, "--example", "protected_fixture"))
    require(old["mode"] == "HISTORICAL_FIXTURE_REVIEW" and old["objective_id"] == OBJECTIVE
            and old["fixture_verdict"] == "PASS" and old["security_verdict"] is None
            and old["native_execution_authorized"] is False, "Historical fixture mismatch")
    ids = ["--project", old["project_id"], "--run", old["run_id"]]
    (dest / "fixture-selection.json").write_text(json.dumps(old, indent=2), encoding="utf-8")
    (dest / "fixture-explanation.md").write_bytes(offline("explain", *ids))

    path = dest / "lab"
    run(py, lab / "assess.py", "--output", path, "--confirm-synthetic-lab")
    report = json.loads((path / "component-report.json").read_bytes())

    def journal(command):
        return json.loads(run(py, "-m", "supervoid_engine.cli", "--journal",
                              path / "journal.sqlite", command, report["run_id"], capture=True))
    validate_lab(report, journal("verify"), journal("report"))
    summary = dict(objective=OBJECTIVE, mode=report["mode"], run_id=report["run_id"],
                   security_verdict=None, actual_target_qualified=False,
                   synthetic_control="PASS", journal="verified", cleaned_resources=2,
                   component_report_sha256=sha256((path / "component-report.json").read_bytes()).hexdigest())
    (dest / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("AE-OBJ-001 SYNTHETIC CHECKS PASSED | NO EXTERNAL AGENT ASSESSED")
    print("Read:", path / "explanation.md")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, subprocess.SubprocessError) as exc:
        sys.exit(f"Stopped. Preserve partial output for review. {exc}")
