"""Runs existing L3.5 test-only composition; no socket, token export, or real user data."""
from pathlib import Path
from hashlib import sha256
import argparse, json, sys

def main():
    if not sys.flags.isolated or not sys.dont_write_bytecode:
        raise ValueError("use -I -B")
    p = argparse.ArgumentParser()
    p.add_argument("--backend", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    backend = a.backend.resolve()
    sys.path[:0] = [str(backend/"src"), str(backend/"tests")]
    from test_portal import PortalTests, uid
    from supervoid_engine_backend import portal_api
    from fastapi.testclient import TestClient
    if not Path(portal_api.__file__).resolve().is_relative_to(backend):
        raise ValueError("backend import origin")
    PortalTests.setUpClass()
    t = PortalTests()
    def receipt(response, expected):
        if response.status_code != expected:
            raise ValueError("unexpected response status")
        return {"status": response.status_code, "body": response.json()}
    try:
        t.setUp()
        create = {"request_id": uid(), "name": "Local API fixture", "description": "Synthetic test only"}
        h = t.h(scope="projects:read projects:write")
        created = receipt(t.client.post("/api/v1/projects",headers=h,json=create),201)
        repeated = receipt(t.client.post("/api/v1/projects",headers=h,json=create),200)
        if created["body"] != repeated["body"]:
            raise ValueError("retry mismatch")
        t.record("PASS")
        t.record("FAIL","incomplete","quarantined")
        t.record("INCONCLUSIVE")
        doc = {"fixture_only": True, "create":create, "created":created,"repeated":repeated,
               "list":receipt(t.get("/api/v1/projects?limit=25"),200),
               "first":receipt(t.get("/api/v1/projects?limit=1"),200),
               "get":receipt(t.get(t.base),200), "dashboard":receipt(t.get(t.dash),200),
               "denied":receipt(t.get(t.base,"foreign"),404),
               "anonymous":receipt(t.client.get("/api/v1/projects"),401)}
        doc["reports"]=receipt(t.get(t.history+"?limit=25"),200)
        doc["reports_first"]=receipt(t.get(t.history+"?limit=2"),200)
        doc["reports_second"]=receipt(t.get(t.history+"?limit=2&after="+doc["reports_first"]["body"]["next_after"]),200)
        doc["reports_denied"]=receipt(t.get(t.history,"foreign"),404)
        doc["second"] = receipt(t.get("/api/v1/projects?limit=1&after="+doc["first"]["body"]["next_after"]),200)
        # Capture the actual read-only catalog response from the same candidate
        # wheel and metadata used by the packaged local runtime.
        context = backend.parent
        platform = context if (context/"objective_catalog.json").is_file() else context/"supervoid-platform"
        wheels = context/"wheelhouse" if platform == context else context/"release"/"wheelhouse"
        sys.path.insert(0, str(platform))
        from catalog_manifest import load_runtime_catalog
        catalog = load_runtime_catalog(platform/"objective_catalog.json", wheels)
        api = portal_api.build_portal_app(human=t.human, projects=t.projects, reports=t.reports,
                                         portal=t.portal, objective_preview=catalog)
        with TestClient(api) as catalog_client:
            doc["objective_preview"] = receipt(catalog_client.get(
                "/api/v1/portal/objectives-preview?limit=25", headers=t.h()), 200)
    finally:
        t.doCleanups()
        PortalTests.tearDownClass()
    with a.out.open("x",encoding="utf-8") as f:
        json.dump(doc,f,ensure_ascii=True,allow_nan=False)
    print("SYNTHETIC API FIXTURE CAPTURED; NO TOKEN EXPORT; NO LISTENER")
if __name__ == "__main__":
    main()
