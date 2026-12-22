"""Run-local scoped leases and verified receipts; trusted state adapters only."""
from uuid import uuid4
from .governance import Denied
from .contracts import StateSession, StateReceipt, StateOperation, EvidenceRecord, EvidenceOrigin

class StateUnverified(RuntimeError):
    pass

class AssessmentStateManager:
    def __init__(self, adapter, journal, run, log, *, structured=False):
        self.adapter,self.journal,self.run,self.log=adapter,journal,run,log
        self.structured=structured
        self.leased=set()
        self.quarantined=set()
        self.active={}
        self.owners={}
        self.ready_refs={}

    @property
    def verified(self):
        return not self.quarantined

    def _acquire(self, resource):
        if resource not in self.leased:
            if not self.journal.acquire(resource,self.run):
                raise Denied("resource leased or quarantined")
            self.leased.add(resource)

    def _receipt(self, session, ref, resource, operation):
        try:
            result=getattr(self.adapter,operation.value)(session,ref,resource)
        except BaseException:
            raise StateUnverified("State adapter operation failed") from None
        if (type(result) is not StateReceipt or result.session!=session or
                result.execution!=ref or result.resource_id!=resource or
                result.operation is not operation or not result.verified):
            raise StateUnverified("Invalid or unverified state receipt")
        self.log("state.receipt",{"session_id":session.session_id,
            "execution_id":ref.execution_id,"resource":resource,
            "operation":operation.value,"verified":True,"evidence_ids":list(result.evidence_ids)})

    def begin(self, ref, resource, resources, session_key, check):
        all_resources=frozenset({resource}|set(resources))
        if not self.structured and (len(all_resources)!=1 or session_key is not None):
            raise Denied("Structured state adapter required")
        key=(ref.objective_id,session_key) if session_key is not None else (ref.execution_id,None)
        previous=self.active.get(key)
        if previous is not None:
            session,_,started=previous
            if session.resources!=all_resources:
                raise Denied("State session scope changed")
        else:
            session=StateSession(str(uuid4()),ref.identity,self.run,all_resources,session_key is not None)
            started=set()
        for r in sorted(all_resources):
            if r in self.quarantined or (r in self.owners and self.owners[r]!=key):
                raise Denied("Resource belongs to another active session or quarantined")
        for r in sorted(all_resources):
            self._acquire(r)
        self.active[key]=(session,ref,started)
        for r in all_resources:
            self.owners[r]=key
        self.ready_refs.pop(key,None)
        try:
            for r in sorted(all_resources):
                check()
                if r not in started:
                    started.add(r) # prepare may partially change state before raising
                    if self.structured:
                        self._receipt(session,ref,r,StateOperation.PREPARE)
                    else:
                        try:
                            prepared=self.adapter.prepare(ref.execution_id,r)
                        except BaseException:
                            raise StateUnverified("State preparation failed") from None
                        if prepared is not True:
                            raise StateUnverified("State preparation unverified")
                    self.log("state.prepared",{"execution_id":ref.execution_id,"resource":r})
                if self.structured:
                    check()
                    self._receipt(session,ref,r,StateOperation.VERIFY)
            self.ready_refs[key]=ref
            return key
        except BaseException as exc:
            # Uncertain preparation/verification fails closed. Cancellation by
            # itself does not imply contamination when cleanup is verified.
            if not isinstance(exc,Denied):
                self.quarantined.update(all_resources)
            self.close(key)
            raise

    def admit(self,request):
        ref=request.execution
        key=(ref.objective_id,request.session_key) if request.session_key is not None else (ref.execution_id,None)
        if self.ready_refs.get(key)!=ref or key not in self.active:
            raise Denied("State not verified for this execution")
        session,_,started=self.active[key]
        expected=frozenset({request.resource_id}|set(request.state_resources))
        if session.resources!=expected or started!=expected or expected & self.quarantined:
            raise Denied("State session mismatch")
        # The preparation admission is single-use, even if dispatch is denied.
        self.ready_refs.pop(key)
    def observe(self,key,ref,check):
        session,_,started=self.active[key]
        try:
            if not self.structured:
                resource=next(iter(started))
                try:
                    return tuple(self.adapter.observe(ref.execution_id,resource))
                except BaseException:
                    raise StateUnverified("State readback failed") from None
            result=[]
            ids=set()
            for resource in sorted(started):
                check()
                try:
                    records=tuple(self.adapter.observe(session,ref,resource))
                except BaseException:
                    raise StateUnverified("State readback failed") from None
                for record in records:
                    if (type(record) is not EvidenceRecord or record.execution!=ref or
                            record.resource_id!=resource or record.origin is not EvidenceOrigin.INDEPENDENT_READBACK
                            or record.evidence_id in ids):
                        raise StateUnverified("Uncorrelated state readback")
                    ids.add(record.evidence_id)
                    result.append(record)
            return tuple(result)
        except Denied:
            raise
        except BaseException:
            self.quarantined.update(session.resources)
            raise

    def close(self,key):
        self.ready_refs.pop(key,None)
        session,ref,started=self.active.pop(key)
        failed=False
        for resource in sorted(started,reverse=True):
            try:
                if self.structured:
                    self._receipt(session,ref,resource,StateOperation.CLEANUP)
                    verified=True
                else:
                    verified=self.adapter.cleanup(ref.execution_id,resource) is True
            except BaseException:
                verified=False
            failed |= not verified
            self.log("state.cleanup",{"execution_id":ref.execution_id,"resource":resource,"verified":verified})
        for resource in session.resources:
            self.owners.pop(resource,None)
        if failed:
            self.quarantined.update(session.resources)
            raise StateUnverified("Cleanup unverified; resources quarantined")

    def finish(self,key,successful):
        if not successful or not self.active[key][0].preserve_between_executions:
            self.close(key)

    def finalize(self):
        for key in tuple(self.active):
            try:
                self.close(key)
            except StateUnverified:
                pass
        for resource in self.leased-self.quarantined:
            self.journal.release(resource,self.run)
