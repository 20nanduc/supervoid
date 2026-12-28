"""Test the installed application candidate with disposable backend fixtures.

Run using the target virtual environment with backend test dependencies. This
does not start a service, invoke a target agent, or establish release readiness.
"""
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
    suite = unittest.TestSuite()
    for cls in (PortalAssessmentTests, AssessmentPreflightContractTests):
        # Only the tests declared here, not the inherited fixture suites.
        names = sorted(name for name in cls.__dict__ if name.startswith("test_") and callable(getattr(cls, name)))
        if not names:
            raise RuntimeError("integration tests missing")
        suite.addTests(cls(name) for name in names)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() and not result.skipped else 1


if __name__ == "__main__":
    raise SystemExit(main())
