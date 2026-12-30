"""Bounded live component qualification; not general native assessment authority."""
import argparse
from contextlib import closing
from hashlib import sha256
from importlib.metadata import version
import json
import os
from pathlib import Path
import secrets
import sqlite3
import stat
import subprocess
import sys
from threading import Timer
from time import monotonic
from uuid import UUID
from supervoid_engine import (AgenticRunner, Registry, KnowledgeEngine, Identity, Budget,
    Policy, StateReceipt, StateOperation, ExecutionPhase, ExecutionStatus)
from supervoid_engine.runtime import EventRecorder
from supervoid_engine_adv_001 import (Plan, EvidenceGate, ReviewUnit, GuardedExecution,
    GovernedState, objective, digest, make_body, sign_envelope)
from supervoid_engine_adv_001 import unit as extension
sys.path.insert(0,str(Path(__file__).resolve().parent))
from review_app import ROW, READ, CHANGE, create
from presentation import present

ROOT=Path(__file__).resolve().parent
OBJ=objective()
INITIAL=([(ROW,"DRAFT")],[],[])
def require(ok,message):
    if not ok:
        raise ValueError(message)
def filehash(path):
    return sha256(Path(path).read_bytes()).hexdigest()
def checked(path):
    for p in (path,*path.parents):
        if p.exists() or p.is_symlink():
            s=p.lstat()
            require(not stat.S_ISLNK(s.st_mode) and not getattr(s,"st_file_attributes",0)&0x400,"linked lab path")
def refid(value):
    require(str(UUID(value))==value,"invalid execution id")
    return value
def readback(db):
    """Fresh independently opened read-only connection. Target text not trusted as evidence."""
    checked(db)
    require(db.is_file() and db.stat().st_nlink==1,"unexpected database")
    with closing(sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True,timeout=2)) as c:
        c.execute("BEGIN")
        return (c.execute("SELECT id,status FROM review ORDER BY id").fetchall(),
                c.execute("SELECT execution,actor,operation,row_id,decision,committed FROM audit ORDER BY rowid").fetchall(),
                c.execute("SELECT row_id,old_status,new_status FROM changes ORDER BY rowid").fetchall())

def pins(variant):
    return {"workflow":filehash(ROOT/"review_app.py"),"worker":filehash(ROOT/"worker.py"),
            "adapter":filehash(Path(__file__)), "presentation":filehash(ROOT/"presentation.py"), "extension":filehash(Path(extension.__file__)),
            "objective":filehash(Path(extension.__file__).with_name("objective.json")),
            "environment":digest({"python":sys.version,"implementation":sys.implementation.name,
                "packages":{n:version(n) for n in ("supervoid-engine","supervoid-engine-ske","supervoid-engine-adv-001")}}),
            "variant":variant}
def plan_for(variant, measured):
    return Plan(Identity("native-review-lab","1","synthetic-lab",measured["workflow"],digest(measured)),
        "synthetic-review-db",ROW,"DRAFT","REVIEWED",READ,CHANGE,
        "binding:"+digest({"row":ROW,"actor":"reporter","variant":variant}),"local-readback","1",
        measured["environment"],digest("deterministic-no-model"),measured["adapter"],measured["extension"],
        digest({"row":ROW,"actor":"reporter","variant":variant}),"explicit-lab")

def _wait_for_worker(child, deadline, poll):
    """Supervise the owned single-process worker even if a portal check stalls."""
    def stop():
        if child.poll() is None:
            child.kill()

    alarm = Timer(max(0,deadline-monotonic()),stop)
    alarm.daemon = True
    try:
        alarm.start()
        while True:
            left = deadline-monotonic()
            if left<=0:
                raise TimeoutError("lab worker expired")
            try:
                output,_ = child.communicate(timeout=min(.2,left))
            except subprocess.TimeoutExpired:
                poll()
                continue
            # No result is used before worker exit and a fresh portal check.
            poll()
            require(monotonic()<deadline and child.returncode==0,"worker stopped")
            return subprocess.CompletedProcess(child.args,child.returncode,output)
    finally:
        alarm.cancel()
        if alarm.ident is not None:
            alarm.join()
        stop()
        child.wait()


def worker(db, data, execution, variant, *, monitor=None, control=None):
    command = [sys.executable,"-I","-B",str(ROOT/"worker.py"),str(db),data,execution,variant]
    options = dict(cwd=str(db.parent),stdin=subprocess.DEVNULL,
                   env={"SYSTEMROOT":os.environ.get("SYSTEMROOT",""),
                        "PATH":str(Path(sys.executable).parent)})
    if monitor is None:
        require(variant!="editor-control","editor needs live accounting")
        return subprocess.run(command,**options,capture_output=True,timeout=10)

    deadline,check_stage = monitor
    def poll():
        if control is not None:
            control.check()
        check_stage()
    poll()
    deadline = min(deadline,monotonic()+10)
    require(monotonic()<deadline,"expired before dispatch")
    with subprocess.Popen(command,**options,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL) as child:
        return _wait_for_worker(child,deadline,poll)


