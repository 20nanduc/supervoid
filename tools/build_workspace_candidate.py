"""Maintainer-only builder for the installable local I01 workspace. No publishing."""
import argparse
from email import message_from_bytes
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
VERSION = "0.2.1rc21"
APP = "supervoid_application-0.1.0.dev18-py3-none-any.whl"
APP_PIN = "45a1f5a31fc65d9f87089d2313892a7a33b01776d17fd0cb1f30ad6d63bcda29"
INVENTORY = "7ad579d969f7452f145f214462d569b89a8a6acd71f1cf255bca149ebca8e920"
WRAPPER = f"supervoid-{VERSION}-py3-none-any.whl"
DIST = f"supervoid-{VERSION}.dist-info"
DEPS = {"fastapi":"0.141.1","uvicorn":"0.52.1","pyjwt":"2.13.0","cryptography":"50.0.0",
        "httpx":"0.28.1","pydantic":"2.13.4","starlette":"1.6.0"}
# Include only the single-user development composition. No DB exports, private
# projects, host auth configuration, application connectors or arbitrary test tree.
FILES = {
    "tools": "review_workspace.py review_store.py review_evidence.py named_review.py",
    "examples/native_review_lab": "assess.py presentation.py review_app.py worker.py worker_limits.py",
    "supervoid-backend/tests": "fixture_assessments.py fixture_repository.py fixture_portal.py fixture_reports.py",
    "supervoid-backend/src/supervoid_engine_backend": (
        "__init__.py api.py assessment_api_candidate.py assessment_postgres_candidate.py assessments.py "
        "auth.py body_guard.py objective_catalog_candidate.py objective_catalog_loader_candidate.py "
        "objective_wheel_reader_candidate.py portal.py portal_api.py portal_catalogue.py portal_models.py "
        "projects.py reports.py"),
    "supervoid-platform": "asset_loader.py catalog_manifest.py container_app.py local_auth.py objective_catalog.json",
}


def require(ok):
    if not ok:
        raise ValueError("unexpected build inputs")


def digest(raw):
    return sha256(raw).hexdigest()


def document(data):
    return json.dumps(data,sort_keys=True,indent=2).encode("ascii")+b"\n"


def read(path, pin=None):
    require(path.is_file() and all(not f.is_symlink() and not f.is_junction() for f in (path,*path.parents)))
    raw = path.read_bytes()
    require(pin is None or digest(raw)==pin)
    return raw


def internal_wheels():
    inventory = json.loads(read(ROOT/"release/wheel-inventory.json",INVENTORY))
    require(len(inventory)==8)
    wheels = {name:read(ROOT/"release/wheelhouse"/name,pin) for name,pin in inventory.items()}
    del wheels["supervoid-0.2.1rc2-py3-none-any.whl"]
    wheels[APP] = read(ROOT/"packages/supervoid-application/dev-wheelhouse"/APP,APP_PIN)
    return wheels


def frontend(source):
    """Use the installed locked frontend toolchain. Never take a prior dist as input."""
    modules = source/"node_modules"
    require(modules.is_dir() and not any(source.glob(".env*"))
            and not any(key.upper().startswith("VITE_") for key in os.environ))
    lock = json.loads(read(source/"package-lock.json"))
    for part in ("vite","react","react-dom","typescript","@vitejs/plugin-react","@tailwindcss/vite"):
        meta = json.loads((modules/part/"package.json").read_bytes())
        require(meta["version"]==lock["packages"]["node_modules/"+part]["version"])
    # Typecheck the shipped source. Build into a new directory, excluding
    # arbitrary public files and the old development icon.
    subprocess.run(["node","node_modules/typescript/bin/tsc","-b"],cwd=source,check=True)
    # The earlier companion's build profile freezes the historical test list.
    # Run the workspace-specific component check as part of this build.
    subprocess.run(["node","--test","workspace-tests/workspace-render.test.mjs"],cwd=source,check=True)
    with TemporaryDirectory(prefix="supervoid-ui-") as tmp:
        program = """import {build} from "vite"
await build({publicDir:false,build:{outDir:process.argv[1],emptyOutDir:false,
    license:{fileName:"dependencies.md"}}})"""
        subprocess.run(["node","--input-type=module","-e",program,tmp],cwd=source,check=True)
        directory = Path(tmp)
        notices = read(directory/"dependencies.md")
        require(b"react" in notices.lower())
        (directory/"dependencies.md").unlink()
        sys.path.insert(0,str(ROOT/"supervoid-platform"))
        try:
            from asset_loader import load_assets
            assets,_ = load_assets(directory)
        finally:
            sys.path.pop(0)
    require(assets["index.html"].count(b'<html lang="en">')==1)
    assets["index.html"] = assets["index.html"].replace(b'<html lang="en">',
        b'<html lang="en" data-supervoid-cli="workspace-v1">')
    require(b"supervoid assessment lab" in b"".join(v for k,v in assets.items() if k.endswith(".js")))
    files = {"supervoid/runtime/supervoid-frontend/dist/"+k:v for k,v in assets.items()}
    files["supervoid/notices/dependencies.md"] = notices
    for name in ("geist","geist-mono"):
        files["supervoid/notices/"+name+".txt"] = read(modules.resolve()/"@fontsource-variable"/name/"LICENSE")
    return files


