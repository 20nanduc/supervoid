import unittest
from fastapi.testclient import TestClient
from container_app import Gate,build_portal_app
class Transport(unittest.TestCase):
    def setUp(self):
        self.c=TestClient(Gate({"index.html":b"test"},lambda:None,build_portal_app()),base_url="http://127.0.0.1:8766")
    def test_ready(self):
        self.assertEqual(self.c.get("/health/ready").json(),{"ready":True,"authentication":"cli-token","execution_authorized":False})
    def test_write_boundary(self):
        self.assertEqual(self.c.post("/api/v1/projects",json={"name":"sample","request_id":"12345678-1234-4234-8234-123456789012"}).status_code,503)
        self.assertEqual(self.c.post("/api/v1/projects?x=1",json={}).status_code,400)
        self.assertEqual(self.c.post("/__atlas_test/session",json={}).status_code,404)
    def test_invalid_queries(self):
        for q in ["?token=x","?limit=1&limit=2","?x=1"]:
            self.assertEqual(self.c.get("/api/v1/projects"+q).status_code,400)
    def test_origin(self):
        self.assertEqual(self.c.post("/api/v1/projects",json={},headers={"Origin":"https://evil.invalid"}).status_code,403)
        self.assertEqual(self.c.get("/",headers={"Host":"evil.invalid"}).status_code,403)
    def test_routes(self):
        for p in ("/docs","/simple/","/api/v1/sync/reports","/api/v1/execute"):
            self.assertEqual(self.c.get(p).status_code,404)
    def test_signed_project_and_isolation(self):
        import sys,tempfile,time,jwt
        from pathlib import Path
        from uuid import uuid4
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
        sys.path.insert(0,str(next(p for p in (Path(__file__).resolve().parent/"backend/tests",Path(__file__).resolve().parent.parent/"supervoid-backend/tests") if p.is_dir())))
        from fixture_repository import FixtureProjects
        from supervoid_engine_backend.auth import HumanAccess,Binding
        from supervoid_engine_backend.projects import HumanPrincipal,Projects
        from supervoid_engine_backend.api import build_app
        from local_auth import ISSUER,AUD,CLIENT,policy_for
        key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        uid=lambda:str(uuid4())
        kid=uid();sub=uid();other=uid();revoked=set()
        people={sub:Binding(HumanPrincipal(uid(),uid()),"developer"),other:Binding(HumanPrincipal(uid(),uid()),"developer")}
        class Directory:
            def resolve(self,iss,s,j):return people.get(s) if iss==ISSUER and j not in revoked else None
        policy=policy_for({"kid":kid,"public_key":key.public_key().public_bytes(Encoding.PEM,PublicFormat.SubjectPublicKeyInfo).decode()})
        def token(subject,jti):
            n=int(time.time())
            return {"Authorization":"Bearer "+jwt.encode(dict(iss=ISSUER,aud=AUD,client_id=CLIENT,sub=subject,iat=n,nbf=n,exp=n+120,jti=jti,scope="projects:read projects:write"),key,algorithm="RS256",headers={"typ":"at+jwt","kid":kid})}
        with tempfile.TemporaryDirectory() as d:
            api=build_app(access=HumanAccess(policy,Directory()),project_service=Projects(FixtureProjects(Path(d)/"test.sqlite",create=True)))
            c=TestClient(Gate({},lambda:None,api),base_url="http://127.0.0.1:8766")
            j=uid();h=token(sub,j);other_h=token(other,uid())
            body={"request_id":uid(),"name":"Synthetic local project"}
            r=c.post("/api/v1/projects",json=body,headers=h)
            self.assertEqual(r.status_code,201)
            pid=r.json()["project_id"]
            self.assertEqual(c.post("/api/v1/projects",json=body,headers=h).status_code,200)
            self.assertEqual(c.get("/api/v1/projects/"+pid,headers=other_h).status_code,404)
            self.assertEqual(c.get("/api/v1/projects",headers=other_h).json()["items"],[])
            revoked.add(j)
            self.assertEqual(c.get("/api/v1/projects",headers=h).status_code,401)
