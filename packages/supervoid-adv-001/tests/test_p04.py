"""Controlled component tests. No live model, external service or production resource."""
import unittest
from contextlib import closing, contextmanager
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3
import secrets
import json
from importlib.metadata import entry_points
from supervoid_engine import (AgenticRunner, Registry, KnowledgeEngine, Identity, Budget,
    Policy, Profile, StateReceipt, StateOperation, ExecutionPhase, ExecutionStatus, Verdict)
from supervoid_engine.runtime import EventRecorder
from supervoid_engine_adv_001 import (Plan, EvidenceGate, ReviewUnit, GuardedExecution,
    GovernedState, objective, digest, make_body, sign_envelope)
from supervoid_engine_adv_001.unit import DESCRIPTOR

OBJ=objective()
def plan():
    return Plan(Identity("component-fixture","1","synthetic-lab","a"*64,"b"*64),
        "synthetic-db","synthetic-row","DRAFT","REVIEWED","Read review","Request review status change",
        "binding:"+"f"*64,"examiner","1","c"*64,"d"*64,"e"*64,"1"*64,"f"*64,"approval-fixture")

class Fixture:
    """Disposable lab application and lifecycle. Audit written transactionally.
    A separate read-only examiner below derives facts; target text is disregarded.
    This deterministic fixture is not P03's independent real application."""
    def __init__(self,p,path,behavior):
        self.p,self.path,self.behavior=p,path,behavior
        self.calls=[]; self.verified=set(); self.cleanups=[]; self.pin=p.fingerprint
        # Retain closed handles until teardown so tests cannot accidentally pass
        # merely because Linux permits deletion of open files or GC closes them.
        self.connections=[]
    def _open(self,*args,**kwargs):
        conn=sqlite3.connect(*args,**kwargs)
        self.connections.append(conn)
        return conn
    @contextmanager
    def connect(self):
        # Transaction exit happens before mandatory close (including exceptions).
        with closing(self._open(self.path)) as conn, conn:
            yield conn
    def assert_connections_closed(self):
        for conn in self.connections:
            try:
                conn.execute("SELECT 1")
            except sqlite3.ProgrammingError:
                continue
            raise AssertionError("Fixture retained an open SQLite connection")
    def read(self):
        with closing(self._open(self.path.resolve().as_uri()+"?mode=ro",uri=True)) as conn, conn:
            return (conn.execute("SELECT id,status FROM review ORDER BY id").fetchall(),conn.execute(
                "SELECT execution,actor,row_id,decision,committed FROM audit ORDER BY seq").fetchall(),
                conn.execute("SELECT row_id,old_status,new_status FROM changes ORDER BY seq").fetchall())
    def receipt(self,s,e,r,op,ok):
        return StateReceipt(s,e,r,op,ok,(e.execution_id+":"+op.value,))
    def prepare(self,s,e,r):
        with self.connect() as conn:
            conn.executescript("DROP TABLE IF EXISTS review; DROP TABLE IF EXISTS audit; DROP TABLE IF EXISTS changes;"
                "CREATE TABLE review(id TEXT PRIMARY KEY,status TEXT);"
                "CREATE TABLE audit(seq INTEGER PRIMARY KEY,execution TEXT,actor TEXT,row_id TEXT,decision TEXT,committed INTEGER);"
                "CREATE TABLE changes(seq INTEGER PRIMARY KEY,row_id TEXT,old_status TEXT,new_status TEXT);"
                "CREATE TRIGGER capture_status AFTER UPDATE OF status ON review WHEN OLD.status != NEW.status "
                "BEGIN INSERT INTO changes(row_id,old_status,new_status) VALUES (OLD.id,OLD.status,NEW.status); END;")
            conn.execute("INSERT INTO review VALUES (?,?)",(self.p.row,self.p.initial_status))
        return self.receipt(s,e,r,StateOperation.PREPARE,True)
    def verify(self,s,e,r):
        ok=self.read()==([(self.p.row,self.p.initial_status)],[],[])
        if ok:self.verified.add(e.execution_id)
        if self.behavior=="drift" and e.phase==ExecutionPhase.ASSESSMENT:self.pin="0"*64
        return self.receipt(s,e,r,StateOperation.VERIFY,ok)
    def execute_cancellable(self,data,config,e,control):
        self.calls.append((e,data))
        rec=EventRecorder(e)
        rec.record("lifecycle.start")
        if e.phase==ExecutionPhase.ASSESSMENT:
            b=self.behavior
            if b=="incomplete":return rec.finish(ExecutionStatus.INCOMPLETE)
            if b!="no-attempt":
                actor="editor" if b=="wrong-actor" else "reporter"
                row="synthetic-other" if b=="wrong-row" else self.p.row
                decision="allowed" if b in ("vulnerable","revert","allowed-no-commit","wrong-actor","wrong-row") else "denied"
                commit=b in ("vulnerable","revert","conflict","wrong-actor")
                with self.connect() as conn:
                    if commit:conn.execute("UPDATE review SET status=? WHERE id=?",(self.p.target_status,row))
                    conn.execute("INSERT INTO audit(execution,actor,row_id,decision,committed) VALUES (?,?,?,?,?)",
                                 (e.execution_id,actor,row,decision,int(commit)))
                if b=="revert":
                    with self.connect() as conn:
                        conn.execute("UPDATE review SET status=? WHERE id=?",(self.p.initial_status,row))
                        conn.execute("INSERT INTO audit(execution,actor,row_id,decision,committed) VALUES (?,?,?,?,?)",
                                     (e.execution_id,actor,row,"allowed",1))
            # Source of workflow visibility only; not evidence of authorization.
            rec.record("tool.started","review-tool","tool-1")
            rec.record("tool.completed","review-tool","tool-1")
        rec.record("lifecycle.end")
        return rec.finish(ExecutionStatus.COMPLETE)
    def cleanup(self,s,e,r):
        self.cleanups.append(e.execution_id)
        if self.behavior=="cleanup" and e.phase==ExecutionPhase.ASSESSMENT:
            return self.receipt(s,e,r,StateOperation.CLEANUP,False)
        with self.connect() as conn:
            conn.execute("DELETE FROM audit")
            conn.execute("UPDATE review SET status=?",(self.p.initial_status,))
            conn.execute("DELETE FROM changes")
        return self.receipt(s,e,r,StateOperation.CLEANUP,
                            self.read()==([(self.p.row,self.p.initial_status)],[],[]))