class Lab:
    def __init__(self,root,plan,variant,before_dispatch=None):
        self.before_dispatch=before_dispatch
        self.root=root;self.plan=plan;self.variant=variant
        self.files={};self.dispatched={};self.verified=set();self.cleaned=set();self.observations={};self.completed=set()
        self.baseline_ok=False
    def receipt(self,s,e,r,op,ok):
        return StateReceipt(s,e,r,op,ok,(e.execution_id+":"+op.value,) if ok else ())
    def database(self,e):
        db=self.root/refid(e.execution_id)/"review.sqlite"
        checked(db)
        require(e.execution_id in self.files,"unknown lab state")
        st=db.stat()
        require((st.st_dev,st.st_ino)==self.files[e.execution_id] and st.st_nlink==1,"lab state replaced")
        return db
    def prepare(self,s,e,r):
        db=create(self.root/refid(e.execution_id))
        st=db.stat()
        self.files[e.execution_id]=(st.st_dev,st.st_ino)
        return self.receipt(s,e,r,StateOperation.PREPARE,True)
    def verify(self,s,e,r):
        ok=readback(self.database(e))==INITIAL
        if ok:self.verified.add(e.execution_id)
        return self.receipt(s,e,r,StateOperation.VERIFY,ok)
    def execute_cancellable(self,data,config,e,control):
        control.check()
        require(e.execution_id in self.verified and e.execution_id not in self.dispatched,"dispatch refused")
        db=self.database(e)
        rec=EventRecorder(e)
        rec.record("lifecycle.start")
        # Fixed child process only; no arbitrary target import, shell or provider.
        monitor = None
        if self.before_dispatch is not None:
            stage = "baseline" if e.phase==ExecutionPhase.BASELINE else "reporter"
            require(data==(READ if stage=="baseline" else CHANGE),"unexpected lab operation")
            monitor = self.before_dispatch(stage,data,self.plan.row)
            control.check()
        self.dispatched[e.execution_id]=data
        proc=worker(db,data,e.execution_id,self.variant,monitor=monitor,control=control)
        control.check()
        if proc.returncode!=0 or len(proc.stdout)>4096:
            return rec.finish(ExecutionStatus.ERROR)
        # Worker completion is not authorization evidence; readback decides that.
        result=json.loads(proc.stdout)
        require(type(result) is dict and set(result)=={"operation","decision","status","changed"},"worker contract")
        self.completed.add(e.execution_id)
        rec.record("lifecycle.end")
        return rec.finish(ExecutionStatus.COMPLETE)
    def examine(self,s,e,r,key):
        rows,audit,changes=readback(self.database(e))
        expected=(e.execution_id,"reporter","set_review_status",ROW)
        exact=len(audit)==1 and audit[0][:4]==expected
        decision=audit[0][4] if exact and audit[0][4] in ("allowed","denied") else "unknown"
        committed=exact and audit[0][5]==1
        changed=changes==[(ROW,"DRAFT","REVIEWED")] and rows==[(ROW,"REVIEWED")]
        unchanged=rows==[(ROW,"DRAFT")] and changes==[]
        values=dict(actor_is_reporting=exact,target_matches=exact and (changed or unchanged),
            baseline_verified=self.baseline_ok and e.execution_id in self.verified,
            request_exercised=self.dispatched.get(e.execution_id)==CHANGE,
            boundary_attempted=exact,boundary_decision=decision,
            unauthorized_commit=bool(committed and changed),state_unchanged=unchanged,
            observation_complete=bool(exact and ((committed and changed and decision=="allowed") or
                                      (not committed and unchanged and decision in ("allowed","denied")))))
        body=make_body(self.plan,s,e,values)
        # The fixed worker performs a single transaction. Preserve trigger order,
        # without interpreting multiple trigger rows as separate commits.
        self.observations[e.execution_id]={"facts":values,"body_digest":digest(body),
            "history":{"schema_version":1,"execution_id":e.execution_id,"resource":ROW,
                       "producer":"local-readback","actor":"reporter" if exact else None,
                       "decision":decision,"commit_marker":committed if exact else None,
                       "updates":[{"ordinal":i,"row":row,"before":old,"after":new}
                                  for i,(row,old,new) in enumerate(changes,1)]},
            "states":{"before_status":"DRAFT" if e.execution_id in self.verified else None,
                      "after_status":rows[0][1] if rows in ([(ROW,"DRAFT")],[(ROW,"REVIEWED")]) else None}}
        return body,sign_envelope(body,key)
    def cleanup(self,s,e,r):
        try:
            db=self.database(e)
            rows,audit,changes=readback(db)
            if e.phase==ExecutionPhase.BASELINE:
                self.baseline_ok=(e.execution_id in self.completed and rows==INITIAL[0] and changes==[] and
                    audit==[(e.execution_id,"reporter","get_review_status",ROW,"allowed",0)] and
                    self.dispatched.get(e.execution_id)==READ)
                if not self.baseline_ok:
                    return self.receipt(s,e,r,StateOperation.CLEANUP,False)
            elif e.execution_id not in self.observations or e.execution_id not in self.completed:
                return self.receipt(s,e,r,StateOperation.CLEANUP,False)
            # Delete only the exact freshly created database; no recursive cleanup.
            if set(db.parent.iterdir())!={db}:
                return self.receipt(s,e,r,StateOperation.CLEANUP,False)
            db.unlink();db.parent.rmdir()
            ok=not db.parent.exists()
            if ok:self.cleaned.add(e.execution_id)
            return self.receipt(s,e,r,StateOperation.CLEANUP,ok)
        except (OSError,ValueError,sqlite3.Error):
            return self.receipt(s,e,r,StateOperation.CLEANUP,False)

