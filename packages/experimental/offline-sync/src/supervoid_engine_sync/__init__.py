"""WP06 L2: local fixture sync simulation only; no networking, tokens or worker."""
from uuid import uuid4
from supervoid_engine_runtime_offline import canonical,require,uid
from supervoid_engine_local import Workspace
from supervoid_engine_local.store import hash_bytes
from .contracts import SDK_SHA,MODE,integer,enrollment,packet,validate_packet,receipt
from .ledger import Ledger

def project_config(workspace,pid):
    uid(pid)
    require(type(workspace) is Workspace,"L1_WORKSPACE_REQUIRED")
    matches=[p for p in workspace.projects() if p["project_id"]==pid]
    require(len(matches)==1,"PROJECT_NOT_FOUND")
    return matches[0]["config_sha256"]

class SimulatedReceiver:
    """Trusted test double, durable acceptance only; no endpoint or real auth."""
    def __init__(self,root,*,create=False):
        self.ledger=Ledger(root,"receiver",create=create)

    def provision(self,workspace,pid,*,valid_from,valid_until):
        cfg=project_config(workspace,pid)
        with self.ledger.transaction(True) as c:
            prev=c.execute("SELECT grant_bytes FROM grants WHERE project=?",(pid,)).fetchone()
            old=enrollment(prev[0]) if prev else None
            require(old is None or old["project_id"]==pid and old["config_sha256"]==cfg,"PROJECT_DRIFT")
            raw=canonical({"schema_version":1,"mode":MODE,"credential_kind":"synthetic-machine-reference",
                "enrollment_id":str(uuid4()),"project_id":pid,"config_sha256":cfg,"sdk_sha256":SDK_SHA,
                "generation":old["generation"]+1 if old else 1,"valid_from":valid_from,"valid_until":valid_until})
            enrollment(raw)
            c.execute("INSERT INTO grants VALUES (?,?,0) ON CONFLICT(project) DO UPDATE SET grant_bytes=excluded.grant_bytes,revoked=0",(pid,raw))
        return raw

    def revoke(self,pid):
        uid(pid)
        with self.ledger.transaction(True) as c:
            require(c.execute("UPDATE grants SET revoked=1 WHERE project=?",(pid,)).rowcount==1,"UNKNOWN_GRANT")

    @staticmethod
    def _authorize(c,e,grant,now):
        integer(now)
        g=enrollment(grant)
        require(g["project_id"]==e["project_id"] and g["config_sha256"]==e["config_sha256"],"GRANT_SCOPE")
        require(c.execute("SELECT grant_bytes,revoked FROM grants WHERE project=?",(g["project_id"],)).fetchone()==(grant,0),"GRANT_REVOKED_OR_STALE")
        require(g["valid_from"]<=now<g["valid_until"],"GRANT_EXPIRED_OR_NOT_YET_VALID")

    def accept(self,raw,grant,*,now,workspace):
        e=validate_packet(raw)
        # The offline test oracle uses the pinned L1 verifier, not backend trust.
        # L3 must replace this with independently authorized ingestion and validation.
        require(type(workspace) is Workspace,"L1_WORKSPACE_REQUIRED")
        require(packet(workspace.export_envelope(e["project_id"],e["run_id"]))==raw,"SOURCE_MISMATCH")
        key=(e["project_id"],e["run_id"])
        with self.ledger.transaction(True) as c:
            self._authorize(c,e,grant,now)
            old=c.execute("SELECT packet,digest FROM accepted WHERE project=? AND run=?",key).fetchone()
            pair=(raw,hash_bytes(raw))
            require(old is None or old==pair,"INGEST_CONFLICT")
            if old is None:c.execute("INSERT INTO accepted VALUES (?,?,?,?)",key+pair)
        return receipt(raw)

    def confirm(self,raw,ack,grant,*,now):
        e=validate_packet(raw)
        require(ack==receipt(raw),"ACK_MISMATCH")
        with self.ledger.transaction() as c:
            self._authorize(c,e,grant,now)
            require(c.execute("SELECT packet,digest FROM accepted WHERE project=? AND run=?",
                    (e["project_id"],e["run_id"])).fetchone()==(raw,hash_bytes(raw)),"ACK_NOT_DURABLE")

class Outbox:
    def __init__(self,root,*,create=False):
        self.ledger=Ledger(root,"outbox",create=create)

    def enqueue(self,workspace,pid,rid):
        require(type(workspace) is Workspace,"L1_WORKSPACE_REQUIRED")
        raw=packet(workspace.export_envelope(pid,rid));validate_packet(raw)
        pair=(raw,hash_bytes(raw))
        with self.ledger.transaction(True) as c:
            old=c.execute("SELECT packet,digest FROM queue WHERE project=? AND run=?",(pid,rid)).fetchone()
            require(old is None or old==pair,"QUEUE_CONFLICT")
            if old is None:c.execute("INSERT INTO queue VALUES (?,?,?,?,NULL)",(pid,rid)+pair)
        return self.status(workspace,pid,rid)

    @staticmethod
    def _entry(c,workspace,pid,rid):
        require(type(workspace) is Workspace,"L1_WORKSPACE_REQUIRED")
        uid(pid);uid(rid)
        row=c.execute("SELECT packet,digest,ack FROM queue WHERE project=? AND run=?",(pid,rid)).fetchone()
        require(row is not None,"QUEUE_NOT_FOUND")
        raw,h,ack=row
        e=validate_packet(raw)
        require((e["project_id"],e["run_id"])==(pid,rid) and hash_bytes(raw)==h
                and raw==packet(workspace.export_envelope(pid,rid)),"QUEUE_INTEGRITY")
        require(ack is None or ack==receipt(raw),"ACK_INTEGRITY")
        return raw,ack,e

    def status(self,workspace,pid,rid):
        with self.ledger.transaction() as c:
            _,ack,e=self._entry(c,workspace,pid,rid)
        return {"mode":MODE,"project_id":pid,"run_id":rid,
                "execution":e["report"]["execution"],"fixture_verdict":e["report"]["fixture_verdict"],
                "recovery":e["report"]["recovery"],"security_verdict":None,"execution_authorized":False,
                "connectivity":"not-checked","sync":"simulated-acknowledged" if ack else "pending",
                "publication":"not-published","report_url":None}

    def sync_one(self,workspace,pid,rid,receiver,grant,*,now,online,lose_ack=False):
        require(type(receiver) is SimulatedReceiver and type(online) is bool and type(lose_ack) is bool,"SIMULATION_ONLY")
        with self.ledger.transaction() as c:
            raw,ack,_=self._entry(c,workspace,pid,rid)
        if not online:return self.status(workspace,pid,rid)|{"connectivity":"simulated-offline"}
        if ack is None:
            ack=receiver.accept(raw,grant,now=now,workspace=workspace)
            if lose_ack:return self.status(workspace,pid,rid)|{"connectivity":"simulated-ack-lost"}
        receiver.confirm(raw,ack,grant,now=now)
        with self.ledger.transaction(True) as c:
            current,old,_=self._entry(c,workspace,pid,rid)
            require(current==raw and old in (None,ack),"ACK_CONFLICT")
            c.execute("UPDATE queue SET ack=? WHERE project=? AND run=?",(ack,pid,rid))
        return self.status(workspace,pid,rid)|{"connectivity":"simulated-online"}