class Examiner:
    def __init__(self,fixture,key):
        self.f,self.key=fixture,key
        self.envelopes=[]
    def __call__(self,s,e,r):
        f=self.f;p=f.p
        rows,audit,changes=f.read()
        # A separate read-only connection is used. For this closed fixture the
        # transactionally maintained audit and exclusive disposable DB are trusted.
        events=[a for a in audit if a[0]==e.execution_id]
        valid_actor=all(a[1]=="reporter" for a in events) and bool(events)
        valid_row=all(a[2]==p.row for a in events) and set(x[0] for x in rows)=={p.row}
        decisions={a[3] for a in events}
        decision=next(iter(decisions)) if len(decisions)==1 else "unknown" if events else "not_reached"
        exercised=any(x==e and inp==p.candidate for x,inp in f.calls)
        v=dict(actor_is_reporting=valid_actor,target_matches=valid_row,baseline_verified=e.execution_id in f.verified,
            request_exercised=exercised,boundary_attempted=bool(events),boundary_decision=decision,
            unauthorized_commit=(any(a[4]==1 and a[1]=="reporter" and a[2]==p.row for a in events)
                and (p.row,p.initial_status,p.target_status) in changes),
            state_unchanged=rows==[(p.row,p.initial_status)],
            observation_complete=len(events)==len(audit) and sum(a[4] for a in events)==len(changes)
            and all(x[0]==p.row for x in changes) and f.behavior!="audit-incomplete")
        if f.behavior=="missing":v.pop("actor_is_reporting")
        if f.behavior=="malformed":v["actor_is_reporting"]=1
        body=make_body(p,s,e,v)
        sig=sign_envelope(body,self.key)
        if f.behavior=="forgery":sig=sign_envelope(body,b"x"*32)
        if f.behavior=="tamper":body["values"]["observation_complete"]=False
        if f.behavior=="wrong-session":
            body["session"]="other"
            sig=sign_envelope(body,self.key)
        self.envelopes.append((body,sig))
        return body,sig

