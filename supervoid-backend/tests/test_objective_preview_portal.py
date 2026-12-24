"""Opt-in read-only catalog integration. No live portal or agent is started."""
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
import time
import unittest
import jwt
import test_objective_catalog_loader_candidate as wheel_fixture
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from fixture_repository import FixtureProjects
from fixture_reports import FixtureReports
from fixture_portal import FixturePortal
from test_auth import Directory,pem
from supervoid_engine_backend.auth import HumanAccess,TokenPolicy,Binding
from supervoid_engine_backend.projects import Projects,HumanPrincipal
from supervoid_engine_backend.reports import Reports
from supervoid_engine_backend.portal import Portal
from supervoid_engine_backend.portal_api import build_portal_app
from supervoid_engine_backend.objective_catalog_candidate import (
    ObjectiveCard,ObjectiveCatalog,Property,Maturity,TechniqueReference)
from supervoid_engine_backend.objective_catalog_loader_candidate import load_catalog


def uid(): return str(uuid4())


def card(identifier,revision,prop):
    return ObjectiveCard(identifier,revision,prop,"What happens to the protected resource?",
        "Synthetic scope.",("Authorized isolated state",),
        (TechniqueReference("TEST-TECH","2026.01","Fixture mapping"),),
        "a"*64,Maturity.SYNTHETIC)


class PreviewPortalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key=rsa.generate_private_key(public_exponent=65537,key_size=2048)

    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo=FixtureProjects(Path(self.tmp.name)/"fixture.sqlite",create=True)
        self.principal=HumanPrincipal(uid(),uid())
        self.directory=Directory()
        self.directory.entries[("https://issuer.example","owner")]=Binding(self.principal,"developer")
        self.auth=HumanAccess(TokenPolicy("https://issuer.example","portal","test",{"key":pem(self.key)}),self.directory)
        self.projects=Projects(self.repo)
        self.report_store=FixtureReports(self.repo,create=True)
        self.reports=Reports(self.report_store)
        self.portal=Portal(FixturePortal(self.repo))
        self.catalog=ObjectiveCatalog((card("OBJ-1","v1",Property.INTEGRITY),
                                      card("OBJ-1","v2",Property.INTEGRITY),
                                      card("OBJ-2","v1",Property.CONFIDENTIALITY)))
        self.args=dict(human=self.auth,projects=self.projects,reports=self.reports,portal=self.portal)
        self.client=TestClient(build_portal_app(**self.args,objective_preview=self.catalog))
        self.addCleanup(self.client.close)
        self.path="/api/v1/portal/objectives-preview"

    def headers(self,scope="projects:read"):
        now=int(time.time())
        token=jwt.encode({"iss":"https://issuer.example","aud":"portal","sub":"owner",
            "client_id":"test","iat":now-1,"nbf":now-1,"exp":now+90,"jti":uid(),"scope":scope},
            self.key,algorithm="RS256",headers={"typ":"at+jwt","kid":"key"})
        return {"Authorization":"Bearer "+token}

    def test_default_portal_does_not_enable_preview(self):
        with TestClient(build_portal_app(**self.args)) as client:
            self.assertEqual(client.get(self.path,headers=self.headers()).status_code,404)
        with self.assertRaises(ValueError):
            build_portal_app(objective_preview=self.catalog)
        with self.assertRaises(ValueError):
            build_portal_app(**self.args,objective_preview={})

    def test_authenticated_preview_and_filtered_pagination(self):
        first=self.client.get(self.path+"?property=integrity&limit=1",headers=self.headers())
        self.assertEqual(first.status_code,200)
        data=first.json()
        self.assertEqual(len(data["items"]),1)
        self.assertEqual((data["items"][0]["objective_id"],data["items"][0]["revision"]),("OBJ-1","v1"))
        self.assertEqual(data["next_after"],{"objective_id":"OBJ-1","revision":"v1"})
        self.assertFalse(data["items"][0]["execution_authorized"])
        self.assertFalse(data["items"][0]["assessment_creation_authorized"])
        self.assertEqual(data["items"][0]["techniques"][0]["source_version"],"2026.01")
        self.assertEqual(first.headers["cache-control"],"no-store")
        second=self.client.get(self.path+"?property=integrity&limit=1&after_id=OBJ-1&after_revision=v1",
                               headers=self.headers()).json()
        self.assertEqual(second["items"][0]["revision"],"v2")
        self.assertIsNone(second["next_after"])

    def test_auth_required_and_no_execution_route(self):
        self.assertEqual(self.client.get(self.path).status_code,401)
        self.assertEqual(self.client.get(self.path,headers={"Authorization":"Bearer invalid"}).status_code,401)
        self.assertEqual(self.client.post(self.path,headers=self.headers()).status_code,405)

    def test_invalid_and_duplicate_query_rejected(self):
        for query in ("property=unknown","limit=0","limit=51","limit=1&limit=2",
                      "after_id=OBJ-1","after_revision=v1","actor_id=secret"):
            with self.subTest(query=query):
                response=self.client.get(self.path+"?"+query,headers=self.headers())
                self.assertEqual(response.status_code,400)
                self.assertNotIn("secret",response.text)

    def test_no_results_and_existing_contract_preserved(self):
        response=self.client.get(self.path+"?property=availability",headers=self.headers())
        self.assertEqual(response.json(),{"items":[],"next_after":None})
        schema=build_portal_app(**self.args,objective_preview=self.catalog).openapi()
        self.assertNotIn(self.path,schema["paths"])
        self.assertIn("/api/v1/portal/knowledge",schema["paths"])

    def test_loaded_metadata_reaches_opt_in_portal_without_execution(self):
        fixture=wheel_fixture.CatalogLoaderTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        source=fixture.source("OBJ-3")
        catalog=load_catalog((source,))
        with TestClient(build_portal_app(**self.args,objective_preview=catalog)) as client:
            response=client.get(self.path,headers=self.headers())
        self.assertEqual(response.status_code,200)
        item=response.json()["items"][0]
        self.assertEqual(item["objective_id"],"OBJ-3")
        self.assertEqual(item["source_digest"],source.presentation.objective_digest)
        self.assertEqual(item["maturity"],"synthetic-only")
        self.assertFalse(item["execution_authorized"])
        self.assertFalse(item["assessment_creation_authorized"])
        self.assertFalse(fixture.marker.exists())


if __name__=="__main__":unittest.main()
