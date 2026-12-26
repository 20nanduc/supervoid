"""Build generated assets and a Docker context from canonical sources. No services started."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys

FRONT=("src","public","tests",".supervoid-contracts","index.html","package.json","package-lock.json","tsconfig.app.json","tsconfig.node.json","tsconfig.json","vite.config.ts","components.json","eslint.config.js")
BACK=("src","tests","docs","contracts","migrations","pyproject.toml","README.md")
PLATFORM=("Dockerfile",".dockerignore","requirements.txt","asset_loader.py","container_app.py","catalog_manifest.py","objective_catalog.json","provision.py","database.py","test_container.py","local_auth.py","auth_admin.py","test_auth_transport.py","test_instance_host.py","compose.yaml","empty.env")
ROOT=Path(__file__).absolute().parent.parent
from importlib.util import spec_from_file_location,module_from_spec
profile_spec=spec_from_file_location("foundation_build_profile",ROOT/"packages/supervoid-dev/src/supervoid_engine_dev/build_profile.py")
profile=module_from_spec(profile_spec);profile_spec.loader.exec_module(profile)
TESTS=profile.FRONTEND_TEST_FILES
def need(ok,label):
    if not ok: raise RuntimeError(label)
def check_profile_sources(front,back):
    need(set(back)==set(profile.BACKEND_FILES),"backend source inventory")
    need({n for n in front if n.startswith("tests/") and n.endswith(".test.mjs")}==
         {"tests/"+n for n in TESTS},"frontend test inventory")
def check(p):
    for q in (*p.parents,p):
        if q.exists() or q.is_symlink():
            s=q.lstat()
            need(not stat.S_ISLNK(s.st_mode) and not getattr(s,"st_file_attributes",0)&0x400, f"linked path: {q}")
def tree(base,items):
    result={}
    for name in items:
        p=base/name
        check(p)
        need(p.exists(),f"missing {p}")
        for f in ([p] if p.is_file() else p.rglob("*")):
            check(f)
            if f.is_file():
                need(f.suffix not in (".pyc",".pem",".key",".pfx",".p12",".secret") and not f.name.startswith(".env"),f"excluded file: {f}")
                result[f.relative_to(base).as_posix()]=hashlib.sha256(f.read_bytes()).hexdigest()
    return result
def copy(base,dest,items):
    expected=tree(base,items)
    for n in expected:
        target=dest/n
        target.parent.mkdir(parents=True,exist_ok=True)
        with target.open("xb") as f: f.write((base/n).read_bytes())
    need(tree(dest,items)==expected,"copy integrity")
    return expected
def cmd(args,cwd,env):
    subprocess.run([str(x) for x in args],cwd=cwd,env=env,check=True)
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--wheels",type=Path,required=True,help="external output of build_wheels.py")
    p.add_argument("--node",type=Path,required=True)
    p.add_argument("--npm-cli",type=Path,required=True)
    a=p.parse_args()
    need(sys.flags.isolated and sys.dont_write_bytecode,"use -I -B")
    out=a.output.absolute()
    check(ROOT); check(out);check(a.node);check(a.npm_cli)
    need(not out.exists() and not out.is_relative_to(ROOT) and not ROOT.is_relative_to(out),"output must be new and outside source")
    need(subprocess.check_output([str(a.node),"--version"],text=True).strip()=="v22.22.0","Node 22.22.0 required for candidate")
    f=ROOT/"supervoid-frontend"; b=ROOT/"supervoid-backend"; c=ROOT/"supervoid-platform"
    out.mkdir(parents=True)
    front=out/"frontend"; context=out/"context"
    fs=copy(f,front,FRONT); bs=copy(b,context/"backend",BACK); cs=copy(c,context,PLATFORM)
    # The standalone platform uses environment placeholders. The portable
    # companion requires its own canonical template before instance substitution.
    template=ROOT/"packages/supervoid-dev/src/supervoid_engine_dev/compose.yaml"
    check(template)
    runtime_cs=dict(cs)
    (context/"compose.yaml").write_bytes(template.read_bytes())
    runtime_cs["compose.yaml"]=hashlib.sha256(template.read_bytes()).hexdigest()
    check_profile_sources(fs,bs)
    wheel_root=a.wheels.absolute();check(wheel_root)
    from importlib.util import spec_from_file_location,module_from_spec
    spec=spec_from_file_location("atlas_build_wheels",ROOT/"tools/build_wheels.py")
    mod=module_from_spec(spec);spec.loader.exec_module(mod);PINS=mod.PINS
    from importlib.metadata import version
    need(all(version(name)==expected for name,expected in PINS.items()),"installed wheel versions")
    from supervoid_engine_dev import build_profile as installed_profile
    need(all(getattr(installed_profile,name)==getattr(profile,name) for name in
             ("PROFILE_ID","BACKEND_TEST_COUNT","FRONTEND_TEST_COUNT","BACKEND_FILES","FRONTEND_TEST_FILES")),
         "installed build profile mismatch")
    names=("supervoid-engine","supervoid-engine-ske","supervoid-engine-adv-001","supervoid-engine-offline")
    inventory=json.loads((wheel_root/"wheel-inventory.json").read_bytes())
    wheels={}
    lock=[]
    for name in names:
        filename=name.replace("-","_")+"-"+PINS[name]+"-py3-none-any.whl"
        src=wheel_root/"wheelhouse"/filename;check(src)
        data=src.read_bytes();pin=hashlib.sha256(data).hexdigest()
        need(inventory.get(filename)==pin,"wheel hash mismatch")
        if name in mod.FROZEN:
            need(pin==mod.FROZEN[name],"approved frozen wheel digest: "+filename)
        dest=context/"wheelhouse"/filename;dest.parent.mkdir(exist_ok=True)
        with dest.open("xb") as fh:fh.write(data)
        wheels["wheelhouse/"+filename]=pin
        lock.append(f"{name}=={PINS[name]} --hash=sha256:{pin}")
    lock=("\n".join(lock)+"\n").encode()
    need(lock==(wheel_root/"offline-requirements.txt").read_bytes(),"wheel lock mismatch")
    (context/"offline-requirements.txt").write_bytes(lock)
    wheels["offline-requirements.txt"]=hashlib.sha256(lock).hexdigest()
    env=os.environ.copy()
    for n in ("NODE_OPTIONS","NODE_PATH","PYTHONPATH","PYTHONHOME"): env.pop(n,None)
    backend_test = (
        "import sys, unittest; "
        "from pathlib import Path; "
        "root=Path(sys.argv[1]); "
        "sys.path.insert(0,str(root/'src')); "
        "r=unittest.TextTestRunner().run("
        "unittest.defaultTestLoader.discover(str(root/'tests'))); "
        "sys.exit(0 if r.wasSuccessful() and "
        "r.testsRun=="+str(profile.BACKEND_TEST_COUNT)+" and not r.skipped else 2)"
    )
    cmd([sys.executable,"-I","-B","-c",backend_test,context/"backend"],out,env)
    print(f"CANONICAL BACKEND REGRESSION: {profile.BACKEND_TEST_COUNT}/{profile.BACKEND_TEST_COUNT} PASS",flush=True)
    fixture=out/"synthetic-api-responses.json"
    cmd([sys.executable,"-I","-B",ROOT/"tools/capture_synthetic_fixture.py","--backend",context/"backend","--out",fixture],out,env)
    env["ATLAS_PORTAL_FIXTURE_PATH"]=str(fixture)
    cmd([a.node,a.npm_cli,"ci","--no-audit","--no-fund"],front,env)
    result=subprocess.run([str(a.node),"--experimental-strip-types","--test","--test-reporter=tap",*(str(front/"tests"/n) for n in TESTS)],cwd=front,env=env,check=False,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,encoding="utf-8",errors="replace")
    print(result.stdout,flush=True)
    need(result.returncode==0 and all(re.search(r"(?m)^# "+k+" "+str(v)+r"$",result.stdout) for k,v in {"tests":profile.FRONTEND_TEST_COUNT,"pass":profile.FRONTEND_TEST_COUNT,"fail":0,"skipped":0,"cancelled":0,"todo":0}.items()),"frontend tests")
    cmd([a.node,front/"node_modules/typescript/bin/tsc","-b"],front,env)
    cmd([a.node,front/"node_modules/vite/bin/vite.js","build"],front,env)
    sys.path.insert(0,str(context))
    from asset_loader import load_assets
    assets,pins=load_assets(front/"dist")
    for n,data in assets.items():
        dest=context/"dist"/n
        dest.parent.mkdir(parents=True,exist_ok=True)
        with dest.open("xb") as fh: fh.write(data)
    (context/"assets.json").write_text(json.dumps(pins,sort_keys=True,indent=2),encoding="utf-8")
    for base,items,expected in ((f,FRONT,fs),(b,BACK,bs),(c,PLATFORM,cs),(front,FRONT,fs),(context/"backend",BACK,bs),(context,PLATFORM,runtime_cs)):
        need(tree(base,items)==expected,"source drift")
    need(all(hashlib.sha256((context/n).read_bytes()).hexdigest()==h for n,h in wheels.items()),"wheel drift")
    (out/"build-receipt.json").write_text(json.dumps({"build_profile":profile.PROFILE_ID,"backend_tests":profile.BACKEND_TEST_COUNT,"frontend_test_files":list(TESTS),"frontend_tests":profile.FRONTEND_TEST_COUNT,"host_gate_mode":"loopback-instance-v1","backend_sources":len(bs),"frontend":fs,"backend":bs,"platform":runtime_cs,"wheels":wheels,"assets":pins,"execution_authorized":False},sort_keys=True,indent=2),encoding="utf-8")
    print(f"PRODUCT INTEGRATION BUILD CONTEXT PASS; {profile.FRONTEND_TEST_COUNT} FRONTEND TESTS; NO SERVICE START")
if __name__=="__main__":
    try:main()
    except Exception as e:print("BUILD REFUSED:",type(e).__name__,str(e) if isinstance(e,RuntimeError) else "",file=sys.stderr);sys.exit(2)