def wrapper(wheels, assets):
    """Build a deterministic standards-based wheel. Preserve all legacy imports."""
    from wheel.wheelfile import WheelFile
    files = dict(assets)
    for name in ("cli.py","__init__.py"):
        files["supervoid/"+name] = read(ROOT/"packages/supervoid/src/supervoid"/name)
    for name in ("workspace.py","review_terminal.py","application_review.py","application_cli.py","application_issuer.py","review_plan.py","control_grant.py","native_authority.py","runtime_budget.py","host_runtime.py","application_profile.py","compatibility.py","client_advice.py","auto_connect.py","lifecycle.py","capture.py","isolation.py"):
        files["supervoid/"+name] = read(ROOT/"packages/workspace-cli"/name)
    for folder,names in FILES.items():
        for name in names.split():
            files[f"supervoid/runtime/{folder}/{name}"] = read(ROOT/folder/name)
    for name in ("I01.md","I01_EVIDENCE.md","WORKSPACE_INSTALL.md","APPLICATION_REVIEW.md"):
        files["supervoid/guides/"+name] = read(ROOT/"docs"/name)
    # The reviewed descriptor reader consumes the exact pinned objective wheel.
    objective, = {s["wheel"] for s in json.loads(files[
        "supervoid/runtime/supervoid-platform/objective_catalog.json"])["sources"]}
    files["supervoid/runtime/release/wheelhouse/"+objective] = wheels[objective]
    internal = {"supervoid":VERSION}
    locked = {name:digest(data) for name,data in files.items()}
    for payload in wheels.values():
        with ZipFile(io.BytesIO(payload)) as wheel:
            metadata, = [name for name in wheel.namelist() if name.endswith(".dist-info/METADATA")]
            meta = message_from_bytes(wheel.read(metadata))
            name = meta["Name"]
            require(name not in internal)
            internal[name] = meta["Version"]
            for path in wheel.namelist():
                if ".dist-info/" not in path:
                    require(path not in locked and path.startswith("supervoid_"))
                    locked[path] = digest(wheel.read(path))
    require(len(internal)==9)
    files["supervoid/workspace-lock.json"] = document(dict(packages=internal|DEPS,
                                                            internal=sorted(internal),files=locked))
    files[DIST+"/WHEEL"] = b"Wheel-Version: 1.0\nGenerator: supervoid\nRoot-Is-Purelib: true\nTag: py3-none-any\n"
    files[DIST+"/entry_points.txt"] = b"[console_scripts]\nsupervoid = supervoid.workspace:main\n"
    requirements = {k:v for k,v in (internal|DEPS).items() if k!="supervoid"}
    files[DIST+"/METADATA"] = ("Metadata-Version: 2.1\nName: supervoid\nVersion: "+VERSION+
        "\nSummary: Supervoid local synthetic review workspace\nRequires-Python: >=3.12,<3.13\n"+
        "".join(f"Requires-Dist: {key}=={value}\n" for key,value in sorted(requirements.items()))+"\n").encode()
    with TemporaryDirectory() as tmp:
        target = Path(tmp)/WRAPPER
        os.environ["SOURCE_DATE_EPOCH"] = "1767225600"
        with WheelFile(target,"w") as wheel:
            for name,data in sorted(files.items()):
                wheel.writestr(name,data)
        with WheelFile(target,"r") as wheel:
            require(set(wheel.namelist())==set(files)|{DIST+"/RECORD"})
            require(all(wheel.read(name)==raw for name,raw in files.items()))
        return target.read_bytes()


def build(destination):
    destination = destination.absolute()
    require(sys.version_info[:2]==(3,12) and not destination.exists() and destination.parent.is_dir()
            and not destination.resolve().is_relative_to(ROOT)
            and all(not p.is_symlink() and not p.is_junction() for p in destination.parents))
    for helper in ("tools/verify_migrated_sources.py","packages/supervoid-application/verify_wheel.py"):
        subprocess.run([sys.executable,"-I","-B",str(ROOT/helper)],check=True)
    wheels = internal_wheels()
    wheels[WRAPPER] = wrapper(wheels,frontend(ROOT/"supervoid-frontend"))
    installer = read(ROOT/"tools/install_workspace.py")
    delivery = {"wheelhouse/"+name:raw for name,raw in wheels.items()}
    delivery["install_workspace.py"] = installer
    for name in ("WORKSPACE_INSTALL.md","APPLICATION_REVIEW.md"):
        delivery[name] = read(ROOT/"docs"/name)
    inventory = document(dict(schema_version=1,profile="local-review-workspace",version=VERSION,
                              files={n:digest(raw) for n,raw in delivery.items()}))
    destination.mkdir(mode=0o700)
    (destination/"wheelhouse").mkdir()
    for name,raw in delivery.items():
        with (destination/name).open("xb") as output:
            output.write(raw)
    with (destination/"candidate.json").open("xb") as output:
        output.write(inventory)
    print("Internal candidate SHA-256",digest(inventory))
    print("Installer SHA-256",digest(installer))
    print("No third-party Python wheels, external assessment or release approval included.")


if __name__=="__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False,description=__doc__)
    parser.add_argument("--output",required=True,type=Path)
    build(parser.parse_args().output)
