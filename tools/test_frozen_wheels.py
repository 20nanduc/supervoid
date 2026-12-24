"""Explicit, offline qualification of frozen wheel preservation."""
import argparse
from pathlib import Path
import tempfile
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from hashlib import sha256
from build_wheels import FROZEN, ROOT, snapshot, frozen_bytes, need

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--frozen-wheelhouse", type=Path, required=True)
    folder=p.parse_args().frozen_wheelhouse.absolute()
    for name,pin in FROZEN.items():
        src=ROOT/"supervoid-core" if name=="supervoid-engine" else ROOT/"packages"/name.replace("supervoid-engine-","supervoid-",1)
        source=snapshot(src)
        filename,raw=frozen_bytes(folder,name,source)
        need(sha256(raw).hexdigest()==pin,"unexpected approved digest")
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/filename
            for invalid in (None, raw+b"changed"):
                if invalid is not None:
                    f.write_bytes(invalid)
                try:
                    frozen_bytes(f.parent,name,source)
                except RuntimeError:
                    pass
                else:
                    raise AssertionError("missing/changed artifact accepted")
            f.write_bytes(raw)
            changed=dict(source)
            member=next(n for n in changed if n.startswith("src/"))
            changed[member]+=b"\n"
            try:
                frozen_bytes(f.parent,name,changed)
            except RuntimeError:
                pass
            else:
                raise AssertionError("source drift accepted")
        print(name+": exact pin/runtime source PASS; missing, changed and source drift refused")
    need(bool(FROZEN), "no frozen wheels tested")
    print(f"{len(FROZEN)} frozen artifact(s), {3*len(FROZEN)} refusal checks PASS")

if __name__=="__main__":
    main()
