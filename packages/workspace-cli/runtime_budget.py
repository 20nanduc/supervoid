"""Single-writer supervisor accounting. A partial record is never a restart permit."""
from dataclasses import asdict, dataclass
import json
import os
from threading import Lock
from time import monotonic
from uuid import uuid4


def require(ok):
    if not ok:
        raise ValueError("runtime enforcement refused")


@dataclass(frozen=True)
class Limits:
    iterations: int
    workflow_invocations: int
    controls: int
    run_seconds: int
    worker_seconds: int
    output_bytes: int
    provider_calls: int = 0
    spend: int = 0
    retries: int = 0
    resumes: int = 0

    def __post_init__(self):
        require(all(type(v) is int and v>=0 for v in asdict(self).values()))
        require(self.provider_calls==self.spend==self.retries==self.resumes==0)


def encode(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode("ascii")


def counts(steps):
    charged = [s for s in steps if s["charged"]]
    return dict(iterations=sum(s["decision"] for s in charged),
                workflow_invocations=sum(not s["control"] for s in charged),
                controls=sum(s["control"] for s in charged),
                denied=len(steps)-len(charged),attempted=sum(s["attempted"] for s in steps),
                started=sum(s["started"] for s in steps),stopped=sum(s["stopped"] for s in steps),
                completed=sum(s["completed"] for s in steps),released=sum(s["released"] for s in steps),
                provider_calls=0,spend=0,retries=0,resumes=0)


class Runtime:
    """Reserve before spawn. No refunds, retries, or continuation from disk.

    Only the supervisor writes here. A new attempt requires a fresh directory
    and separate authority. The initial hold survives abrupt process death.
    """
    def __init__(self,path,plan,limits,*,cancellation=None):
        self.path,self.plan,self.limits = path,plan,limits
        self.deadline = monotonic()+limits.run_seconds
        self.cancellation = cancellation
        self.steps = []
        self.lock = Lock()
        self._previous = None
        self._persist()

    def snapshot(self):
        steps = [s.copy() for s in self.steps]
        return dict(schema_version=1,plan_sha256=self.plan,limits=asdict(self.limits),
                    steps=steps,counts=counts(steps))

    def _persist(self):
        payload = encode(self.snapshot())
        path = self.path
        if self._previous is not None:
            require(not path.is_symlink() and path.stat().st_nlink==1
                    and path.stat().st_size==len(self._previous) and path.read_bytes()==self._previous)
            path = path.with_name("."+str(uuid4())+".tmp")
        with path.open("xb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        if path!=self.path:
            os.replace(path,self.path)
        if os.name=="posix":
            fd = os.open(self.path.parent,os.O_RDONLY|os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        self._previous = payload

    def verify(self):
        require(not self.path.is_symlink() and self.path.stat().st_nlink==1
                and self.path.stat().st_size==len(self._previous)
                and encode(self.snapshot())==self.path.read_bytes()==self._previous)

    def check(self):
        if monotonic()>=self.deadline:
            raise TimeoutError("runtime deadline")
        if self.cancellation is not None and self.cancellation.is_cancelled():
            raise PermissionError("runtime cancelled")

    def reserve(self,stage,execution,store,initial,*,decision,control):
        with self.lock:
            require(type(decision) is bool and type(control) is bool)
            require(all(s["released"] and s["execution"]!=execution and s["stage"]!=stage
                        for s in self.steps))
            step = dict(stage=stage,execution=execution,store_sha256=store,
                        decision=decision,control=control,charged=False,attempted=False,
                        started=False,stopped=False,completed=False,released=False,
                        initial_sha256=initial,observed=False,final_sha256=None,restored_sha256=None,output_bytes=None)
            used = counts(self.steps)
            self.steps.append(step)
            try:
                self.check()
                # A baseline also needs a funded decision to justify its work.
                require(control or self.limits.iterations>0)
                require(used["iterations"]+decision<=self.limits.iterations)
                require(used["controls"]+control<=self.limits.controls)
                require(used["workflow_invocations"]+(not control)<=self.limits.workflow_invocations)
                require(self.limits.worker_seconds>0 and self.limits.output_bytes>0)
                step["charged"] = True
            finally:
                self._persist()

    def mark(self,execution,event,**fields):
        with self.lock:
            step = self.steps[-1]
            order = ("charged","attempted","started","stopped","completed","observed","released")
            require(step["execution"]==execution and event in order[1:]
                    and step[order[order.index(event)-1]] and not step[event])
            required = {"completed":{"output_bytes"},"observed":{"final_sha256"},"released":{"restored_sha256"}}
            require(set(fields)==required.get(event,set()))
            if event=="completed":
                require(0<fields["output_bytes"]<=self.limits.output_bytes)
            if event=="released":
                require(fields["restored_sha256"]==step["initial_sha256"])
            previous = step.copy()
            step.update(fields)
            step[event] = True
            try:
                self._persist()
            except BaseException:
                # Never expose a release or completion that could not be recorded.
                self.steps[-1] = previous
                raise
