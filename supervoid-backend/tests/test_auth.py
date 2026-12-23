import base64,json,time,tempfile,unittest
from pathlib import Path
from uuid import uuid4
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
from fastapi.testclient import TestClient
from supervoid_engine_backend.auth import TokenPolicy,HumanAccess,Binding
from supervoid_engine_backend.api import build_app
from supervoid_engine_backend.projects import Projects,HumanPrincipal,NewProject
from fixture_repository import FixtureProjects

def uid():return str(uuid4())
def pem(key):return key.public_key().public_bytes(Encoding.PEM,PublicFormat.SubjectPublicKeyInfo)
def b64(raw):return base64.urlsafe_b64encode(raw).decode().rstrip("=")

class Directory:
    def __init__(self):self.entries={};self.revoked=set();self.offline=False;self.calls=0
    def resolve(self,iss,sub,jti):
        self.calls+=1
        if self.offline:raise RuntimeError("internal-test-secret")
        if (iss,jti) in self.revoked:return None
        return self.entries.get((iss,sub))

class AuthTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        cls.other_key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.repo=FixtureProjects(Path(self.tmp.name)/"fixture.sqlite",create=True)
        self.projects=Projects(self.repo);self.p=HumanPrincipal(uid(),uid())
        self.other=HumanPrincipal(uid(),uid());self.directory=Directory()
        self.issuer="https://issuer.example";self.audience="atlas-portal";self.client_id="portal-test"
        self.policy=TokenPolicy(self.issuer,self.audience,self.client_id,{"a":pem(self.key)})
        self.directory.entries[(self.issuer,"subject-a")]=Binding(self.p,"developer")
        self.directory.entries[(self.issuer,"subject-b")]=Binding(self.other,"developer")
        self.access=HumanAccess(self.policy,self.directory)
        self.client=TestClient(build_app(access=self.access,project_service=self.projects));self.addCleanup(self.client.close)
        self.body={"request_id":uid(),"name":"Review agent"}
    def claims(self,**update):
        now=int(time.time())
        return {"iss":self.issuer,"aud":self.audience,"sub":"subject-a","client_id":self.client_id,
            "iat":now-1,"nbf":now-1,"exp":now+119,"jti":uid(),"scope":"projects:read projects:write"}|update
    def token(self,claims=None,*,headers=None,key=None):
        return jwt.encode(claims if claims is not None else self.claims(),key or self.key,algorithm="RS256",
                          headers={"typ":"at+jwt","kid":"a"}|(headers or {}))
    def get(self,token,path="/api/v1/projects"):
        return self.client.get(path,headers={"Authorization":"Bearer "+token})
    def post(self,token):
        return self.client.post("/api/v1/projects",json=self.body,headers={"Authorization":"Bearer "+token})
    def test_verified_project_create_and_read(self):
        t=self.token();r=self.post(t);self.assertEqual(r.status_code,201)
        pid=r.json()["project_id"];self.assertEqual(self.get(t,"/api/v1/projects/"+pid).json(),r.json())
        self.assertEqual(self.post(t).status_code,200)
    def test_missing_and_duplicate_headers(self):
        self.assertEqual(self.client.get("/api/v1/projects").status_code,401)
        t=self.token()
        r=self.client.get("/api/v1/projects",headers=[("Authorization","Bearer "+t),("Authorization","Bearer "+t)])
        self.assertEqual(r.status_code,401)
    def test_forged_key_and_tamper(self):
        t=self.token(key=self.other_key)
        self.assertEqual(self.get(t).status_code,401)
        h,b,s=self.token().split(".");payload=self.claims(sub="subject-b")
        self.assertEqual(self.get(h+"."+b64(json.dumps(payload).encode())+"."+s).status_code,401)
        self.assertEqual(self.directory.calls,0)
    def test_wrong_issuer_audience_client(self):
        for c in ({"iss":"https://other.example"},{"aud":"package-registry"},{"client_id":"machine-client"},
                  {"aud":[self.audience]}):
            with self.subTest(c=c):self.assertEqual(self.get(self.token(self.claims(**c))).status_code,401)
    def test_wrong_type_algorithm_and_key(self):
        for h in ({"typ":"JWT"},{"kid":"unknown"},{"jku":"https://untrusted.example/jwks"},{"crit":["x"]}):
            with self.subTest(h=h):self.assertEqual(self.get(self.token(headers=h)).status_code,401)
        none=jwt.encode(self.claims(),key="",algorithm="none",headers={"typ":"at+jwt","kid":"a"})
        self.assertEqual(self.get(none).status_code,401)
    def test_expired_future_and_lifetime(self):
        now=int(time.time())
        for c in ({"iat":now-100,"nbf":now-100,"exp":now-1},{"iat":now+100,"nbf":now+100,"exp":now+200},
                  {"exp":now+600},{"exp":True},{"iat":str(now-1)},{"nbf":now+10}):
            with self.subTest(c=c):self.assertEqual(self.get(self.token(self.claims(**c))).status_code,401)
    def test_missing_claim(self):
        for k in ("sub","iss","aud","exp","iat","nbf","jti","scope","client_id"):
            c=self.claims();del c[k]
            with self.subTest(k=k):self.assertEqual(self.get(self.token(c)).status_code,401)
    def test_malformed_duplicate_or_oversized(self):
        h,b,s=self.token().split(".")
        dup=b64(b'{"alg":"RS256","alg":"RS256","typ":"at+jwt","kid":"a"}')
        for t in ("x",dup+"."+b+"."+s,h+"."+b64(b'{"sub":"x","sub":"y"}')+"."+s,"x"*8193):
            with self.subTest(t=t[:20]):self.assertEqual(self.get(t).status_code,401)
    def test_read_scope_cannot_create(self):
        t=self.token(self.claims(scope="projects:read"))
        self.assertEqual(self.get(t).status_code,200);self.assertEqual(self.post(t).status_code,403)
    def test_directory_role_cannot_be_elevated_by_claims(self):
        self.directory.entries[(self.issuer,"subject-a")]=Binding(self.p,"reader")
        t=self.token(self.claims(role="developer",organization_id=self.other.organization_id))
        self.assertEqual(self.get(t).status_code,200);self.assertEqual(self.post(t).status_code,403)
    def test_unknown_scope_rejected(self):
        for scope in ("packages:read","projects:read projects:read","projects:read packages:read","projects:write"):
            self.assertEqual(self.get(self.token(self.claims(scope=scope))).status_code,401)
    def test_tenant_scope_from_directory_only(self):
        a=self.post(self.token()).json();other=self.token(self.claims(sub="subject-b",
                    organization_id=self.p.organization_id,user_id=self.p.user_id,role="developer"))
        self.assertEqual(self.get(other).json()["items"],[])
        self.assertEqual(self.get(other,"/api/v1/projects/"+a["project_id"]).status_code,404)
    def test_revocation_and_disabled_identity(self):
        c=self.claims();t=self.token(c);self.assertEqual(self.get(t).status_code,200)
        self.directory.revoked.add((self.issuer,c["jti"]));self.assertEqual(self.get(t).status_code,401)
        del self.directory.entries[(self.issuer,"subject-a")]
        self.assertEqual(self.get(self.token()).status_code,401)
    def test_directory_outage_fails_closed(self):
        self.directory.offline=True
        r=self.post(self.token());self.assertEqual(r.status_code,503)
        self.assertNotIn("internal-test-secret",r.text);self.assertEqual(self.projects.list(self.p)["items"],[])
    def test_default_locked_and_partial_composition(self):
        with self.assertRaises(ValueError):build_app(access=self.access)
        with TestClient(build_app()) as c:
            self.assertEqual(c.get("/api/v1/projects",headers={"Authorization":"Bearer "+self.token()}).status_code,503)
    def test_key_policy_rejects_unapproved_configuration(self):
        for k in ({}, {"a":b"bad"}, {"a":pem(rsa.generate_private_key(public_exponent=65537,key_size=1024))}):
            with self.assertRaises(ValueError):TokenPolicy(self.issuer,self.audience,self.client_id,k)
