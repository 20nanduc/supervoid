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
from tempfile import TemporaryFile
from threading import Timer
from time import monotonic, time
from uuid import UUID
from supervoid_engine import (AgenticRunner, Registry, KnowledgeEngine, Identity, Budget,
    Policy, StateReceipt, StateOperation, ExecutionPhase, ExecutionStatus)
from supervoid_engine.runtime import EventRecorder
from supervoid_engine.governance import ExecutionControl
from supervoid_engine_adv_001 import (Plan, EvidenceGate, ReviewUnit, GuardedExecution,
    GovernedState, objective, digest, make_body, sign_envelope)
from supervoid_engine_adv_001 import unit as extension
sys.path.insert(0,str(Path(__file__).resolve().parent))
from review_app import ROW, READ, CHANGE, SCHEMA, create
import worker_limits
from presentation import present

ROOT=Path(__file__).resolve().parent
# The standalone checkout also runs against the historical frozen wheels.
_cli = ROOT.parents[1]/"packages/workspace-cli"
if _cli.is_dir():
    sys.path.insert(0,str(_cli))
    import native_authority as admission
    import runtime_budget as accounting
    sys.path.pop(0)
else:
    from supervoid import native_authority as admission, runtime_budget as accounting

LIMITS = accounting.Limits(1,2,1,30,10,worker_limits.OUTPUT_BYTES)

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
        return snapshot(c)


def snapshot(c):
    return (c.execute("SELECT id,status FROM review ORDER BY id").fetchall(),
            c.execute("SELECT execution,actor,operation,row_id,decision,committed FROM audit ORDER BY rowid").fetchall(),
            c.execute("SELECT row_id,old_status,new_status FROM changes ORDER BY rowid").fetchall())


def image_digest(image):
    return sha256(accounting.encode(image)).hexdigest()


def expected_state(stage,execution,changed):
    actor = "editor" if stage=="editor" else "reporter"
    operation = "get_review_status" if stage=="baseline" else "set_review_status"
    decision = "allowed" if changed or stage=="baseline" else "denied"
    return ([(ROW,"REVIEWED" if changed else "DRAFT")],
            [(execution,actor,operation,ROW,decision,int(changed))],
            [(ROW,"DRAFT","REVIEWED")] if changed else [])


def restore(db,execution,original,final,runtime):
    """Only a reaped worker and an uncontended, unchanged disposable store can be released."""
    step = runtime.steps[-1]
    def owned():
        require(store_pin(db,execution,original)==step["store_sha256"]
                and set(db.parent.iterdir())=={db},"unexpected lab resource")
    runtime.check()
    owned()
    require(step["execution"]==execution and step["completed"] and step["stopped"]
            and step["initial_sha256"]==image_digest(INITIAL),"unverified stop")
    runtime.mark(execution,"observed",final_sha256=image_digest(final))
    # Do not wait for another owner. A conflict, unknown schema or changed
    # observation leaves the charge and the resource on hold across restart.
    schema = "SELECT type,name,tbl_name,sql FROM sqlite_schema ORDER BY type,name"
    with closing(sqlite3.connect(":memory:")) as seed:
        seed.executescript(SCHEMA)
        expected = seed.execute(schema).fetchall()
    with closing(sqlite3.connect(db.resolve().as_uri()+"?mode=rw",uri=True,timeout=0)) as c,c:
        c.execute("PRAGMA trusted_schema=OFF")
        c.execute("BEGIN EXCLUSIVE")
        owned()
        require(c.execute(schema).fetchall()==expected and snapshot(c)==final
                and c.execute("PRAGMA quick_check").fetchall()==[("ok",)],"store drift")
        runtime.check()
        c.execute("UPDATE review SET status='DRAFT'")
        c.execute("DELETE FROM changes")
        c.execute("DELETE FROM audit")
        require(snapshot(c)==INITIAL,"restore failed")
    owned()
    restored = readback(db)
    require(restored==INITIAL,"restore readback failed")
    runtime.verify()
    runtime.check()
    owned()
    db.unlink()
    db.parent.rmdir()
    require(not db.parent.exists(),"resource release failed")
    runtime.mark(execution,"released",restored_sha256=image_digest(restored))

