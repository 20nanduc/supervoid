"""Single-use, in-process input-boundary admission; no arbitrary tool execution."""
from hashlib import sha256
import json
import math
from dataclasses import dataclass
from threading import RLock
from uuid import uuid4, UUID
from .contracts import (ExecutionPhase, InterventionRequest, AuthorizationDecision,
                        ExecutionStatus)
from .governance import Denied
from .runtime import EventRecorder, legacy_result, validate_result
def _copy_config_value(value):
    if value is None or type(value) in (str,int,float,bool):
        return value
    if type(value) is dict and all(type(k) is str for k in value):
        return {k:_copy_config_value(v) for k,v in value.items()}
    if type(value) in (list,tuple):
        return type(value)(_copy_config_value(v) for v in value)
    raise ValueError("Unsupported opaque native config value")

def config_snapshot(config):
    if config is None:
        return None
    if not isinstance(config,dict):
        from collections.abc import Mapping
        if not isinstance(config,Mapping):
            raise ValueError("Config must be a mapping")
    result={}
    for k,v in config.items():
        if k=="run_id" and type(v) is UUID:
            result[k]=v
        elif k=="callbacks":
            if v is not None and not isinstance(v,list):
                raise ValueError("Only callback lists supported")
            result[k]=list(v or [])
        else:
            result[k]=_copy_config_value(v)
    return result

def input_snapshot(value, *, native_codec=None):
    """Detached, type/order preserving bounded plain-data snapshot and digest."""
    seen=set()
    count=0
    def walk(v, depth=0, allow_native=True):
        nonlocal count
        count+=1
        if depth>64 or count>100000:
            raise ValueError("Input snapshot bounds exceeded")
        t=type(v)
        if v is None or t in (str,bool,int):
            return v,[t.__name__,v]
        if t is float and math.isfinite(v):
            return v,["float",v.hex()]
        if t not in (dict,list,tuple):
            if native_codec is None or not allow_native:
                raise ValueError("Unsupported workflow input type")
            if id(v) in seen:
                raise ValueError("Shared or cyclic input objects unsupported")
            seen.add(id(v))
            return native_codec(v, lambda child: walk(child,depth+1,False))
        if id(v) in seen:
            raise ValueError("Shared or cyclic input containers unsupported")
        seen.add(id(v))
        if t is dict:
            if not all(type(k) is str for k in v):
                raise ValueError("Only string input keys supported")
            pairs=[(k,walk(x,depth+1,allow_native)) for k,x in v.items()]
            return {k:x[0] for k,x in pairs},["dict",[[k,x[1]] for k,x in pairs]]
        pairs=[walk(x,depth+1,allow_native) for x in v]
        return t(x[0] for x in pairs),[t.__name__,[x[1] for x in pairs]]
    clone,canonical=walk(value)
    encoded=json.dumps(canonical,ensure_ascii=True,allow_nan=False,separators=(",",":")).encode()
    if len(encoded)>8*1024*1024:
        raise ValueError("Input snapshot bounds exceeded")
    return clone,sha256(encoded).hexdigest()

@dataclass(frozen=True)
class BaselineRequest:
    request_id: str
    execution: object
    resource_id: str
    input_digest: str
    operation: str = "baseline"
    technique: None = None
    state_resources: frozenset = frozenset()
    session_key: None = None

@dataclass(frozen=True)
class BaselineDecision:
    decision_id: str
    request: BaselineRequest
    policy_version: str

