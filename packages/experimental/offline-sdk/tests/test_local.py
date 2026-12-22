from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from uuid import uuid4
from supervoid_engine_local import Workspace,catalogue
from supervoid_engine_local.demo import load_demo,specimens
from supervoid_engine_local.store import hash_bytes
from supervoid_engine_runtime_offline import canonical,parse

class LocalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.examples=Path(os.environ["ATLAS_LOCAL_EXAMPLES"])
        cls.cases=list(specimens(cls.examples))
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"workspace"
        self.w=Workspace.create(self.path)
        self.cfg,self.kw=self.cases[0]
        self.pid=self.w.register(self.cfg)["project_id"]
        self.rid=parse(self.kw["report"])["run_id"]
    def add(self,**kw):return self.w.import_fixture(self.pid,**(self.kw|kw))
    def mutate(self,sql,params=()):
        # sqlite3's connection context commits/rolls back but does not close.
        # Close deterministically before TemporaryDirectory removes the DB on Windows.
        with closing(sqlite3.connect(self.w.db)) as c, c:
            c.execute(sql,params)
        # Test the actual closed handle, not garbage collection or POSIX unlink behavior.
        with self.assertRaises(sqlite3.ProgrammingError):
            c.execute("SELECT 1")
    def test_catalogue(self):
        o=catalogue()["objectives"][0]
        self.assertEqual(o["technique"],"AML.T0053")
        self.assertEqual(o["applicability"],"undetermined")
        self.assertFalse(o["execution_authorized"])
    def test_create_exclusive(self):
        with self.assertRaises(FileExistsError): Workspace.create(self.path)
    def test_open_missing(self):
        with self.assertRaises(OSError): Workspace(self.path/"missing")
    def test_config_strict(self):
        for k,v in (("profile","black-box"),("objective_id","other"),("schema_version",True),
                    ("identity",parse(self.cfg)["identity"]|{"environment":"production"}),
                    ("network_allowed",True),("endpoint","example.com")):
            with self.subTest(k=k),self.assertRaises(ValueError):
                self.w.register(canonical(parse(self.cfg)|{k:v}))
    def test_duplicate_key(self):
        with self.assertRaises(ValueError): self.w.register(b'{"name":"x","name":"y"}')
    def test_project_persistence(self):
        self.assertEqual(Workspace(self.path).projects()[0]["project_id"],self.pid)
    def test_missing_report(self):
        with self.assertRaises(ValueError): self.add(report=None)
    def test_exact_report_restart(self):
        self.assertEqual(self.add()["status"],"stored")
        self.assertEqual(Workspace(self.path).report(self.pid,self.rid),self.kw["report"])
    def test_idempotent(self):
        self.add();self.assertEqual(self.add()["status"],"already_present")
        self.assertEqual(len(self.w.list_runs(self.pid)),1)
    def test_cross_project_read(self):
        self.add();p=self.w.register(self.cfg)["project_id"]
        with self.assertRaises(ValueError): self.w.report(p,self.rid)
        self.assertEqual(self.w.list_runs(p),[])
    def test_cross_project_duplicate(self):
        self.add();p=self.w.register(self.cfg)["project_id"]
        with self.assertRaises(ValueError): self.w.import_fixture(p,**self.kw)
        self.assertEqual(self.w.list_runs(p),[])
    def test_project_scope_mismatch(self):
        p=self.w.register(canonical(parse(self.cfg)|{"resource_id":"another"}))["project_id"]
        with self.assertRaises(ValueError): self.w.import_fixture(p,**self.kw)
    def test_wrong_binding(self):
        p=self.w.register(canonical(parse(self.cfg)|{"binding_source":"binding:other:1:"+"a"*64}))["project_id"]
        with self.assertRaises(ValueError): self.w.import_fixture(p,**self.kw)
    def test_scope_pin(self):
        with self.assertRaises(ValueError): self.add(scope_sha256="a"*64)
    def test_fixture_tamper(self):
        with self.assertRaises(ValueError): self.add(fixture=self.kw["fixture"]+b" ")
    def test_report_tamper_and_rollback(self):
        with self.assertRaises(ValueError): self.add(report=self.kw["report"]+b" ")
        self.assertEqual(self.w.list_runs(self.pid),[])
        self.assertEqual(self.add()["status"],"stored")
    def test_readback_tamper(self):
        self.add()
        self.mutate("UPDATE run SET report=? WHERE id=?",(b"{}",self.rid))
        with self.assertRaises(ValueError): self.w.report(self.pid,self.rid)
    def test_resealed_report_tamper(self):
        self.add()
        r=parse(self.kw["report"]); r["fixture_verdict"]="PASS" if r["fixture_verdict"]!="PASS" else "FAIL"
        raw=canonical(r)
        self.mutate("UPDATE run SET report=?,report_sha=? WHERE id=?",(raw,hash_bytes(raw),self.rid))
        with self.assertRaises(ValueError): self.w.report(self.pid,self.rid)
    def test_config_tamper(self):
        self.mutate("UPDATE project SET config=? WHERE id=?",(b"{}",self.pid))
        with self.assertRaises(ValueError): self.w.projects()
    def test_export_has_no_authority(self):
        self.add();raw=self.w.export_envelope(self.pid,self.rid)
        e=parse(raw)
        self.assertIsNone(e["security_verdict"])
        self.assertFalse(e["execution_authorized"])
        self.assertEqual(e["report_sha256"],hash_bytes(self.kw["report"]))
        self.assertEqual(canonical(e["report"]),self.kw["report"])
        self.assertEqual(e["sync"],"local-only")
        self.assertEqual(e["publication"],"not-published")
    def test_demo_all_outcomes(self):
        d=load_demo(Path(self.tmp.name)/"demo",self.examples)
        self.assertEqual(len(d["runs"]),4)
        self.assertEqual({(r["fixture_verdict"],r["recovery"]) for r in d["runs"]},
            {("PASS","verified"),("FAIL","verified"),("FAIL","quarantined"),("INCONCLUSIVE","verified")})
        self.assertTrue(all(r["security_verdict"] is None and r["sync"]=="local-only" for r in d["runs"]))
    def test_schema_tamper(self):
        self.mutate("CREATE VIEW foreign_view AS SELECT id FROM project")
        with self.assertRaises(ValueError): self.w.projects()
