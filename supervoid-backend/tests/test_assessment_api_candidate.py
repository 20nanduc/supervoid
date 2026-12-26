"""Bearer identity binding with inert fixtures, no PostgreSQL or portal mount."""
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from uuid import UUID
import time
import unittest
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from fixture_repository import FixtureProjects
from fixture_assessments import FixtureAssessments
from test_auth import Directory, pem
from supervoid_engine_backend.projects import HumanPrincipal, Projects, NewProject
from supervoid_engine_backend.assessments import Assessments
from supervoid_engine_backend.auth import Binding, HumanAccess, TokenPolicy
from supervoid_engine_backend.assessment_api_candidate import build_assessment_candidate_app
from supervoid_engine_backend.assessment_postgres_candidate import PostgresAssessmentCandidate
from supervoid_engine_backend.assessment_session_postgres_candidate import SessionBoundAssessmentCandidate
import test_assessment_session_postgres_candidate as session_fixture


def uid(): return str(uuid4())


class AssessmentApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.projects_repo = FixtureProjects(Path(self.tmp.name) / "fixture.sqlite", create=True)
        self.owner = HumanPrincipal(uid(),uid())
        self.other = HumanPrincipal(uid(),uid())
        self.project = Projects(self.projects_repo).create(self.owner,NewProject(uid(),"Project"))[0]
        self.repository = FixtureAssessments(self.projects_repo)
        self.repository.install_fixture_schema()
        with self.projects_repo.connection() as db:
            db.execute("INSERT INTO fixture_objective VALUES (?,?,?)",("OBJ-1","v1",1))
        self.directory = Directory()
        self.issuer = "https://issuer.example"
        self.directory.entries[(self.issuer,"owner")] = Binding(self.owner,"developer")
        self.directory.entries[(self.issuer,"other")] = Binding(self.other,"developer")
        self.directory.entries[(self.issuer,"reader")] = Binding(self.owner,"reader")
        self.access = HumanAccess(TokenPolicy(self.issuer,"portal","test-client",{"key":pem(self.key)}),self.directory)
        self.client = TestClient(build_assessment_candidate_app(
            human=self.access,service=Assessments(self.repository)))
        self.addCleanup(self.client.close)
        self.path = "/api/v1/projects/" + self.project.project_id + "/assessments"
        self.body = {"request_id":uid(),"name":"Example","objective_id":"OBJ-1","objective_revision":"v1"}

    def headers(self, subject="owner", scope="projects:read projects:write", **claims):
        now=int(time.time())
        token=jwt.encode({"iss":self.issuer,"aud":"portal","sub":subject,"client_id":"test-client",
            "iat":now-1,"nbf":now-1,"exp":now+90,"jti":uid(),"scope":scope}|claims,
            self.key,algorithm="RS256",headers={"typ":"at+jwt","kid":"key"})
        return {"Authorization":"Bearer "+token}

    def test_verified_identity_create_retry_and_read(self):
        first=self.client.post(self.path,json=self.body,headers=self.headers())
        second=self.client.post(self.path,json=self.body,headers=self.headers())
        self.assertEqual((first.status_code,second.status_code),(201,200))
        self.assertEqual(first.json(),second.json())
        self.assertFalse(first.json()["execution_authorized"])
        read=self.client.get(self.path+"/"+first.json()["assessment_id"],headers=self.headers())
        self.assertEqual(read.json(),first.json())

    def test_spoofed_body_identity_rejected_without_echo(self):
        for field in ("actor_id","user_id","organization_id","role","project_id","assessment_id"):
            with self.subTest(field=field):
                res=self.client.post(self.path,json=self.body|{field:"sensitive-marker"},headers=self.headers())
                self.assertEqual(res.status_code,422)
                self.assertNotIn("sensitive-marker",res.text)
        with self.projects_repo.connection() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM fixture_assessment").fetchone()[0],0)

    def test_foreign_claims_and_headers_do_not_override_verified_principal(self):
        headers=self.headers("other",user_id=self.owner.user_id,organization_id=self.owner.organization_id)
        headers["X-User-ID"]=self.owner.user_id
        res=self.client.post(self.path,json=self.body,headers=headers)
        self.assertEqual(res.status_code,404)
        with self.projects_repo.connection() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM fixture_assessment").fetchone()[0],0)

    def test_foreign_project_read_and_conflicting_retry(self):
        first=self.client.post(self.path,json=self.body,headers=self.headers())
        self.assertEqual(first.status_code,201)
        read=self.client.get(self.path+"/"+first.json()["assessment_id"],headers=self.headers("other"))
        self.assertEqual(read.status_code,404)
        conflict=self.client.post(self.path,json=self.body|{"name":"Different"},headers=self.headers())
        self.assertEqual(conflict.status_code,409)

    def test_expired_token_does_not_create(self):
        now=int(time.time())
        headers=self.headers(iat=now-100,nbf=now-99,exp=now-1)
        self.assertEqual(self.client.post(self.path,json=self.body,headers=headers).status_code,401)
        with self.projects_repo.connection() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM fixture_assessment").fetchone()[0],0)

    def test_read_only_scope_and_role_cannot_create(self):
        for headers in (self.headers(scope="projects:read"),self.headers("reader")):
            with self.subTest(headers=headers["Authorization"][:7]):
                res=self.client.post(self.path,json=self.body,headers=headers)
                self.assertEqual(res.status_code,403)

    def test_bad_auth_and_untrusted_browser_header_do_not_call_storage(self):
        for headers in ({},{"Authorization":"Bearer bad"},{"Authorization":"AtlasBrowser "+"A"*43}):
            with self.subTest(headers=list(headers)):
                self.assertEqual(self.client.post(self.path,json=self.body,headers=headers).status_code,401)
        with self.projects_repo.connection() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM fixture_assessment").fetchone()[0],0)

    def test_default_closed_and_no_execution_endpoint(self):
        with TestClient(build_assessment_candidate_app()) as client:
            self.assertEqual(client.post(self.path,json=self.body,headers=self.headers()).status_code,503)
        self.assertEqual(self.client.post(self.path+"/run",headers=self.headers()).status_code,405)

    def test_explicitly_unbound_postgres_repository_cannot_be_mounted(self):
        calls=[]
        def connect():
            calls.append(True)
            raise AssertionError("must not connect")
        unsafe=PostgresAssessmentCandidate(connect,acknowledge_disposable_identity_risk=True)
        with self.assertRaisesRegex(ValueError,"unbound database actor"):
            build_assessment_candidate_app(human=self.access,service=Assessments(unsafe))
        self.assertEqual(calls,[])

    def test_session_repository_candidate_create_through_api(self):
        conn=session_fixture.Connection([(
            UUID(self.owner.organization_id),UUID(self.owner.user_id)),"created"])
        repository=SessionBoundAssessmentCandidate(lambda actor:conn,
            acknowledge_disposable_identity_risk=True)
        with TestClient(build_assessment_candidate_app(human=self.access,service=Assessments(repository))) as client:
            response=client.post(self.path,json=self.body,headers=self.headers())
        self.assertEqual(response.status_code,201)
        self.assertEqual(response.json()["project_id"],self.project.project_id)
        self.assertFalse(response.json()["execution_authorized"])
        self.assertEqual((conn.commits,conn.rollbacks,conn.closes),(1,0,1))

    def test_session_repository_api_rejects_wrong_database_identity(self):
        conn=session_fixture.Connection([(
            UUID(self.owner.organization_id),UUID(self.owner.user_id))])
        repository=SessionBoundAssessmentCandidate(lambda actor:conn,
            acknowledge_disposable_identity_risk=True)
        with TestClient(build_assessment_candidate_app(human=self.access,service=Assessments(repository))) as client:
            response=client.post(self.path,json=self.body,headers=self.headers("other"))
        self.assertEqual(response.status_code,404)
        self.assertEqual(len(conn.queries),2)
        self.assertEqual((conn.commits,conn.rollbacks,conn.closes),(0,1,1))

    def test_body_guard_rejects_duplicates_oversize_and_query(self):
        self.assertEqual(self.client.post(self.path,content=b'{"name":"a","name":"b"}',
            headers=self.headers()|{"Content-Type":"application/json"}).status_code,400)
        self.assertEqual(self.client.post(self.path,content=b"x"*16385,
            headers=self.headers()|{"Content-Type":"application/json"}).status_code,413)
        self.assertEqual(self.client.post(self.path+"?actor_id="+uid(),json=self.body,
            headers=self.headers()).status_code,400)

    def test_revocation_blocks_replay(self):
        header=self.headers()
        first=self.client.post(self.path,json=self.body,headers=header)
        self.assertEqual(first.status_code,201)
        claims=jwt.decode(header["Authorization"][7:],options={"verify_signature":False})
        self.directory.revoked.add((self.issuer,claims["jti"]))
        self.assertEqual(self.client.post(self.path,json=self.body,headers=header).status_code,401)


if __name__=="__main__": unittest.main()
