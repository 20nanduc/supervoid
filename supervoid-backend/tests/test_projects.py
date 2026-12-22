from pathlib import Path
from uuid import uuid4
import sqlite3
import tempfile
import unittest
from supervoid_engine_backend.projects import *
from fixture_repository import FixtureProjects

def uid(): return str(uuid4())

class ProjectTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"fixture.sqlite"
        self.repo=FixtureProjects(self.path,create=True); self.s=Projects(self.repo)
        self.p=HumanPrincipal(uid(),uid())
        self.peer=HumanPrincipal(self.p.organization_id,uid())
        self.other=HumanPrincipal(uid(),self.p.user_id)
        self.command=NewProject(uid(),"Review agent","Synthetic reference")
    def create(self): return self.s.create(self.p,self.command)[0]
    def counts(self):
        with self.repo.connection() as c:
            return tuple(c.execute("SELECT count(*) FROM "+t).fetchone()[0]
                for t in ("project","project_member","project_creation_audit"))
    def test_create_server_issued_identity(self):
        p=self.create(); uuid4_text(p.project_id)
        self.assertNotEqual(p.project_id,self.command.request_id)
        self.assertEqual(p.role,"owner"); self.assertEqual(self.counts(),(1,1,1))
        self.assertEqual(p.public()["setup_state"],"not-enrolled")
    def test_read_restart(self):
        p=self.create()
        self.assertEqual(Projects(FixtureProjects(self.path)).get(self.p,p.project_id),p)
    def test_list_empty(self):
        self.assertEqual(self.s.list(self.p),{"items":[],"next_after":None})
    def test_same_org_other_user_denied(self):
        p=self.create()
        with self.assertRaises(Missing):self.s.get(self.peer,p.project_id)
        self.assertEqual(self.s.list(self.peer)["items"],[])
    def test_cross_org_same_user_denied(self):
        p=self.create()
        with self.assertRaises(Missing):self.s.get(self.other,p.project_id)
        self.assertEqual(self.s.list(self.other)["items"],[])
    def test_explicit_member_visibility(self):
        p=self.create()
        with self.repo.connection() as c:
            c.execute("INSERT INTO project_member VALUES (?,?,?,?)",
                      (self.p.organization_id,p.project_id,self.peer.user_id,"viewer"))
        self.assertEqual(self.s.get(self.peer,p.project_id).role,"viewer")
        self.assertEqual(len(self.s.list(self.peer)["items"]),1)
    def test_cross_org_member_fk(self):
        p=self.create()
        with self.assertRaises(sqlite3.IntegrityError),self.repo.connection() as c:
            c.execute("INSERT INTO project_member VALUES (?,?,?,?)",
                      (self.other.organization_id,p.project_id,self.peer.user_id,"viewer"))
    def test_same_request_idempotent(self):
        a,created=self.s.create(self.p,self.command);b,repeated=self.s.create(self.p,self.command)
        self.assertEqual(a,b);self.assertTrue(created);self.assertFalse(repeated);self.assertEqual(self.counts(),(1,1,1))
    def test_changed_request_conflict(self):
        self.create()
        with self.assertRaises(Conflict):self.s.create(self.p,NewProject(self.command.request_id,"Other"))
        self.assertEqual(self.counts(),(1,1,1))
    def test_request_is_scoped(self):
        a=self.create()
        b,_=self.s.create(self.peer,self.command);c,_=self.s.create(self.other,self.command)
        self.assertEqual(len({a.project_id,b.project_id,c.project_id}),3)
        self.assertEqual(self.counts(),(3,3,3))
    def test_atomic_rollback(self):
        with self.repo.connection() as c:
            c.execute("CREATE TRIGGER reject_audit BEFORE INSERT ON project_creation_audit BEGIN SELECT RAISE(ABORT,'fixture'); END")
        with self.assertRaises(sqlite3.IntegrityError):self.create()
        self.assertEqual(self.counts(),(0,0,0))
    def test_revoked_membership_no_retry_disclosure(self):
        p=self.create()
        with self.repo.connection() as c:c.execute("DELETE FROM project_member WHERE project_id=?",(p.project_id,))
        with self.assertRaises(Missing):self.create()
        with self.assertRaises(Missing):self.s.get(self.p,p.project_id)
        self.assertEqual(self.counts(),(1,0,1))
    def test_pagination(self):
        ids=sorted(self.s.create(self.p,NewProject(uid(),f"Project {i}"))[0].project_id for i in range(5))
        collected=[];after=None
        for _ in range(3):
            page=self.s.list(self.p,after,2);collected.extend(p["project_id"] for p in page["items"])
            after=page["next_after"]
        self.assertEqual(collected,ids);self.assertIsNone(after)
    def test_invalid_inputs(self):
        for v in ("", "  ", "a"*121, None, True,"hello\nworld","x\u202Ey","x\x00"):
            with self.subTest(value=v),self.assertRaises(Invalid):NewProject(uid(),v)
        for v in ("a"*2001, True,"\x00","\u200b"):
            with self.assertRaises(Invalid):NewProject(uid(),"valid",v)
        for v in ("not-a-uuid",str(uuid4()).upper(),True):
            with self.assertRaises(Invalid):NewProject(v,"valid")
    def test_normalization(self):
        p,_=self.s.create(self.p,NewProject(uid(),"  Cafe\u0301  "," description\nline "))
        self.assertEqual(p.name,"Café");self.assertEqual(p.description,"description\nline")
    def test_invalid_principal_cursor_limit(self):
        for bad in (None,{},self.p.user_id):
            with self.assertRaises(Invalid):self.s.list(bad)
        for bad in (0,101,True,"2"):
            with self.assertRaises(Invalid):self.s.list(self.p,limit=bad)
        with self.assertRaises(Invalid):self.s.list(self.p,after="invalid")
        with self.assertRaises(Missing):self.s.get(self.p,uid())
    def test_literal_untrusted_text(self):
        text_value="x'); DROP TABLE project; -- <script>"
        p,_=self.s.create(self.p,NewProject(uid(),text_value))
        self.assertEqual(self.s.get(self.p,p.project_id).name,text_value)
        self.assertEqual(self.counts(),(1,1,1))
