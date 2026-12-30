"""Install a pinned Supervoid review candidate in a new Python 3.12 environment.

No network resolution, activation, in-place upgrade or deletion of user paths.
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import venv

ROOT = Path(__file__).resolve().parent
VERSION = "0.2.1rc10"
INTERNAL = {"supervoid","supervoid_engine","supervoid_engine_ske","supervoid_engine_adv_001",
            "supervoid_engine_integration","supervoid_engine_admission","supervoid_engine_offline",
            "supervoid_engine_dev","supervoid_application"}
EXTERNAL = set(("annotated_doc annotated_types anyio certifi cffi cryptography fastapi h11 httpcore "
                "httpx idna pycparser pydantic pydantic_core pyjwt starlette typing_inspection "
                "typing_extensions uvicorn click").split())
if os.name=="nt":
    EXTERNAL.add("colorama")
REQUIRED = {"supervoid":VERSION,"supervoid_application":"0.1.0.dev18","supervoid_engine":"1.0.0",
            "supervoid_engine_dev":"0.1.18","supervoid_engine_ske":"0.1.1",
            "supervoid_engine_adv_001":"0.1.1","supervoid_engine_integration":"0.1.2",
            "supervoid_engine_admission":"0.1.2","supervoid_engine_offline":"0.1.4",
            "fastapi":"0.141.1","uvicorn":"0.52.1","pyjwt":"2.13.0","cryptography":"50.0.0",
            "httpx":"0.28.1","pydantic":"2.13.4","starlette":"1.6.0"}


class Refused(Exception):
    pass


def require(ok,reason):
    if not ok:
        raise Refused(reason)


def plain(path):
    return all(not p.is_symlink() and not p.is_junction() for p in (path,*path.parents))


def read(path):
    require(plain(path) and path.is_file() and path.stat().st_nlink==1
            and 0<path.stat().st_size<=100*1024*1024,"invalid-input-file")
    return path.read_bytes()


def digest(raw):
    return sha256(raw).hexdigest()


def inventory(directory, allowed):
    require(plain(directory) and directory.is_dir(),"missing-wheel-directory")
    found = set()
    files = {}
    for wheel in sorted(directory.iterdir()):
        name = wheel.name
        require(re.fullmatch(r"[a-zA-Z0-9_]+-[a-zA-Z0-9.+_]+-[a-zA-Z0-9_.-]+[.]whl",name)
                and len(name)<=180 and len(name.split("-")) in (5,6),"unexpected-artifact")
        package,version = name.split("-")[:2]
        package = package.lower()
        require(package in allowed and package not in found,"duplicate-or-unexpected-package")
        require(version==REQUIRED.get(package,version),"incompatible-"+package)
        files[name] = digest(read(wheel))
        found.add(package)
    if allowed-found:
        raise Refused("missing-"+sorted(allowed-found)[0])
    return files


def supply_pin(files):
    return digest(json.dumps(files,sort_keys=True,separators=(",",":")).encode("ascii"))


def verify(root, expected):
    data = read(root/"candidate.json")
    require(digest(data)==expected,"candidate-digest-mismatch")
    require({p.name for p in root.iterdir()}==
            {"wheelhouse","candidate.json","install_workspace.py","WORKSPACE_INSTALL.md","APPLICATION_REVIEW.md"},
            "unexpected-candidate-file")
    internal = inventory(root/"wheelhouse",INTERNAL)
    files = {"wheelhouse/"+name:pin for name,pin in internal.items()}
    for name in ("install_workspace.py","WORKSPACE_INSTALL.md","APPLICATION_REVIEW.md"):
        files[name] = digest(read(root/name))
    require(json.loads(data)==dict(schema_version=1,version=VERSION,profile="local-review-workspace",
                                   files=files),"changed-candidate")
    return internal


def install(root, expected, dependencies, dependency_pin, output):
    require(sys.version_info[:2]==(3,12) and sys.implementation.name=="cpython","cpython-312-required")
    require(sys.flags.isolated and sys.dont_write_bytecode,"use-python-I-B")
    output = output.absolute()
    dependencies = dependencies.absolute()
    require(plain(output) and not output.exists() and output.parent.is_dir()
            and ".." not in output.parts and os.pathsep not in str(output)
            and not any((p/"pyvenv.cfg").exists() or (p/".git").exists() for p in output.parents)
            and not output.resolve().is_relative_to(root.resolve())
            and not output.resolve().is_relative_to(dependencies.resolve()),"choose-new-environment")
    internal = verify(root,expected)
    external = inventory(dependencies,EXTERNAL)
    require(supply_pin(external)==dependency_pin,"dependency-digest-mismatch")
    with TemporaryDirectory(prefix="supervoid-verified-") as temporary:
        stage = Path(temporary)
        lines = []
        for folder,files in ((root/"wheelhouse",internal),(dependencies,external)):
            for name,pin in files.items():
                raw = read(folder/name)
                require(digest(raw)==pin,"wheel-changed")
                (stage/name).write_bytes(raw)
                lines.append(f"./{name} --hash=sha256:{pin}\n")
        (stage/"requirements.txt").write_text("".join(lines),encoding="ascii")
        # Exclusive creation prevents adoption of an existing virtual environment.
        output.mkdir(mode=0o700)
        venv.EnvBuilder(with_pip=True,system_site_packages=False).create(output)
        exe = output/("Scripts/python.exe" if os.name=="nt" else "bin/python")
        env = {k:v for k,v in os.environ.items() if k.upper() in
               ("SYSTEMROOT","WINDIR","COMSPEC","PATHEXT","TEMP","TMP","TMPDIR","LANG","LC_ALL")}
        env.update(PATH=str(exe.parent),PIP_CONFIG_FILE=os.devnull)
        def run(*cmd):
            return subprocess.run([str(exe),"-I","-B",*cmd],cwd=stage,env=env,capture_output=True,
                                  timeout=180,check=True).stdout
        run("-m","pip","--isolated","--disable-pip-version-check","--no-cache-dir","install",
            "--no-index","--no-deps","--no-compile","--only-binary=:all:","--require-hashes",
            "-r","requirements.txt")
        run("-m","pip","--isolated","--disable-pip-version-check","check")
        status = json.loads(run("-m","supervoid.workspace","workspace","doctor"))
        require(status["version"]==VERSION and status["execution_authorized"] is False,"doctor-refused")
        return status


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False,description=__doc__)
    sub = parser.add_subparsers(dest="action",required=True)
    scan = sub.add_parser("inventory",allow_abbrev=False,help="Inspect a separately approved dependency set")
    scan.add_argument("--dependencies",required=True,type=Path)
    check = sub.add_parser("verify",allow_abbrev=False)
    check.add_argument("--sha256",required=True)
    create = sub.add_parser("install",allow_abbrev=False)
    create.add_argument("--sha256",required=True)
    create.add_argument("--dependencies",required=True,type=Path)
    create.add_argument("--dependency-sha256",required=True)
    create.add_argument("--environment",required=True,type=Path)
    args = parser.parse_args()
    try:
        if args.action=="inventory":
            files = inventory(args.dependencies.absolute(),EXTERNAL)
            print(json.dumps(dict(files=files,sha256=supply_pin(files)),indent=2))
        elif args.action=="verify":
            verify(ROOT,args.sha256)
            print("Candidate files match the supplied digest.")
        else:
            state = install(ROOT,args.sha256,args.dependencies,args.dependency_sha256,args.environment)
            print(json.dumps(state,sort_keys=True))
        return 0
    except Refused as exc:
        print(f"Refused ({exc}). Preserve any incomplete installation.",file=sys.stderr)
    except (OSError,ValueError,KeyError,RuntimeError,subprocess.SubprocessError):
        print("Installation failed. Check permissions, Python, wheel compatibility and dependencies. "
              "Preserve incomplete output and retry in a new directory.",file=sys.stderr)
    return 2


if __name__=="__main__":
    raise SystemExit(main())
