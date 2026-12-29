"""Capture disposable assessment API responses without starting a listener."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent


def main():
    if not sys.flags.isolated or not sys.dont_write_bytecode:
        raise ValueError("use -I -B")
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    sys.path[:0] = [str(ROOT / "supervoid-backend/src"), str(ROOT / "supervoid-backend/tests"),
                    str(ROOT / "supervoid-platform")]
    from fastapi.testclient import TestClient
    from fixture_assessments import FixtureAssessments
    from supervoid_engine_backend.assessments import Assessments
    from supervoid_engine_backend.portal_api import build_portal_app
    from catalog_manifest import load_runtime_catalog
    from test_portal import PortalTests, uid
    PortalTests.setUpClass()
    fixture = PortalTests()
    try:
        fixture.setUp()
        repository = FixtureAssessments(fixture.db)
        repository.install_fixture_schema()
        with fixture.db.connection() as db:
            db.execute("INSERT INTO fixture_objective VALUES (?,?,?)", ("AE-OBJ-001", "v1", 1))
        catalog = load_runtime_catalog(ROOT / "supervoid-platform/objective_catalog.json", ROOT / "release/wheelhouse")
        app = build_portal_app(human=fixture.human, projects=fixture.projects, reports=fixture.reports,
            portal=fixture.portal, assessment_service=Assessments(repository), objective_preview=catalog,review_drafts=True)
        command = {"request_id": uid(), "name": "Synthetic review", "objective_id": "AE-OBJ-001", "objective_revision": "v1"}
        with TestClient(app) as client:
            headers = fixture.h(scope="projects:read projects:write")
            path = "/api/v1/projects/" + fixture.pid + "/assessments"
            setup = client.get(path + "/setup", headers=headers)
            if setup.status_code != 200:
                raise ValueError("review setup unavailable")
            created = client.post(path, json=command, headers=headers)
            if created.status_code != 201:
                raise ValueError("candidate assessment creation refused")
            record = created.json()
            second = client.post(path, json=command | {"request_id": uid()}, headers=headers)
            page1 = client.get(path + "?limit=1", headers=headers)
            if second.status_code != 201 or page1.status_code != 200 or page1.json()["next_after"] is None:
                raise ValueError("candidate assessment page refused")
            page2 = client.get(path + "?limit=1&after=" + page1.json()["next_after"], headers=headers)
            objective = client.get(path + "/" + record["assessment_id"] + "/objective", headers=headers)
            foreign = client.get(path + "/" + record["assessment_id"], headers=fixture.h("foreign"))
            if objective.status_code != 200 or foreign.status_code != 404 or page2.status_code != 200:
                raise ValueError("candidate assessment scope refused")
            result = {"fixture_only": True, "setup": setup.json(), "command": command, "record": record,
                      "objective": objective.json(), "foreign_status": foreign.status_code,
                      "page1": page1.json(), "page2": page2.json()}
        with args.out.open("x", encoding="utf-8") as output:
            json.dump(result, output, ensure_ascii=True, allow_nan=False)
    finally:
        fixture.doCleanups()
        PortalTests.tearDownClass()
    print("SYNTHETIC ASSESSMENT RESPONSES CAPTURED; NO TOKEN EXPORT; NO LISTENER")


if __name__ == "__main__":
    main()