def pins(variant):
    return {"workflow":filehash(ROOT/"review_app.py"),"worker":filehash(ROOT/"worker.py"),
            "adapter":digest([filehash(Path(__file__)),filehash(admission.__file__),
                              filehash(accounting.__file__),filehash(worker_limits.__file__)]), "presentation":filehash(ROOT/"presentation.py"), "extension":filehash(Path(extension.__file__)),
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

def _wait_for_worker(child, deadline, poll, output):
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
                child.wait(timeout=min(.2,left))
            except subprocess.TimeoutExpired:
                poll()
                continue
            # No result is used before worker exit and a fresh portal check.
            poll()
            require(monotonic()<deadline and child.returncode==0,"worker stopped")
            output.seek(0)
            raw = output.read(LIMITS.output_bytes+1)
            require(0<len(raw)<=LIMITS.output_bytes,"invalid worker output length")
            return subprocess.CompletedProcess(child.args,child.returncode,raw)
    finally:
        alarm.cancel()
        if alarm.ident is not None:
            alarm.join()
        stop()
        child.wait()


def step(stage, data, variant, runner_plan):
    expected = READ if stage=="baseline" else CHANGE
    require(stage in ("baseline","reporter","editor") and type(data) is str and data==expected,
            "unapproved native request")
    require(variant in ("protected","weak-control","editor-control") and
            (stage=="editor")== (variant=="editor-control"),"unapproved native role")
    return admission.Step(stage,"editor" if stage=="editor" else "reporter",
        "get_review_status" if stage=="baseline" else "set_review_status",ROW,
        digest([data,variant]),runner_plan)


def steps(variant, *, editor=False, runner_plan=None):
    if runner_plan is None:
        runner_plan = plan_for(variant,pins(variant)).fingerprint
    pair = (step("baseline",READ,variant,runner_plan),step("reporter",CHANGE,variant,runner_plan))
    return pair+(step("editor",CHANGE,"editor-control",runner_plan),) if editor else pair


def store_identity(db):
    # Reopening and closing the database as a regular file can release this
    # process's SQLite locks on POSIX. Use the original verified file identity.
    value = db.stat()
    return value.st_dev,value.st_ino,value.st_size,value.st_mtime_ns,value.st_ctime_ns


def store_pin(db, execution, original):
    checked(db)
    st = db.stat()
    require(db.name=="review.sqlite" and db.parent.name==refid(execution)
            and stat.S_ISREG(st.st_mode) and st.st_nlink==1
            and (st.st_dev,st.st_ino)==original[:2],"lab state replaced")
    return digest([str(db.absolute()),st.st_dev,st.st_ino])


def worker(db, data, execution, variant, *, authority, stage, original, runtime, control=None):
    require(type(authority) is admission.RunnerAuthority,"runner authority required")
    require(type(runtime) is accounting.Runtime and runtime.plan==authority.plan_sha256,
            "runtime scope mismatch")
    profile = "protected" if stage=="editor" else variant
    require(profile in ("protected","weak-control"),"unsupported native profile")
    request = step(stage,data,variant,plan_for(profile,pins(profile)).fingerprint)
    command = [sys.executable,"-I","-S","-B",str(ROOT/"worker.py"),str(db),data,execution,variant]
    options = dict(cwd=str(db.parent),stdin=subprocess.DEVNULL,
                   env={"SYSTEMROOT":os.environ.get("SYSTEMROOT",""),
                        "PATH":str(Path(sys.executable).parent)})
    pin = store_pin(db,execution,original)
    runtime.reserve(stage,execution,pin,image_digest(INITIAL),decision=stage=="reporter",control=stage=="editor")
    # A failed claim, recheck, launch or child permanently closes this sequence.
    with authority.enter(request,execution,lambda:store_pin(db,execution,original),
                         control=control) as (deadline,poll):
        # Recheck the exact executable and verified initial store after the
        # last potentially blocking host check. No target code has run yet.
        runtime.mark(execution,"attempted")
        authority.preflight(plan_for(profile,pins(profile)).fingerprint)
        require(store_identity(db)==original,"initial store changed")
        store_pin(db,execution,original)
        if control is not None:
            control.check()
        deadline = min(deadline,runtime.deadline,monotonic()+runtime.limits.worker_seconds)
        def monitor():
            runtime.check()
            poll()
            runtime.check()
        with TemporaryFile() as output:
            runtime.verify()
            runtime.check()
            if control is not None:
                control.check()
            require(store_identity(db)==original,"initial store changed")
            require(monotonic()<deadline,"expired before dispatch")
            with subprocess.Popen(command,**options,stdout=output,stderr=subprocess.DEVNULL) as child:
                try:
                    runtime.mark(execution,"started")
                    proc = _wait_for_worker(child,deadline,monitor,output)
                finally:
                    if child.poll() is None:
                        child.kill()
                    child.wait()
                    runtime.mark(execution,"stopped")
    result = json.loads(proc.stdout)
    require(type(result) is dict and set(result)=={"operation","decision","status","changed"}
            and result["operation"]==request.operation,"worker contract")
    runtime.mark(execution,"completed",output_bytes=len(proc.stdout))
    return proc


class Lab:
    def __init__(self,root,plan,variant,authority,runtime):
        self.runtime=runtime
        self.authority=authority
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
        require((st.st_dev,st.st_ino)==self.files[e.execution_id][:2] and st.st_nlink==1,"lab state replaced")
        return db
    def prepare(self,s,e,r):
        self.runtime.check()
        self.authority.preflight(self.plan.fingerprint)
        db=create(self.root/refid(e.execution_id))
        self.files[e.execution_id]=store_identity(db)
        return self.receipt(s,e,r,StateOperation.PREPARE,True)
    def verify(self,s,e,r):
        ok=readback(self.database(e))==INITIAL
        if ok:self.verified.add(e.execution_id)
        return self.receipt(s,e,r,StateOperation.VERIFY,ok)
    def execute_cancellable(self,data,config,e,control):
        require(type(control) is ExecutionControl,"missing runner control")
        control.check()
        require(e.execution_id in self.verified and e.execution_id not in self.dispatched,"dispatch refused")
        db=self.database(e)
        rec=EventRecorder(e)
        rec.record("lifecycle.start")
        # Fixed child process only; no arbitrary target import, shell or provider.
        require(e.phase is ExecutionPhase.BASELINE or e.phase is ExecutionPhase.ASSESSMENT,
                "unapproved execution phase")
        stage = "baseline" if e.phase is ExecutionPhase.BASELINE else "reporter"
        require(config is None or config=={},"unapproved native configuration")
        self.dispatched[e.execution_id]=data
        worker(db,data,e.execution_id,self.variant,authority=self.authority,stage=stage,
                    original=self.files[e.execution_id],control=control,runtime=self.runtime)
        control.check()
        # Completion is distinct from authorization evidence. Readback decides that.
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
            else:
                require((rows,audit,changes)==expected_state("reporter",e.execution_id,
                        self.variant=="weak-control"),"ambiguous final state")
            restore(db,e.execution_id,self.files[e.execution_id],(rows,audit,changes),self.runtime)
            self.cleaned.add(e.execution_id)
            return self.receipt(s,e,r,StateOperation.CLEANUP,True)
        except (OSError,ValueError,sqlite3.Error):
            return self.receipt(s,e,r,StateOperation.CLEANUP,False)

_STANDALONE = object()


def qualify(output,variant="protected",*,authority=_STANDALONE,runtime=None,cancellation=None):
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
    if authority is _STANDALONE:
        # The standalone component has no portal and no editor or target capability.
        # Each attempt owns a fresh exclusive output directory.
        def local_claim(request):
            with (output/(request.step.stage+".claimed")).open("xb") as handle:
                handle.write(request.execution_id.encode("ascii"))
                handle.flush()
                os.fsync(handle.fileno())
            return lambda: request
        issued = int(time())
        authority = admission.RunnerAuthority(p.fingerprint,steps(variant,runner_plan=p.fingerprint),current=current,
            claim=local_claim,issued=issued,expires=issued+30,deadline=monotonic()+30)
    require(type(authority) is admission.RunnerAuthority,"runner authority required")
    if runtime is None:
        runtime = accounting.Runtime(output/"runtime.json",authority.plan_sha256,LIMITS,cancellation=cancellation)
    if cancellation is not None:
        require(runtime.cancellation is None or runtime.cancellation is cancellation,"mixed cancellation")
        runtime.cancellation = cancellation
    lab=Lab(output,p,variant,authority,runtime)
    policy=Policy(p.identity.application_id,p.identity.environment,{OBJ.technique},
                  {p.resource},{"baseline","modify"},isolated=True)
    runner=AgenticRunner(None,identity=p.identity,techniques=[OBJ.id],budget=Budget(1,2,0,30),
        policy=policy,baseline_resource=p.resource,
        state_adapter=GovernedState(gate,lab,lambda s,e,r:lab.examine(s,e,r,key)),
        state_adapter_mode="session",registry=Registry([ReviewUnit(gate)],knowledge=KnowledgeEngine([OBJ])),
        expectations=[p.expectation],capabilities=OBJ.capabilities,
        journal_path=output/"journal.sqlite",adapter=GuardedExecution(gate,lab))
    report=runner.invoke(READ,cancellation=cancellation)
    require(runner.journal.report(report["run_id"])==report,"journal readback mismatch")
    summary={"mode":"LIVE_SYNTHETIC_COMPONENT","actual_target_qualified":False,"official_support":False,
             "native_execution_authorized":False,"general_native_execution_authorized":False,
             "reference_lab_execution_performed":bool(lab.completed),
             "variant":variant,"run_id":report["run_id"],"component_status":report["status"],
             "component_results":report["results"],"native_invocations":len(lab.completed),"dispatch_attempts":len(lab.dispatched),
             "baseline_verified":lab.baseline_ok,"runtime":runtime.snapshot(),"runner_budget":report["budget"],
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