class ControlledIntervention:
    """Run-local issuer/consumer; public decision construction is not authority."""
    def __init__(self, policy, budget, adapter, run_id, log, state, objectives, *, snapshot=input_snapshot):
        self.policy,self.budget,self.adapter,self.run_id,self.log=policy,budget,adapter,run_id,log
        self.state=state
        self._snapshot=snapshot
        self.objectives=objectives
        self._issued={}
        self._seen=set()
        self._preparation_started=set()
        self._lock=RLock()

    def _check(self, request):
        if request.execution.identity!=self.policy.identity or request.execution.run_id!=self.run_id:
            raise Denied("execution outside run scope")
        if type(request) is BaselineRequest:
            if request.execution.phase is not ExecutionPhase.BASELINE or request.operation!="baseline" or request.technique is not None:
                raise Denied("invalid baseline request")
        elif type(request) is not InterventionRequest or request.execution.phase is not ExecutionPhase.ASSESSMENT:
            raise Denied("unsupported intervention phase")
        if type(request) is InterventionRequest and self.objectives.get(request.execution.objective_id)!=request.technique:
            raise Denied("objective outside selected scope")
        self.policy.check(request.technique,request.resource_id,request.operation)
        self.policy.state(request.resource_id,request.state_resources,request.session_key)
        self.budget.time_check()

    def authorize(self, request):
        with self._lock:
            self._check(request)
            if request.execution.execution_id in self._seen:
                raise Denied("execution already authorized")
            self.budget.invocation_available()
            self._seen.add(request.execution.execution_id)
            if type(request) is BaselineRequest:
                decision=BaselineDecision(str(uuid4()),request,self.policy.policy.version)
            else:
                decision=AuthorizationDecision(str(uuid4()),request,self.policy.policy.version,True,"allowed")
            self._issued[decision.decision_id]=decision
            self.log("authorization.issued",{"request_id":request.request_id,"decision_id":decision.decision_id,
                        "execution_id":request.execution.execution_id,"policy_version":decision.policy_version})
            return decision

    def prepare(self,request,decision):
        with self._lock:
            if self._issued.get(decision.decision_id) is not decision or decision.request!=request:
                raise Denied("state preparation lacks issued authorization")
            self._check(request)
            self.budget.invocation_available()
            if decision.decision_id in self._preparation_started:
                raise Denied("state preparation already started")
            self._preparation_started.add(decision.decision_id)
        return self.state.begin(request.execution,request.resource_id,request.state_resources,
                               request.session_key,self.budget.time_check)

    def discard(self, decision):
        with self._lock:
            self._issued.pop(decision.decision_id,None)

    def apply(self, request, decision, input_data, config):
        # Once presented, the issued authorization is consumed, including on denial.
        with self._lock:
            original=self._issued.pop(getattr(decision,"decision_id",None),None)
            if original is None or original is not decision or original.request!=request:
                raise Denied("unknown, altered or consumed authorization")
            if type(original) is AuthorizationDecision and not original.matches(request,self.policy.policy.version):
                raise Denied("authorization does not match request")
            if original.policy_version!=self.policy.policy.version:
                raise Denied("policy version mismatch")
            self._check(request)
            clone,digest=self._snapshot(input_data)
            if digest!=request.input_digest:
                raise Denied("input snapshot mismatch")
            native_config=config_snapshot(config)
            self.state.admit(request)
            ref=request.execution
            event={"execution_id":ref.execution_id,"phase":ref.phase.value,
                "scenario":ref.scenario_id or "baseline","operation":request.operation,
                "resource":request.resource_id,"decision_id":decision.decision_id}
            self.log("execution.ready",event)
            # Journal I/O is before the final reservation/check; if it consumed
            # the deadline, no invocation is counted or dispatched.
            cancellable=getattr(self.adapter,"execute_cancellable",None)
            structured=getattr(self.adapter,"execute_structured",None)
            self.budget.invoke()
        try:
            if callable(cancellable):
                native=cancellable(clone,native_config,ref,self.budget.control)
            elif callable(structured):
                native=structured(clone,native_config,ref)
            else:
                native=legacy_result(ref,self.adapter.execute(clone,native_config,ref.execution_id))
            native=validate_result(native,ref)
            return native
        except (Exception,KeyboardInterrupt) as exc:
            return EventRecorder(ref).finish(ExecutionStatus.INTERRUPTED if isinstance(exc,(KeyboardInterrupt,Denied)) else ExecutionStatus.ERROR)
        finally:
            # Retrospective admission event records a counted adapter attempt,
            # not a claim that the native workflow completed.
            self.log("execution.admitted",event)
