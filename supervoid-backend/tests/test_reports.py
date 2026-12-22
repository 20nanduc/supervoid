import tempfile,time,unittest
from pathlib import Path
from uuid import uuid4
from dataclasses import replace
from fastapi.testclient import TestClient
from cryptography.hazmat.primitives.asymmetric import rsa
import jwt
from supervoid_engine_backend.auth import HumanAccess,TokenPolicy,Binding
from supervoid_engine_backend.projects import Projects,HumanPrincipal,NewProject
from supervoid_engine_backend.reports import *
from supervoid_engine_backend.report_api import build_report_app
from fixture_repository import FixtureProjects
from fixture_reports import FixtureReports
from test_auth import Directory,pem

def uid():return str(uuid4())
NOW=1000
SECRET="a"*64
ISS="https://issuer.example"
class ReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.db=FixtureProjects(Path(self.tmp.name)/"db.sqlite",create=True)
        self.projects=Projects(self.db)
        self.p=HumanPrincipal(uid(),uid())
        self.other=HumanPrincipal(uid(),self.p.user_id)
        self.same=HumanPrincipal(self.p.organization_id,uid())
        self.pid=self.projects.create(self.p,NewProject(uid(),"Fixture"))[0].project_id
        self.rid=uid()
        self.store=FixtureReports(self.db,create=True)
        self.g=MachineGrant(uid(),self.p.organization_id,self.pid,uid(),1,digest(SECRET.encode()),
                           "1"*64,"2"*64,SDK_SHA,NOW-1,NOW+10)
        self.calls=0
        self.machine=MachineAccess(self.lookup,lambda:NOW)
        self.directory=Directory()
        for label,principal in (("owner",self.p),("foreign",self.other),("same",self.same)):
            self.directory.entries[(ISS,label)]=Binding(principal,"reader")
        self.human=HumanAccess(TokenPolicy(ISS,"portal","browser",{"key":pem(self.key)}),self.directory)
        self.client=TestClient(build_report_app(machine=self.machine,human=self.human,reports=Reports(self.store)))
        self.addCleanup(self.client.close)
        self.payload={"schema_version":1,"mode":MODE,"project_id":self.pid,"run_id":self.rid,
            "config_sha256":self.g.config_sha256,"scope_sha256":self.g.scope_sha256,
            "report_sha256":"3"*64,"lifecycle_sha256":"4"*64,"sdk_sha256":SDK_SHA,
            "execution":"complete","fixture_verdict":"FAIL","recovery":"verified",
            "security_verdict":None,"execution_authorized":False,"publication":"not-published","sequence":1,"final":True}
        self.route="/api/v1/sync/reports";self.read=f"/api/v1/projects/{self.pid}/reports/{self.rid}"
    def lookup(self,cid):
        self.calls+=1
        return self.g if cid==self.g.credential_id else None
    def mh(self):
        return {"Authorization":"AtlasMachine "+self.g.credential_id+"."+SECRET,"Content-Type":"application/json"}
    def hh(self,who="owner",**claims):
        now=int(time.time())
        c={"iss":ISS,"aud":"portal","client_id":"browser","sub":who,"jti":uid(),"scope":"projects:read",
           "iat":now-1,"nbf":now-1,"exp":now+90}|claims
        return {"Authorization":"Bearer "+jwt.encode(c,self.key,algorithm="RS256",headers={"typ":"at+jwt","kid":"key"})}
    def send(self,data=None,headers=None,raw=None,client=None):
        return (client or self.client).post(self.route,content=raw if raw is not None else canonical(self.payload if data is None else data),
                                            headers=self.mh() if headers is None else headers)
    def counts(self):
        with self.db.connection() as c:
            return tuple(c.execute("SELECT count(*) FROM "+t).fetchone()[0] for t in ("report_summary","report_accept_audit"))
    def test_default_locked(self):
        with TestClient(build_report_app()) as c:
            self.assertEqual(self.send(client=c).status_code,503)
            self.assertEqual(c.get(self.read).status_code,503)
        with self.assertRaises(ValueError):build_report_app(machine=self.machine)
    def test_accept_read_exact(self):
        r=self.send();self.assertEqual(r.status_code,201)
        v=r.json();self.assertEqual(v["summary_sha256"],digest(canonical(self.payload)))
        self.assertIsNone(v["security_verdict"]);self.assertFalse(v["execution_authorized"])
        self.assertEqual(v["provenance"],"unverified-fixture-reference")
        self.assertEqual(self.client.get(self.read,headers=self.hh()).json(),{"summary":self.payload,"receipt":v})
        self.assertEqual(self.counts(),(1,1))
    def test_retry_restart_lost_ack(self):
        a=self.send();self.assertEqual(a.status_code,201)
        with TestClient(build_report_app(machine=self.machine,human=self.human,reports=Reports(FixtureReports(self.db)))) as c:
            b=self.send(client=c);self.assertEqual(b.status_code,200);self.assertEqual(a.json(),b.json())
        self.assertEqual(self.counts(),(1,1))
    def test_conflicting_retry(self):
        self.assertEqual(self.send().status_code,201)
        self.assertEqual(self.send(self.payload|{"report_sha256":"5"*64}).status_code,409)
        self.assertEqual(self.counts(),(1,1))
    def test_all_four_outcomes(self):
        for execution,verdict,recovery in (("complete","PASS","verified"),("complete","FAIL","verified"),
            ("incomplete","FAIL","quarantined"),("complete","INCONCLUSIVE","verified")):
            r=self.send(self.payload|{"run_id":uid(),"execution":execution,"fixture_verdict":verdict,"recovery":recovery})
            self.assertEqual(r.status_code,201);self.assertIsNone(r.json()["security_verdict"])
        self.assertEqual(self.counts(),(4,4))
    def test_reject_simulation_and_actual_claims(self):
        for extra in ({"mode":"OFFLINE_SYNC_SIMULATION"},{"mode":"LOCAL_FIXTURE_EXPORT_ONLY"},{"security_verdict":"FAIL"},
                      {"execution_authorized":True},{"publication":"published"},{"provenance":"verified"}):
            self.assertEqual(self.send(self.payload|extra).status_code,400)
        self.assertEqual(self.counts(),(0,0))
    def test_ambiguous_json(self):
        raw=canonical(self.payload)
        for invalid in (raw+b"\n",raw.replace(b'"schema_version":1',b'"schema_version":1,"schema_version":1'), b'{"x":NaN}',b'\xff',b'{'):
            self.assertEqual(self.send(raw=invalid).status_code,400)
    def test_field_and_type_bounds(self):
        for extra in ({"final":False},{"sequence":True},{"sequence":2},{"schema_version":True},
                      {"fixture_verdict":"SECURE"},{"run_id":"x"},{"report_sha256":"x"},{"recovery":"quarantined"},
                      {"organization_id":self.p.organization_id},{"raw_prompt":"payload"}):
            self.assertEqual(self.send(self.payload|extra).status_code,400)
        self.assertEqual(self.counts(),(0,0))
    def test_body_size_encoding_media(self):
        self.assertEqual(self.send(raw=b"x"*8193).status_code,413)
        for h in ({"Content-Type":"text/plain"},{"Content-Encoding":"gzip"}):
            self.assertEqual(self.send(headers=self.mh()|h).status_code,415)
    def test_scope_binding(self):
        for extra in ({"project_id":uid()},{"config_sha256":"5"*64},{"scope_sha256":"6"*64}):
            self.assertEqual(self.send(self.payload|extra).status_code,404)
        self.assertEqual(self.counts(),(0,0))
    def test_wrong_org_grant(self):
        self.g=replace(self.g,organization_id=self.other.organization_id)
        self.assertEqual(self.send().status_code,404)
    def test_missing_wrong_secret_and_id(self):
        for h in ({"Content-Type":"application/json"},self.mh()|{"Authorization":"AtlasMachine "+uid()+"."+SECRET},
                  self.mh()|{"Authorization":"AtlasMachine "+self.g.credential_id+"."+"b"*64}):
            self.assertEqual(self.send(headers=h).status_code,401)
    def test_distribution_human_separation(self):
        self.assertEqual(self.send(headers=self.hh()|{"Content-Type":"application/json"}).status_code,401)
        self.assertEqual(self.send(headers=self.mh()|{"Authorization":"Basic eA=="}).status_code,401)
        self.assertEqual(self.client.get(self.read,headers=self.mh()).status_code,401)
    def test_duplicate_header(self):
        h=list(self.mh().items())+[("Authorization",self.mh()["Authorization"])]
        self.assertEqual(self.send(headers=h).status_code,401)
    def test_expiry_future_revocation(self):
        original=self.g
        for g in (replace(original,valid_until=NOW),replace(original,valid_from=NOW+1),replace(original,enabled=False)):
            self.g=g;self.assertEqual(self.send().status_code,401)
    def test_revoked_after_lost_ack(self):
        self.assertEqual(self.send().status_code,201)
        self.g=replace(self.g,enabled=False)
        self.assertEqual(self.send().status_code,401);self.assertEqual(self.counts(),(1,1))
    def test_rotation_and_idempotent_retry(self):
        old_headers=self.mh();a=self.send()
        self.g=replace(self.g,credential_id=uid(),generation=2)
        self.assertEqual(self.send(headers=old_headers).status_code,401)
        b=self.send();self.assertEqual(b.status_code,200);self.assertEqual(a.json(),b.json())
        self.assertEqual(self.counts(),(1,1))
    def test_revocation_during_admission(self):
        def lookup(cid):
            self.calls+=1
            return self.g if self.calls==1 else replace(self.g,enabled=False)
        with TestClient(build_report_app(machine=MachineAccess(lookup,lambda:NOW),human=self.human,reports=Reports(self.store))) as c:
            self.assertEqual(self.send(client=c).status_code,401)
        self.assertEqual(self.counts(),(0,0))
    def test_directory_outage(self):
        def fail(_):raise RuntimeError("private secret")
        with TestClient(build_report_app(machine=MachineAccess(fail,lambda:NOW),human=self.human,reports=Reports(self.store))) as c:
            r=self.send(client=c);self.assertEqual(r.status_code,503);self.assertNotIn("private",r.text)
    def test_cross_org_and_same_org_nonmember_read(self):
        self.send()
        a=self.client.get(self.read,headers=self.hh("foreign"))
        b=self.client.get(self.read,headers=self.hh("same"))
        c=self.client.get(self.read.replace(self.rid,uid()),headers=self.hh())
        self.assertEqual((a.status_code,b.status_code,c.status_code),(404,404,404))
        self.assertEqual(a.content,b.content);self.assertEqual(b.content,c.content)
    def test_explicit_membership_and_revocation(self):
        self.send()
        with self.db.connection() as c:c.execute("INSERT INTO project_member VALUES (?,?,?,?)",(self.same.organization_id,self.pid,self.same.user_id,"viewer"))
        self.assertEqual(self.client.get(self.read,headers=self.hh("same")).status_code,200)
        with self.db.connection() as c:c.execute("DELETE FROM project_member WHERE user_id=?",(self.same.user_id,))
        self.assertEqual(self.client.get(self.read,headers=self.hh("same")).status_code,404)
    def test_human_revocation(self):
        self.send();token_id=uid();h=self.hh(jti=token_id)
        self.assertEqual(self.client.get(self.read,headers=h).status_code,200)
        self.directory.revoked.add((ISS,token_id))
        self.assertEqual(self.client.get(self.read,headers=h).status_code,401)
    def test_audit_failure_rolls_back(self):
        with self.db.connection() as c:c.execute("CREATE TRIGGER reject_audit BEFORE INSERT ON report_accept_audit BEGIN SELECT RAISE(ABORT,'test'); END")
        self.assertEqual(self.send().status_code,503);self.assertEqual(self.counts(),(0,0))
    def test_stored_tamper(self):
        self.send()
        with self.db.connection() as c:c.execute("UPDATE report_summary SET raw=?",(b"{}",))
        self.assertEqual(self.client.get(self.read,headers=self.hh()).status_code,503)
        self.assertEqual(self.send().status_code,503)
    def test_no_command_or_query(self):
        for route in ("/execute","/api/v1/enroll","/upload"):
            self.assertEqual(self.client.post(route,headers=self.mh()).status_code,404)
        self.assertEqual(self.client.post(self.route+"?token=x",headers=self.mh(),content=canonical(self.payload)).status_code,400)
        self.assertEqual(self.client.get(self.read+"?token=x",headers=self.hh()).status_code,400)
        self.assertFalse(self.client.get("/health/live").json()["execution_authorized"])