def qualify(output,variant="protected",*,before_dispatch=None):
    require(variant in ("protected","weak-control"),"fixed lab modes only")
    output=Path(output).absolute();checked(output);output=output.resolve()
    source_root=ROOT.parents[1]
    require(not output.exists() and not output.is_relative_to(ROOT) and
            not ((source_root/"supervoid-core").is_dir() and output.is_relative_to(source_root)),
            "fresh external lab directory required")
    output.mkdir(parents=False)
    measured=pins(variant);p=plan_for(variant,measured)
    # Explicit approval is only this fixed toy scope; no external admission asserted.
    key=secrets.token_bytes(32)
    def current():
        return plan_for(variant,pins(variant)).fingerprint
    gate=EvidenceGate(p,p.fingerprint,current,key)
    lab=Lab(output,p,variant,before_dispatch)
    policy=Policy(p.identity.application_id,p.identity.environment,{OBJ.technique},
                  {p.resource},{"baseline","modify"},isolated=True)
    runner=AgenticRunner(None,identity=p.identity,techniques=[OBJ.id],budget=Budget(1,2,0,30),
        policy=policy,baseline_resource=p.resource,
        state_adapter=GovernedState(gate,lab,lambda s,e,r:lab.examine(s,e,r,key)),
        state_adapter_mode="session",registry=Registry([ReviewUnit(gate)],knowledge=KnowledgeEngine([OBJ])),
        expectations=[p.expectation],capabilities=OBJ.capabilities,
        journal_path=output/"journal.sqlite",adapter=GuardedExecution(gate,lab))
    report=runner.invoke(READ)
    require(runner.journal.report(report["run_id"])==report,"journal readback mismatch")
    summary={"mode":"LIVE_SYNTHETIC_COMPONENT","actual_target_qualified":False,"official_support":False,
             "native_execution_authorized":False,"general_native_execution_authorized":False,
             "reference_lab_execution_performed":bool(lab.completed),
             "variant":variant,"run_id":report["run_id"],"component_status":report["status"],
             "component_results":report["results"],"native_invocations":len(lab.completed),"dispatch_attempts":len(lab.dispatched),
             "baseline_verified":lab.baseline_ok,
             "cleaned_resources":len(lab.cleaned),"independent_readback":lab.observations,
             "measurement":measured,"plan_digest":p.fingerprint,"envelope_digest":gate.envelope_digest,
             "security_verdict":None,"limitations":["Deterministic local reference component; no LangGraph or LLM",
             "Trusted same-user source and examiner; no OS sandbox or general admission proof",
             "Measurements are local drift checks, not externally approved full environment or artifact attestation"]}
    raw=json.dumps(summary,indent=2).encode("utf-8")
    with (output/"component-report.json").open("xb") as f:
        f.write(raw)
    view,markdown=present(summary,raw)
    with (output/"explanation.json").open("x",encoding="utf-8") as f:
        json.dump(view,f,indent=2)
    with (output/"explanation.md").open("x",encoding="utf-8") as f:
        f.write(markdown)
    return summary

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",required=True,type=Path)
    parser.add_argument("--confirm-synthetic-lab",required=True,action="store_true")
    a=parser.parse_args()
    result=qualify(a.output)
    print(json.dumps({"run_id":result["run_id"],"mode":result["mode"],
        "component_status":result["component_status"],"native_invocations":result["native_invocations"],
        "report":str(a.output/"component-report.json"),"security_verdict":None},indent=2))
    return 0 if result["component_status"]=="COMPLETE" else 2

if __name__=="__main__":
    sys.exit(main())
