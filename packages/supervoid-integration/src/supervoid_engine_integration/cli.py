"""Local planning CLI. Never imports a target entry point or executes a scenario."""
import argparse
import json
import sys
from pathlib import Path
from .measurement import (measure_tree, measure_environment, read_regular, PlanningError, require)

def read_json(path):
    raw=read_regular(Path(path),2*1024*1024)
    def pairs(items):
        out={}
        for k,v in items:
            require(k not in out,"DUPLICATE_JSON_KEY")
            out[k]=v
        return out
    def reject(_):
        raise PlanningError("INVALID_JSON_NUMBER")
    return json.loads(raw.decode("utf-8"),object_pairs_hook=pairs,parse_constant=reject,parse_float=reject)
def main(argv=None):
    p=argparse.ArgumentParser(description="ATLAS ENGINE read-only experimental planner; no execution")
    subs=p.add_subparsers(dest="command",required=True)
    m=subs.add_parser("measure")
    m.add_argument("--root",required=True)
    r=subs.add_parser("plan")
    for arg in ("root","manifest","facts","bindings","trust","approval","approved-digest","base-wheel","ske-wheel","adv-wheel","output"):
        r.add_argument("--"+arg,required=True)
    a=p.parse_args(argv)
    try:
        if a.command=="measure":
            print(json.dumps({"files":measure_tree(a.root),"environment_digest":measure_environment()},indent=2))
            return 0
        from .planner import prepare
        dest=Path(a.output)
        require(not dest.exists() and not dest.resolve().is_relative_to(Path(a.root).resolve()),"OUTPUT_EXISTS_OR_INSIDE_STAGED_ROOT")
        result=prepare(root=a.root,manifest=read_json(a.manifest),facts=read_json(a.facts),bindings=read_json(a.bindings),
            trust=read_json(a.trust),approval=read_json(a.approval),approved_digest=a.approved_digest,
            wheels={"supervoid-engine":a.base_wheel,"supervoid-engine-ske":a.ske_wheel,"supervoid-engine-adv-001":a.adv_wheel})
        # Exclusive creation. Failed external storage writes are never reported as successful.
        with dest.open("x",encoding="utf-8") as f:
            json.dump(result,f,indent=2,ensure_ascii=False,sort_keys=True)
            f.write("\n")
            f.flush()
            import os
            os.fsync(f.fileno())
        print(result["readiness"],"EXECUTION_AUTHORIZED: FALSE")
        return 0 if result["readiness"]=="EXPERIMENT_CANDIDATE" else 2
    except Exception as exc:
        print("PLANNING REFUSED:",str(exc) if isinstance(exc,PlanningError) else type(exc).__name__,file=sys.stderr)
        return 2
if __name__=="__main__":
    raise SystemExit(main())
