from contextlib import closing
from pathlib import Path
import os,sqlite3,tempfile,unittest
from uuid import uuid4
from supervoid_engine_local import Workspace
from supervoid_engine_local.demo import specimens
from supervoid_engine_local.store import hash_bytes
from supervoid_engine_runtime_offline import canonical,parse
from supervoid_engine_sync import Outbox,SimulatedReceiver
from supervoid_engine_sync.contracts import packet,validate_packet,receipt

class SyncTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases=list(specimens(Path(os.environ["ATLAS_LOCAL_EXAMPLES"])))
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.w=Workspace.create(self.root/"local")
        self.pid=self.w.register(self.cases[0][0])["project_id"]
        self.w.import_fixture(self.pid,**self.cases[0][1])
        self.rid=parse(self.cases[0][1]["report"])["run_id"]
        self.q=Outbox(self.root/"queue",create=True)
        self.r=SimulatedReceiver(self.root/"remote",create=True)
        self.g=self.r.provision(self.w,self.pid,valid_from=10,valid_until=20)
        self.raw=packet(self.w.export_envelope(self.pid,self.rid))
    def add(self):return self.q.enqueue(self.w,self.pid,self.rid)
    def sync(self,**kw):
        opts=dict(now=11,online=True);opts.update(kw)
        return self.q.sync_one(self.w,self.pid,self.rid,self.r,self.g,**opts)
    def status(self):return self.q.status(self.w,self.pid,self.rid)
    def count(self):
        with self.r.ledger.transaction() as c:return c.execute("SELECT count(*) FROM accepted").fetchone()[0]
    def mutate(self,ledger,sql,args=()):
        with closing(sqlite3.connect(ledger.db)) as c,c:c.execute(sql,args)
        with self.assertRaises(sqlite3.ProgrammingError):c.execute("SELECT 1")
    def test_exact_payload_and_local_report(self):
        before=self.w.report(self.pid,self.rid)
        self.add();end=self.sync()
        self.assertEqual(canonical(validate_packet(self.raw)["report"]),before)
        self.assertEqual(self.w.report(self.pid,self.rid),before)
        self.assertEqual(end["sync"],"simulated-acknowledged")
        self.assertIsNone(end["security_verdict"]);self.assertIsNone(end["report_url"])
        self.assertFalse(end["execution_authorized"]);self.assertEqual(end["publication"],"not-published")
    def test_offline_restart(self):
        self.add();self.assertEqual(self.sync(online=False)["sync"],"pending")
        self.assertEqual(self.count(),0)
        self.q=Outbox(self.root/"queue");self.r=SimulatedReceiver(self.root/"remote")
        self.assertEqual(self.sync()["sync"],"simulated-acknowledged")
    def test_ack_lost_restart(self):
        self.add();self.assertEqual(self.sync(lose_ack=True)["sync"],"pending")
        self.assertEqual(self.count(),1)
        self.q=Outbox(self.root/"queue");self.r=SimulatedReceiver(self.root/"remote")
        self.assertEqual(self.sync()["sync"],"simulated-acknowledged");self.assertEqual(self.count(),1)
    def test_idempotency(self):
        self.add();self.add();self.sync();self.sync();self.add()
        self.assertEqual(self.count(),1)
        with self.q.ledger.transaction() as c:self.assertEqual(c.execute("SELECT count(*) FROM queue").fetchone()[0],1)
    def test_expiration(self):
        self.add()
        for now in (9,20,21,True):
            with self.subTest(now=now),self.assertRaises(ValueError):self.sync(now=now)
        self.assertEqual(self.status()["sync"],"pending");self.assertEqual(self.count(),0)
    def test_revocation(self):
        self.add();self.r.revoke(self.pid)
        with self.assertRaises(ValueError):self.sync()
        self.assertEqual(self.count(),0)
    def test_rotation(self):
        self.add();old=self.g
        self.g=self.r.provision(self.w,self.pid,valid_from=10,valid_until=20)
        with self.assertRaises(ValueError):self.r.accept(self.raw,old,now=11,workspace=self.w)
        self.assertEqual(parse(self.g)["generation"],2);self.sync()
    def test_cross_project(self):
        p=self.w.register(self.cases[0][0])["project_id"]
        g=self.r.provision(self.w,p,valid_from=10,valid_until=20)
        with self.assertRaises(ValueError):self.r.accept(self.raw,g,now=11,workspace=self.w)
        self.add()
        with self.assertRaises(ValueError):self.q.status(self.w,p,self.rid)
    def test_wrong_grant_type_or_pin(self):
        self.add()
        for mutation in ({"credential_kind":"human-session"},{"credential_kind":"distribution"},{"sdk_sha256":"a"*64},
                         {"config_sha256":"a"*64},{"enrollment_id":str(uuid4())},{"generation":True}):
            with self.subTest(m=mutation),self.assertRaises(ValueError):
                self.r.accept(self.raw,canonical(parse(self.g)|mutation),now=11,workspace=self.w)
        self.assertEqual(self.count(),0)
    def test_sequence_and_partial(self):
        for mutation in ({"sequence":2},{"sequence":True},{"sequence":0},{"final":False},{"schema_version":2},
                         {"export":{}},{"mode":"actual"}):
            with self.subTest(m=mutation),self.assertRaises(ValueError):
                self.r.accept(canonical(parse(self.raw)|mutation),self.g,now=11,workspace=self.w)
        self.assertEqual(self.count(),0)
    def test_bad_payload(self):
        for raw in (self.raw+b" ",b'{"x":1,"x":2}',b"x"*262145):
            with self.assertRaises(ValueError):validate_packet(raw)
        p=parse(self.raw);p["export"]["report"]["fixture_verdict"]="PASS"
        with self.assertRaises(ValueError):validate_packet(canonical(p))
    def test_resealed_payload(self):
        p=parse(self.raw);e=p["export"];e["report"]["fixture_verdict"]="PASS"
        e["report_sha256"]=hash_bytes(canonical(e["report"]));p["export_sha256"]=hash_bytes(canonical(e))
        raw=canonical(p);validate_packet(raw)
        with self.assertRaises(ValueError):self.r.accept(raw,self.g,now=11,workspace=self.w)
    def test_queue_tamper(self):
        self.add();self.mutate(self.q.ledger,"UPDATE queue SET digest=?",("a"*64,))
        with self.assertRaises(ValueError):self.sync()
        self.assertEqual(self.count(),0)
    def test_receiver_conflict(self):
        self.add();self.sync(lose_ack=True)
        self.mutate(self.r.ledger,"UPDATE accepted SET digest=?",("a"*64,))
        with self.assertRaises(ValueError):self.sync()
        self.assertEqual(self.status()["sync"],"pending")
    def test_false_ack(self):
        with self.assertRaises(ValueError):self.r.confirm(self.raw,receipt(self.raw),self.g,now=11)
        self.add()
        with self.assertRaises(ValueError):self.r.confirm(self.raw,b"{}",self.g,now=11)
        self.assertEqual(self.status()["sync"],"pending")
    def test_revoked_after_lost_ack(self):
        self.add();self.sync(lose_ack=True);self.r.revoke(self.pid)
        with self.assertRaises(ValueError):self.sync()
        self.assertEqual(self.status()["sync"],"pending");self.assertEqual(self.count(),1)
    def test_schema_tamper(self):
        self.add();self.mutate(self.q.ledger,"CREATE TABLE foreign_table (x TEXT)")
        with self.assertRaises(ValueError):self.sync()
    def test_exclusive_and_no_missing(self):
        with self.assertRaises(FileExistsError):Outbox(self.root/"queue",create=True)
        with self.assertRaises(OSError):Outbox(self.root/"missing")
        with self.assertRaises(ValueError):self.sync()
    def test_ack_tamper(self):
        self.add();self.sync();self.mutate(self.q.ledger,"UPDATE queue SET ack=?",(b"{}",))
        with self.assertRaises(ValueError):self.status()
    def test_all_four_outcomes(self):
        from supervoid_engine_sync.demo import demo
        out=demo(self.root/"demo",Path(os.environ["ATLAS_LOCAL_EXAMPLES"]))
        self.assertEqual(len(out["runs"]),4)
        self.assertEqual(sorted(r["fixture_verdict"] for r in out["runs"]),["FAIL","FAIL","INCONCLUSIVE","PASS"])
        self.assertEqual(sum(r["recovery"]=="quarantined" for r in out["runs"]),1)
        self.assertTrue(all(r["sync"]=="simulated-acknowledged" and r["lost_ack"]=="pending" for r in out["runs"]))
        self.assertEqual(out["network_calls"],0)