class BrowserSessionTests(unittest.TestCase):
    def setUp(self):
        import sys,tempfile,time,jwt
        from pathlib import Path
        from uuid import uuid4
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
        # Support both the canonical source layout and copied container context.
        candidates=(Path(__file__).resolve().parent/"backend/tests",
                    Path(__file__).resolve().parent.parent/"supervoid-backend/tests")
        sys.path.insert(0,str(next(p for p in candidates if p.is_dir())))
        from fixture_repository import FixtureProjects
        from supervoid_engine_backend.auth import HumanAccess,Binding
        from supervoid_engine_backend.projects import HumanPrincipal,Projects
        from local_auth import ISSUER,AUD,CLIENT,policy_for
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.revoked=set()
        self.uid=lambda:str(uuid4())
        kid=self.uid();sub=self.uid();self.jti=self.uid()
        self.binding=Binding(HumanPrincipal(self.uid(),self.uid()),"developer")
        outer=self
        class Directory:
            def resolve(self,iss,s,j):
                return outer.binding if iss==ISSUER and s==sub and j not in outer.revoked else None
        key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        self.access=HumanAccess(policy_for({"kid":kid,"public_key":key.public_key().public_bytes(Encoding.PEM,PublicFormat.SubjectPublicKeyInfo).decode()}),Directory())
        self.now=int(time.time());self.mono=time.monotonic();n=self.now
        self.token=jwt.encode(dict(iss=ISSUER,aud=AUD,client_id=CLIENT,sub=sub,iat=n,nbf=n,exp=n+240,jti=self.jti,scope="projects:read projects:write"),key,algorithm="RS256",headers={"typ":"at+jwt","kid":kid})
        from supervoid_engine_backend.portal import Portal
        from supervoid_engine_backend.reports import Reports
        from fixture_reports import FixtureReports
        from fixture_portal import FixturePortal
        db=FixtureProjects(Path(self.tmp.name)/"test.sqlite",create=True)
        self.api=build_portal_app(human=self.access,projects=Projects(db),reports=Reports(FixtureReports(db,create=True)),portal=Portal(FixturePortal(db)))
        self.c=TestClient(Gate({},lambda:None,self.api,self.access),base_url="http://127.0.0.1:8766")
        self.addCleanup(self.c.close)
        self.origin={"Origin":"http://127.0.0.1:8766"}
    def login(self):
        return self.c.post("/api/v1/session/login",headers={**self.origin,"Authorization":"Bearer "+self.token})
    def test_assessment_preview_browser_transport_is_scoped_and_opt_in(self):
        from supervoid_engine_backend.objective_catalog_candidate import ObjectiveCard,ObjectiveCatalog,Property,Maturity
        from fixture_repository import FixtureProjects
        from fixture_assessments import FixtureAssessments
        from fixture_reports import FixtureReports
        from fixture_portal import FixturePortal
        from supervoid_engine_backend.projects import Projects, NewProject
        from supervoid_engine_backend.assessments import Assessments
        from supervoid_engine_backend.reports import Reports
        from supervoid_engine_backend.portal import Portal
        from pathlib import Path
        db=FixtureProjects(Path(self.tmp.name)/"assessment.sqlite",create=True)
        project=Projects(db).create(self.binding.principal,NewProject(self.uid(),"Review"))[0]
        repo=FixtureAssessments(db);repo.install_fixture_schema()
        with db.connection() as con:
            con.execute("INSERT INTO fixture_objective VALUES (?,?,?)",("AE-OBJ-001","v1",1))
        api=build_portal_app(human=self.access,projects=Projects(db),
            reports=Reports(FixtureReports(db,create=True)),portal=Portal(FixturePortal(db)),
            assessment_service=Assessments(repo),assessment_browser_transport=True,
            objective_preview=ObjectiveCatalog((ObjectiveCard("AE-OBJ-001","v1",Property.INTEGRITY,
                "Can a reporter change review status?","Synthetic scope",("Isolated review",),(),
                "a"*64,Maturity.SYNTHETIC),)))
        client=TestClient(Gate({},lambda:None,api,self.access,assessment_preview=True),
                          base_url="http://127.0.0.1:8766")
        self.addCleanup(client.close)
        path="/api/v1/projects/"+project.project_id+"/assessments"
        payload={"request_id":self.uid(),"name":"Review","objective_id":"AE-OBJ-001","objective_revision":"v1"}
        self.assertEqual(self.c.post(path,json=payload).status_code,404)
        self.assertEqual(client.post(path,json=payload).status_code,401)
        self.assertEqual(client.post("/api/v1/session/login",headers={**self.origin,"Authorization":"Bearer "+self.token}).status_code,200)
        self.assertEqual(client.post(path,json=payload).status_code,403)
        created=client.post(path,json=payload,headers=self.origin)
        self.assertEqual(created.status_code,201,created.text)
        record=created.json();self.assertFalse(record["execution_authorized"])
        self.assertEqual(client.get(path+"/"+record["assessment_id"]).json(),record)
        self.assertEqual(client.get(path+"?limit=1").json()["items"],[record])
        self.assertEqual(client.get(path+"?limit=1&limit=2").status_code,400)
        objective=path+"/"+record["assessment_id"]+"/objective"
        self.assertEqual(client.get(objective).json()["source_digest"],"a"*64)
        self.assertEqual(client.post(objective,json={},headers=self.origin).status_code,404)
        self.assertEqual(client.get(path+"/"+record["assessment_id"],headers={"Authorization":"AtlasBrowser "+client.cookies.get("atlas_local_session")}).status_code,401)
        self.assertEqual(client.post(path+"/"+record["assessment_id"]+"/run",json={},headers=self.origin).status_code,404)
        self.revoked.add(self.jti)
        self.assertEqual(client.get(path+"/"+record["assessment_id"]).status_code,401)
    def test_session_survives_login_token_expiry_and_refresh(self):
        from unittest.mock import patch
        r=self.login();self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json(),{"authenticated":True})
        cookie=r.headers["set-cookie"].lower()
        self.assertIn("httponly",cookie);self.assertIn("samesite=strict",cookie)
        self.assertNotIn(self.token,r.text)
        with patch("supervoid_engine_backend.auth.time.monotonic",return_value=self.mono+300):
            self.assertEqual(self.c.get("/api/v1/session").status_code,200)
            self.assertEqual(self.c.get("/api/v1/projects").status_code,200)
        self.assertEqual(self.login().status_code,401)
    def test_independent_instance_rejects_foreign_credentials(self):
        import jwt
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
        from supervoid_engine_backend.auth import HumanAccess
        from local_auth import policy_for
        key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        kid=jwt.get_unverified_header(self.token)["kid"]
        other=HumanAccess(policy_for({"kid":kid,"public_key":key.public_key().public_bytes(
            Encoding.PEM,PublicFormat.SubjectPublicKeyInfo).decode()}),self.access._directory)
        c=TestClient(Gate({},lambda:None,None,other,host_port=18766),
                     base_url="http://127.0.0.1:18766")
        self.addCleanup(c.close)
        self.assertEqual(self.login().status_code,200)
        handle=self.c.cookies.get("atlas_local_session")
        origin={"Origin":"http://127.0.0.1:18766"}
        self.assertEqual(c.post("/api/v1/session/login",headers={
            **origin,"Authorization":"Bearer "+self.token}).status_code,401)
        self.assertEqual(c.get("/api/v1/session",headers={
            "Cookie":"atlas_local_session_18766="+handle}).status_code,401)
        claims=jwt.decode(self.token,options={"verify_signature":False})
        claims["jti"]=self.uid()
        valid=jwt.encode(claims,key,algorithm="RS256",headers={"typ":"at+jwt","kid":kid})
        self.assertEqual(c.post("/api/v1/session/login",headers={
            **origin,"Authorization":"Bearer "+valid}).status_code,200)
        self.assertEqual(c.get("/api/v1/session").status_code,200)

    def test_absolute_expiration(self):
        from unittest.mock import patch
        from supervoid_engine_backend.auth import BROWSER_LIFETIME
        self.assertEqual(self.login().status_code,200)
        with patch("supervoid_engine_backend.auth.time.monotonic",return_value=self.mono+BROWSER_LIFETIME+10):
            self.assertEqual(self.c.get("/api/v1/session").status_code,401)
            self.assertEqual(self.c.get("/api/v1/projects").status_code,401)
    def test_cli_revocation_and_role_change(self):
        from supervoid_engine_backend.auth import Binding
        self.assertEqual(self.login().status_code,200)
        self.binding=Binding(self.binding.principal,"reader")
        self.assertEqual(self.c.post("/api/v1/projects",json={"name":"test","request_id":self.uid()},headers=self.origin).status_code,403)
        self.revoked.add(self.jti)
        self.assertEqual(self.c.get("/api/v1/projects").status_code,401)
    def test_logout_invalidates_captured_cookie(self):
        self.assertEqual(self.login().status_code,200)
        cookie=self.c.cookies.get("atlas_local_session")
        self.assertEqual(self.c.post("/api/v1/session/logout",headers=self.origin).json(),{"authenticated":False})
        self.assertEqual(self.c.get("/api/v1/projects",headers={"Cookie":"atlas_local_session="+cookie}).status_code,401)
        self.assertEqual(self.login().status_code,401)
    def test_origin_and_ambiguous_credentials(self):
        self.assertEqual(self.c.post("/api/v1/session/login",headers={"Authorization":"Bearer "+self.token}).status_code,403)
        self.assertEqual(self.login().status_code,200)
        body={"name":"test","request_id":self.uid()}
        self.assertEqual(self.c.post("/api/v1/projects",json=body).status_code,403)
        self.assertEqual(self.c.post("/api/v1/projects",json=body,headers={"Origin":"https://evil.invalid"}).status_code,403)
        self.assertEqual(self.c.get("/api/v1/projects",headers={"Authorization":"Bearer "+self.token}).status_code,401)
        created=self.c.post("/api/v1/projects",json=body,headers=self.origin)
        self.assertEqual(created.status_code,201)
        self.assertEqual(self.c.get("/api/v1/projects/"+created.json()["project_id"]+"/dashboard").status_code,200)
        self.assertEqual(self.c.get("/api/v1/portal/knowledge").status_code,200)
        self.assertEqual(self.c.post("/api/v1/session/logout").status_code,403)
    def test_internal_header_and_duplicate_cookies_refused(self):
        self.assertEqual(self.login().status_code,200)
        cookie=self.c.cookies.get("atlas_local_session")
        self.assertEqual(self.c.get("/api/v1/projects",headers={"Authorization":"AtlasBrowser "+cookie}).status_code,401)
        self.assertEqual(self.c.get("/api/v1/projects",headers={"Cookie":f"atlas_local_session={cookie}; atlas_local_session={cookie}"}).status_code,401)
        self.assertEqual(self.c.post("/api/v1/execute",json={},headers=self.origin).status_code,404)

    def test_objective_catalog_transport_is_opt_in_authenticated_and_read_only(self):
        from pathlib import Path
        from fixture_repository import FixtureProjects
        from fixture_reports import FixtureReports
        from fixture_portal import FixturePortal
        from supervoid_engine_backend.projects import Projects
        from supervoid_engine_backend.reports import Reports
        from supervoid_engine_backend.portal import Portal
        from catalog_manifest import load_runtime_catalog
        base=Path(__file__).resolve().parent
        wheels=base/"wheelhouse" if (base/"wheelhouse").is_dir() else base.parent/"release/wheelhouse"
        catalog=load_runtime_catalog(base/"objective_catalog.json",wheels)
        db=FixtureProjects(Path(self.tmp.name)/"objectives.sqlite",create=True)
        api=build_portal_app(human=self.access,projects=Projects(db),
            reports=Reports(FixtureReports(db,create=True)),portal=Portal(FixturePortal(db)),objective_preview=catalog)
        path="/api/v1/portal/objectives-preview"
        disabled=TestClient(Gate({},lambda:None,api,self.access),base_url="http://127.0.0.1:8766")
        self.addCleanup(disabled.close)
        self.assertEqual(disabled.get(path).status_code,404)
        c=TestClient(Gate({},lambda:None,api,self.access,objective_preview=True),base_url="http://127.0.0.1:8766")
        self.addCleanup(c.close)
        self.assertEqual(c.get(path).status_code,401)
        self.assertEqual(c.post("/api/v1/session/login",headers={**self.origin,"Authorization":"Bearer "+self.token}).status_code,200)
        response=c.get(path+"?limit=1&property=integrity")
        self.assertEqual(response.status_code,200,response.text)
        item=response.json()["items"][0]
        self.assertEqual(item["objective_id"],"AE-OBJ-001")
        self.assertEqual(item["maturity"],"synthetic-only")
        self.assertFalse(item["execution_authorized"])
        self.assertFalse(item["assessment_creation_authorized"])
        self.assertEqual(c.get(path+"?limit=1&limit=2").status_code,400)
        self.assertEqual(c.get(path+"?token=private").status_code,400)
        self.assertEqual(c.get(path,headers={"Origin":"https://evil.invalid"}).status_code,403)
        self.assertEqual(c.post(path,json={}).status_code,404)
        self.assertEqual(c.get("/api/v2/portal/objectives").status_code,404)

    def test_objective_manifest_rejects_invalid_sources_before_display(self):
        import json,shutil,tempfile
        from pathlib import Path
        from catalog_manifest import load_runtime_catalog
        base=Path(__file__).resolve().parent
        wheelhouse=base/"wheelhouse" if (base/"wheelhouse").is_dir() else base.parent/"release/wheelhouse"
        data=json.loads((base/"objective_catalog.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);wheels=root/"wheels";wheels.mkdir()
            source=data["sources"][0]
            shutil.copyfile(wheelhouse/source["wheel"],wheels/source["wheel"])
            manifest=root/"manifest.json"
            for change in ({"wheel":"../outside.whl"},{"wheel_sha256":"0"*64},
                           {"objective_id":"OTHER"},{"property":"not-a-property"},
                           {"maturity":"released"},{"unexpected":"field"}):
                altered={"schema_version":1,"sources":[source|change]}
                manifest.write_text(json.dumps(altered),encoding="utf-8")
                with self.subTest(change=change),self.assertRaises(ValueError):
                    load_runtime_catalog(manifest,wheels)
            manifest.write_text('{"schema_version":1,"schema_version":1,"sources":[]}',encoding="utf-8")
            with self.assertRaises(ValueError):load_runtime_catalog(manifest,wheels)
            manifest.write_bytes(b" "*65537)
            with self.assertRaises(ValueError):load_runtime_catalog(manifest,wheels)

    def test_objective_v1_is_additive_and_uses_the_pinned_descriptor(self):
        import json
        from pathlib import Path
        from catalog_manifest import load_runtime_catalog
        base=Path(__file__).resolve().parent
        root=base.parent
        wheels=base/"wheelhouse" if (base/"wheelhouse").is_dir() else root/"release/wheelhouse"
        catalog=load_runtime_catalog(base/"objective_catalog.json",wheels)
        legacy=catalog.get("AE-OBJ-001","candidate-v0.1.1")
        v1=catalog.get("AE-OBJ-001","v1")
        self.assertIsNotNone(legacy)
        self.assertIsNotNone(v1)
        self.assertEqual(v1["source_digest"],legacy["source_digest"])
        self.assertEqual(v1["source_digest"],"4d6587e8bba93714f0c7c326ed58b76241e619240e7694deec72d5234ccd6c18")
        self.assertFalse(v1["execution_authorized"])
        self.assertFalse(v1["assessment_creation_authorized"])
        # The repository knowledge record identifies the objective's own
        # revision. The wheel distribution version is a separate value.
        knowledge=root/"packages/supervoid-ske/src/supervoid_engine_ske/data/knowledge.json"
        if knowledge.is_file():
            records=json.loads(knowledge.read_text())["records"]
            objective=next(x for x in records if x["id"]=="AE-OBJ-001" and x["kind"]=="objective")
            self.assertEqual(objective["rev"],1)
            self.assertEqual(objective["data"]["expectation"]["id"],"AE-EXP-001")

if __name__=="__main__":unittest.main()
