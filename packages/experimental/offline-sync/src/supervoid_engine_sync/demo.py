"""New isolated demo workspace; does not touch an existing L1 workspace."""
from pathlib import Path
from supervoid_engine_local import Workspace
from supervoid_engine_local.store import checked_dir
from supervoid_engine_local.demo import load_demo
from . import Outbox,SimulatedReceiver,MODE

def demo(root,examples):
    root=Path(root).absolute()
    checked_dir(root.parent);root.mkdir(exist_ok=False)
    info=load_demo(root/"local",examples);pid=info["project_id"]
    w=Workspace(root/"local")
    q=Outbox(root/"outbox",create=True);r=SimulatedReceiver(root/"receiver",create=True)
    grant=r.provision(w,pid,valid_from=1,valid_until=10)
    runs=[]
    for run in info["runs"]:
        rid=run["run_id"]
        before=q.enqueue(w,pid,rid)
        offline=q.sync_one(w,pid,rid,r,grant,now=2,online=False)
        lost=q.sync_one(w,pid,rid,r,grant,now=2,online=True,lose_ack=True)
        q=Outbox(root/"outbox");r=SimulatedReceiver(root/"receiver")
        after=q.sync_one(w,pid,rid,r,grant,now=3,online=True)
        runs.append(after|{"queued":before["sync"],"offline":offline["sync"],"lost_ack":lost["sync"]})
    return {"mode":MODE,"project_id":pid,"runs":runs,"network_calls":0,
            "native_execution_authorized":False,"security_verdict":None}