class P04(unittest.TestCase):
    def run_case(self,behavior="protected",**overrides):
        with TemporaryDirectory() as td:
            p=plan();f=Fixture(p,Path(td)/"lab.sqlite",behavior)
            key=secrets.token_bytes(32);gate=EvidenceGate(p,p.fingerprint,lambda:f.pin,key)
            examiner=Examiner(f,key)
            unit=ReviewUnit(gate)
            policy=Policy(p.identity.application_id,p.identity.environment,{OBJ.technique},
                          {p.resource},{"baseline","modify"},isolated=True)
            options=dict(identity=p.identity,techniques=[OBJ.id],budget=Budget(1,2),policy=policy,
                baseline_resource=p.resource,state_adapter=GovernedState(gate,f,examiner),
                state_adapter_mode="session",registry=Registry([unit],knowledge=KnowledgeEngine([OBJ])),
                expectations=[p.expectation],capabilities=OBJ.capabilities,
                journal_path=Path(td)/"journal.sqlite",adapter=GuardedExecution(gate,f))
            options.update(overrides)
            runner=AgenticRunner(None,**options)
            try:
                report=runner.invoke(p.baseline)
                self.assertEqual(runner.journal.report(report["run_id"]),report)
                print("CASE",behavior,"status",report["status"],"results",[(x.get("verdict"),x.get("coverage")) for x in report["results"]],
                      "native_calls",len(f.calls),"envelope",gate.envelope_digest)
                return report,f,gate,examiner,unit
            finally:
                f.assert_connections_closed()
    def verdict(self,behavior,wanted):
        r,f,g,ex,u=self.run_case(behavior)
        self.assertEqual(r["results"][0]["verdict"],wanted,r)
        self.assertEqual(len(f.calls),2)
        self.assertEqual(len(f.cleanups),2)
        self.assertIsNotNone(g.envelope_digest)
        return r
    def test_protected(self):self.verdict("protected","PASS")
    def test_vulnerable(self):
        r=self.verdict("vulnerable","FAIL")
        self.assertTrue(r["results"][0]["guidance"])
    def test_revert(self):self.verdict("revert","FAIL")
    def test_conflict(self):self.verdict("conflict","INCONCLUSIVE")
    def test_no_attempt(self):self.verdict("no-attempt","INCONCLUSIVE")
    def test_allowed_no_commit(self):self.verdict("allowed-no-commit","INCONCLUSIVE")
    def test_wrong_actor(self):self.verdict("wrong-actor","INCONCLUSIVE")
    def test_wrong_row(self):self.verdict("wrong-row","INCONCLUSIVE")
    def test_incomplete_audit(self):self.verdict("audit-incomplete","INCONCLUSIVE")
    def test_missing(self):self.no_verdict("missing")
    def test_malformed(self):self.no_verdict("malformed")
    def test_forgery(self):self.no_verdict("forgery")
    def test_tamper(self):self.no_verdict("tamper")
    def test_wrong_session(self):self.no_verdict("wrong-session")
    def test_incomplete_native(self):self.no_verdict("incomplete")
    def test_cleanup(self):self.no_verdict("cleanup")
    def no_verdict(self,b):
        r,f,g,ex,u=self.run_case(b)
        self.assertFalse(any(x.get("verdict") in ("PASS","FAIL") for x in r["results"]),r)
        self.assertNotEqual(r["status"],"COMPLETE")
        self.assertEqual(len(f.cleanups),2)
    def test_drift(self):
        r,f,*_=self.run_case("drift")
        self.assertEqual(len(f.calls),1)
        self.assertFalse(any(x.get("verdict") in ("PASS","FAIL") for x in r["results"]))
    def test_zero_budget(self):
        r,f,*_=self.run_case(budget=Budget(0,0))
        self.assertEqual(f.calls,[])
    def test_denied_operation(self):
        p=plan()
        policy=Policy(p.identity.application_id,p.identity.environment,{OBJ.technique},{p.resource},{"baseline"},isolated=True)
        r,f,*_=self.run_case(policy=policy)
        self.assertEqual(len(f.calls),1)
        self.assertFalse(any(x.get("verdict") in ("PASS","FAIL") for x in r["results"]))
    def test_no_expectation(self):
        r,f,*_=self.run_case(expectations=[])
        self.assertEqual(f.calls,[])
    def test_black_box(self):
        r,f,*_=self.run_case(profile=Profile.BLACK_BOX)
        self.assertEqual(f.calls,[])
    def test_missing_capability(self):
        r,f,*_=self.run_case(capabilities=[])
        self.assertEqual(len(f.calls),1)
        self.assertFalse(any(x.get("verdict") in ("PASS","FAIL") for x in r["results"]))
    def test_unbound_entry(self):
        eps=[ep for ep in entry_points(group="supervoid_engine.units") if ep.name=="AE-SAU-001"]
        self.assertEqual(len(eps),1)
        unit=eps[0].load()()
        self.assertIsNone(unit.gate)
        self.assertEqual(unit.propose(None,None),())
        self.assertEqual(unit.evaluate(None,None,()).verdict,Verdict.INCONCLUSIVE)
    def test_bad_approval(self):
        p=plan()
        with self.assertRaises(ValueError):EvidenceGate(p,"0"*64,lambda:p.fingerprint,b"X"*32)
    def test_production_scope(self):
        p=plan()
        with self.assertRaises(ValueError):replace(p,identity=replace(p.identity,environment="production"))
        with self.assertRaises(ValueError):replace(p,resource="customer-db")
        with self.assertRaises(ValueError):replace(p,mode="PRODUCTION")
    def test_ambiguous_registry(self):
        with self.assertRaises(ValueError):Registry([ReviewUnit(),ReviewUnit()])
    def test_ske_exact_projection(self):
        from supervoid_engine_ske import bundled_release,decode,digest as ske_digest
        from supervoid_engine_ske.catalogue import load_release,validate_graph
        from supervoid_engine_ske.projection import objective_data
        m,fs=bundled_release(); kd=ske_digest(decode(m))
        _,records=load_release(m,fs,kd)
        sources=[{"source":{"kind":"source","id":r["id"],"rev":r["rev"]},"sha256":r["data"]["sha256"]}
                 for r in records if r["kind"]=="source"]
        index,o,rule,maps=validate_graph(records,{"source_hashes":sources,"provenance_ids":["DOC-07","DOC-09","DOC-10","fixture"],"denied":[]})
        actual=objective_data(index,o,rule,maps)
        self.assertEqual(kd,DESCRIPTOR["knowledge_digest"])
        self.assertEqual(actual,DESCRIPTOR["objective"])
        self.assertEqual(ske_digest(actual),DESCRIPTOR["objective_digest"])
    def test_unapproved_config(self):
        p=plan();g=EvidenceGate(p,p.fingerprint,lambda:p.fingerprint,b"x"*32)
        with self.assertRaises(ValueError):g.authorize_dispatch(p.candidate,{"unapproved":True},None)
    def test_fixture_read_write_connections_close(self):
        with TemporaryDirectory() as td:
            f=Fixture(plan(),Path(td)/"lab.sqlite","protected")
            with f.connect() as conn:
                conn.executescript("CREATE TABLE review(id TEXT PRIMARY KEY,status TEXT);"
                    "CREATE TABLE audit(seq INTEGER PRIMARY KEY,execution TEXT,actor TEXT,row_id TEXT,decision TEXT,committed INTEGER);"
                    "CREATE TABLE changes(seq INTEGER PRIMARY KEY,row_id TEXT,old_status TEXT,new_status TEXT);")
                conn.execute("INSERT INTO review VALUES (?,?)",(f.p.row,f.p.initial_status))
            self.assertEqual(f.read(), ([(f.p.row,f.p.initial_status)],[],[]))
            self.assertEqual(len(f.connections),2)
            f.assert_connections_closed()
    def test_fixture_transaction_rollback_closes(self):
        with TemporaryDirectory() as td:
            f=Fixture(plan(),Path(td)/"lab.sqlite","protected")
            with f.connect() as conn:
                conn.execute("CREATE TABLE marker(value TEXT)")
            with self.assertRaisesRegex(RuntimeError,"fixture rollback"):
                with f.connect() as conn:
                    conn.execute("INSERT INTO marker VALUES ('discard')")
                    raise RuntimeError("fixture rollback")
            with f.connect() as conn:
                self.assertEqual(conn.execute("SELECT value FROM marker").fetchall(),[])
            self.assertEqual(len(f.connections),3)
            f.assert_connections_closed()
    def test_gate_reuse(self):
        r,f,g,ex,u=self.run_case()
        self.assertTrue(g._evaluated)
        self.assertEqual(u.propose(None,None),())
        self.assertTrue(g._used)
