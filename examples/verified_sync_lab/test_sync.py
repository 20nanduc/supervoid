"""Qualification with installed SDK, real signed human tokens and durable SQLite."""
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"supervoid-backend/src"))
sys.path.insert(0,str(ROOT/"supervoid-backend/tests"))
import tempfile,time,unittest
from uuid import uuid4
from fastapi.testclient import TestClient
from test_portal import PortalTests
sys.path.insert(0,str(ROOT/"supervoid-platform"))
from container_app import Gate
from supervoid_engine_backend.verified_sync import SQLiteVerifiedSync,attach_verified_sync
from supervoid_engine_backend.portal_api import build_portal_app
from supervoid_engine_local.demo import load_demo
from supervoid_engine_local import Workspace
from supervoid_engine_local.sync import PREFIX,packet,digest,sync_exchange,verify_packet
from supervoid_engine_runtime_offline import canonical,parse

class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):PortalTests.setUpClass()
    def setUp(self):
        # Reuse fixture setup without inheriting unrelated test methods.
        self.fixture=PortalTests("test_empty_dashboard");self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        f=self.fixture
        self.now=int(time.time())
        self.repo=SQLiteVerifiedSync(f.db,create=True,clock=lambda:self.now)
        self.app=attach_verified_sync(build_portal_app(human=f.human,projects=f.projects,reports=f.reports,portal=f.portal),
                                      human=f.human,repository=self.repo)
        self.client=TestClient(Gate({},lambda:None,self.app,f.human),base_url="http://127.0.0.1:8766");self.addCleanup(self.client.close)
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        w=Path(self.tmp.name)/"workspace"
        demo=load_demo(w,ROOT/"packages/experimental/offline-evidence/examples")
        self.w=Workspace(w);self.local=demo["project_id"];self.pid=f.pid
        self.run=demo["runs"][0]["run_id"];self.raw=packet(self.w,self.local,self.run,self.pid)
        self.request={"portal_project_id":self.pid,"local_project_id":self.local,"run_id":self.run,"packet_sha256":digest(self.raw)}
    def h(self,who="owner"):return self.fixture.h(who,scope="projects:read projects:write" if who=="owner" else "projects:read")
    def post(self,path,raw,h):
        return self.client.post(path,content=raw,headers=h|{"Content-Type":"application/json"})
    def enroll(self,d=None):
        r=self.post(PREFIX+"/enroll",canonical(d or self.request),self.h())
        self.assertEqual(r.status_code,201,r.text)
        g=r.json();return g,{"Authorization":"AtlasMachine "+g["credential_id"]+"."+g["secret"]}
    def test_full_exchange_and_persisted_read(self):
        def transport(path,auth,raw):
            r=self.post(path,raw,{"Authorization":auth});return r.status_code,r.json()
        result=sync_exchange(self.raw,self.h()["Authorization"].split(" ",1)[1],transport)
        self.assertEqual(result["packet_sha256"],digest(self.raw))
        reopened=SQLiteVerifiedSync(self.fixture.db,clock=lambda:self.now)
        self.assertEqual(reopened.read(self.fixture.p,self.pid,self.run)["receipt"],result)
        r=self.client.get(PREFIX+"/"+self.pid+"/"+self.run,headers=self.h())
        self.assertEqual(r.status_code,200);self.assertIsNone(r.json()["receipt"]["security_verdict"])
        self.assertEqual(self.client.get(PREFIX+"/"+self.pid+"/"+self.run,headers=self.h("foreign")).status_code,404)
    def test_real_loopback_sdk_transfer(self):
        # Dedicated loopback socket; never starts if another service uses the port.
        import socket,threading,uvicorn
        from http.client import HTTPConnection
        sock=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
        sock.bind(("127.0.0.1",0));sock.listen(8)
        port=sock.getsockname()[1]
        server=uvicorn.Server(uvicorn.Config(Gate({},lambda:None,self.app,self.fixture.human,host_port=port),host="127.0.0.1",
                    port=port,log_level="critical",access_log=False,lifespan="off",proxy_headers=False,ws="none"))
        thread=threading.Thread(target=server.run,kwargs={"sockets":[sock]},daemon=True)
        thread.start()
        try:
            deadline=time.monotonic()+8
            while not server.started and thread.is_alive() and time.monotonic()<deadline:time.sleep(.02)
            self.assertTrue(server.started)
            token=self.h()["Authorization"].split(" ",1)[1]
            result=sync_exchange(self.raw,token,portal_port=port)
            self.assertEqual(result["packet_sha256"],digest(self.raw))
            c=HTTPConnection("127.0.0.1",port,timeout=5)
            try:
                c.request("GET",PREFIX+"/"+self.pid+"/"+self.run,headers={"Authorization":"Bearer "+token})
                r=c.getresponse();self.assertEqual(r.status,200)
                self.assertEqual(parse(r.read())["receipt"],result)
            finally:c.close()
        finally:
            server.should_exit=True;thread.join(10);sock.close()
            self.assertFalse(thread.is_alive())
    def test_history_and_transport_boundaries(self):
        _,h=self.enroll()
        self.assertEqual(self.post(PREFIX,self.raw,h).status_code,201)
        path=PREFIX+"/"+self.pid
        self.assertEqual(self.client.get(path,headers=self.h()).json()["run_ids"],[self.run])
        self.assertEqual(self.client.get(path+"?after="+self.run,headers=self.h()).json()["run_ids"],[])
        self.assertEqual(self.client.get(path,headers=self.h("foreign")).status_code,404)
        self.assertEqual(self.client.get(path,headers=self.h()|{"Origin":"https://foreign.invalid"}).status_code,403)
        self.assertEqual(self.client.get(path,headers={"Authorization":"AtlasBrowser "+"a"*43}).status_code,401)
        self.assertEqual(self.client.post("/api/v1/execute",json={}).status_code,404)
    def test_browser_cookie_report_read(self):
        _,h=self.enroll()
        self.assertEqual(self.post(PREFIX,self.raw,h).status_code,201)
        r=self.client.post("/api/v1/session/login",headers=self.h()|{"Origin":"http://127.0.0.1:8766"})
        self.assertEqual(r.status_code,200,r.text)
        path=PREFIX+"/"+self.pid
        self.assertEqual(self.client.get(path).json()["run_ids"],[self.run])
        d=self.client.get(path+"/"+self.run).json()
        self.assertIn("Actual application security verdict: Not established",d["explanation_text"])
        self.assertEqual(self.client.get(path,headers=self.h()).status_code,401)
        self.assertEqual(self.client.post("/api/v1/session/logout",headers={"Origin":"http://127.0.0.1:8766"}).status_code,200)
        self.assertEqual(self.client.get(path).status_code,401)
    def test_exact_retry_and_revoke(self):
        g,h=self.enroll()
        self.assertEqual(self.post(PREFIX,self.raw,h).status_code,201)
        self.assertEqual(self.post(PREFIX,self.raw,h).status_code,200)
        self.assertEqual(self.post(PREFIX+"/revoke",canonical({"credential_id":g["credential_id"],"portal_project_id":self.pid}),self.h()).status_code,200)
        self.assertEqual(self.post(PREFIX,self.raw,h).status_code,401)
        self.assertEqual(self.client.get(PREFIX+"/"+self.pid+"/"+self.run,headers=self.h()).status_code,200)
    def test_tampered_report_and_grant_pin(self):
        d=parse(self.raw);d["report_hex"]="7b7d";d["report_sha256"]=digest(b"{}")
        bad=canonical(d)
        _,h=self.enroll(self.request|{"packet_sha256":digest(bad)})
        self.assertEqual(self.post(PREFIX,bad,h).status_code,400)
        self.assertEqual(self.post(PREFIX,self.raw,h).status_code,401)
        self.assertEqual(self.client.get(PREFIX+"/"+self.pid+"/"+self.run,headers=self.h()).status_code,404)
    def test_owner_membership_and_expiry(self):
        _,h=self.enroll()
        self.now+=301
        self.assertEqual(self.post(PREFIX,self.raw,h).status_code,401)
        self.now-=301
        with self.fixture.db.connection() as c:
            c.execute("DELETE FROM project_member WHERE project_id=?",(self.pid,))
        self.assertEqual(self.post(PREFIX,self.raw,h).status_code,401)
        self.assertEqual(self.post(PREFIX+"/enroll",canonical(self.request),self.h()).status_code,404)
    def test_cross_project_and_unauthorized(self):
        self.assertEqual(self.post(PREFIX+"/enroll",canonical(self.request),self.h("foreign")).status_code,403)
        r=self.post(PREFIX+"/enroll",canonical(self.request|{"portal_project_id":self.fixture.foreign_pid}),self.h())
        self.assertEqual(r.status_code,404)
        self.assertEqual(self.post(PREFIX,self.raw,self.h()).status_code,401)
        self.assertEqual(self.post(PREFIX,self.raw,{}).status_code,401)
    def test_durable_tamper_and_conflict(self):
        _,h=self.enroll();self.assertEqual(self.post(PREFIX,self.raw,h).status_code,201)
        # Same server run but a different local-project association cannot overwrite.
        d=parse(self.raw);d["local_project_id"]=str(uuid4());raw=canonical(d)
        _,h2=self.enroll(self.request|{"local_project_id":d["local_project_id"],"packet_sha256":digest(raw)})
        self.assertEqual(self.post(PREFIX,raw,h2).status_code,409)
        with self.fixture.db.connection() as c:c.execute("UPDATE verified_fixture_packet SET raw=?",(b"{}",))
        self.assertEqual(self.client.get(PREFIX+"/"+self.pid+"/"+self.run,headers=self.h()).status_code,503)
    def test_bound_and_duplicate_auth(self):
        _,h=self.enroll()
        self.assertEqual(self.post(PREFIX,b"x"*(1024*1024+1),h).status_code,413)
        r=self.client.post(PREFIX,content=self.raw,headers=[("Authorization",h["Authorization"]),("Authorization",h["Authorization"]),("Content-Type","application/json")])
        self.assertEqual(r.status_code,401)
    def test_all_four_reports(self):
        for run in self.w.list_runs(self.local):
            raw=packet(self.w,self.local,run["run_id"],self.pid)
            d,b=verify_packet(raw)
            self.assertEqual(parse(b["report"])["fixture_verdict"],run["fixture_verdict"])
            _,h=self.enroll(self.request|{"run_id":run["run_id"],"packet_sha256":digest(raw)})
            self.assertEqual(self.post(PREFIX,raw,h).status_code,201)
            self.assertEqual(self.client.get(PREFIX+"/"+self.pid+"/"+run["run_id"],headers=self.h()).status_code,200)

if __name__=="__main__":unittest.main(verbosity=2)
