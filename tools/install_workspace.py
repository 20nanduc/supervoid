"""Install a pinned Supervoid review candidate in a new Python 3.12 environment.

No network resolution, activation, in-place upgrade or deletion of user paths.
"""
import argparse
from email.parser import BytesHeaderParser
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
VERSION = "0.2.1rc17"
INTERNAL = {"supervoid","supervoid_engine","supervoid_engine_ske","supervoid_engine_adv_001",
            "supervoid_engine_integration","supervoid_engine_admission","supervoid_engine_offline",
            "supervoid_engine_dev","supervoid_application"}
EXTERNAL = set(("annotated_doc annotated_types anyio certifi cffi cryptography fastapi h11 httpcore "
                "httpx idna pycparser pydantic pydantic_core pyjwt starlette typing_inspection "
                "typing_extensions uvicorn click").split())
# Optional, separate offline supply for the passive reference adapter.
# Never include the developer's own application or environment in this inventory.
LANGGRAPH = set(("charset_normalizer distro httpcore2 httpx2 jsonpatch jsonpointer langchain_core "
                 "langchain_protocol langgraph langgraph_checkpoint langgraph_prebuilt langgraph_sdk "
                 "langsmith meteorjson ormsgpack packaging pyyaml requests requests_toolbelt sniffio "
                 "tenacity truststore urllib3 uuid_utils websockets xxhash zstandard").split())
if os.name=="nt":
    EXTERNAL.add("colorama")
REQUIRED = {"langgraph":"1.3.0","langchain_core":"1.9.5",
            "supervoid":VERSION,"supervoid_application":"0.1.0.dev18","supervoid_engine":"1.0.0",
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


def compare_application(folder, supplies, *, graph):
    """Read metadata only. Never run the application's interpreter or import its packages."""
    folder = folder.absolute()
    require(plain(folder) and folder.is_dir(),"missing-application-environment")
    cfg = {}
    for line in read(folder/"pyvenv.cfg").decode("utf-8").splitlines():
        key,sep,value = line.partition("=")
        key = key.strip().lower()
        if key in ("version","include-system-site-packages","implementation"):
            require(sep and key not in cfg,"ambiguous-application-config")
            cfg[key] = value.strip().lower()
    require(re.fullmatch(r"3\.12\.\d+",cfg.get("version",""))
            and cfg.get("implementation","cpython")=="cpython","application-python-312-required")
    require(cfg.get("include-system-site-packages")=="false","shared-application-packages")
    site = folder/("Lib/site-packages" if os.name=="nt" else "lib/python3.12/site-packages")
    require(plain(site) and site.is_dir(),"missing-application-site")
    pins = {}
    for _,files in supplies:
        for filename in files:
            name,version = filename.split("-")[:2]
            pins[name.lower()] = version
    observed = set()
    for path in site.iterdir():
        # Reject unsupported import redirection rather than pretending the
        # visible dist-info files are an inventory of the active environment.
        lower = path.name.lower()
        require(not lower.endswith((".pth",".egg-link",".egg-info",".egg")),"unsupported-application-layout")
        if not lower.endswith(".dist-info"):
            continue
        metadata = BytesHeaderParser().parsebytes(read(path/"METADATA"))
        require(len(metadata.get_all("Name",[]))==len(metadata.get_all("Version",[]))==1,
                "ambiguous-application-metadata")
        require(type(metadata["Name"]) is str and type(metadata["Version"]) is str,
                "invalid-application-metadata")
        name = re.sub(r"[-_.]+","_",metadata["Name"].lower())
        version = metadata["Version"]
        require(re.fullmatch(r"[a-z0-9]+(?:_[a-z0-9]+)*",name) and
                lower==f"{name}-{version.lower()}.dist-info","invalid-application-metadata")
        require(name not in observed,"duplicate-application-distribution")
        observed.add(name)
        if name in pins:
            require(version==pins[name],"application-conflict-"+name)
    if graph:
        for name in ("langgraph","langchain_core"):
            require(name in observed,"application-missing-"+name)
    return dict(shared_versions_checked=len(observed.intersection(pins)),
                outside_inventory=len(observed.difference(pins)),application_imported=False,
                application_compatibility_verified=False)


def prepare(root, expected, dependencies, dependency_pin, *, graph_dependencies=None, graph_pin=None,
            application_environment=None):
    require(sys.version_info[:2]==(3,12) and sys.implementation.name=="cpython","cpython-312-required")
    require(sys.flags.isolated and sys.dont_write_bytecode,"use-python-I-B")
    require((graph_dependencies is None)==(graph_pin is None),"langgraph-directory-and-pin-required")
    internal = verify(root,expected)
    dependencies = dependencies.absolute()
    external = inventory(dependencies,EXTERNAL)
    require(supply_pin(external)==dependency_pin,"dependency-digest-mismatch")
    supplies = [(root/"wheelhouse",internal),(dependencies,external)]
    state = dict(version=VERSION,dependency_sha256=dependency_pin,langgraph_sha256=graph_pin,
                 candidate_sha256=expected,execution_authorized=False,security_verdict=None,
                 application_metadata=None)
    if graph_dependencies is not None:
        graph_dependencies = graph_dependencies.absolute()
        graph = inventory(graph_dependencies,LANGGRAPH)
        require(supply_pin(graph)==graph_pin,"langgraph-digest-mismatch")
        supplies.append((graph_dependencies,graph))
    if application_environment is not None:
        state["application_metadata"] = compare_application(application_environment,supplies,
                                                           graph=graph_dependencies is not None)
    return supplies,state


def install(root, expected, dependencies, dependency_pin, output, *, graph_dependencies=None, graph_pin=None,
            application_environment=None):
    output = output.absolute()
    dependencies = dependencies.absolute()
    require(plain(output) and not output.exists() and output.parent.is_dir()
            and ".." not in output.parts and os.pathsep not in str(output)
            and not any((p/"pyvenv.cfg").exists() or (p/".git").exists() for p in output.parents)
            and not output.resolve().is_relative_to(root.resolve())
            and not output.resolve().is_relative_to(dependencies.resolve())
            and all(p is None or not output.resolve().is_relative_to(p.resolve())
                    for p in (graph_dependencies,application_environment)),"choose-new-environment")
    supplies,receipt = prepare(root,expected,dependencies,dependency_pin,graph_dependencies=graph_dependencies,
                               graph_pin=graph_pin,application_environment=application_environment)
    with TemporaryDirectory(prefix="supervoid-verified-") as temporary:
        stage = Path(temporary)
        lines = []
        for folder,files in supplies:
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
        extra = ["--langgraph"] if graph_dependencies is not None else []
        status = json.loads(run("-m","supervoid.workspace","workspace","doctor",*extra))
        require(status["version"]==VERSION and status["execution_authorized"] is False
                and status["actual_target_qualified"] is False and status["security_verdict"] is None
                and status["langgraph_import_checked"]==bool(extra),"doctor-refused")
        return dict(status,installation=receipt)


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False,description=__doc__)
    sub = parser.add_subparsers(dest="action",required=True)
    sub.add_parser("requirements",allow_abbrev=False,
                   help="List the base and optional offline wheel inventories for this platform")
    scan = sub.add_parser("inventory",allow_abbrev=False,help="Inspect a separately approved dependency set")
    scan.add_argument("--dependencies",required=True,type=Path)
    scan.add_argument("--langgraph",action="store_true",help="Inventory the separate LangGraph wheel set")
    check = sub.add_parser("verify",allow_abbrev=False)
    check.add_argument("--sha256",required=True)
    for action in ("check","install"):
        cmd = sub.add_parser(action,allow_abbrev=False)
        cmd.add_argument("--sha256",required=True)
        cmd.add_argument("--dependencies",required=True,type=Path)
        cmd.add_argument("--dependency-sha256",required=True)
        cmd.add_argument("--langgraph-dependencies",type=Path)
        cmd.add_argument("--langgraph-sha256")
        cmd.add_argument("--application-environment",type=Path,help="Read-only CPython 3.12 venv metadata")
        if action=="install":
            cmd.add_argument("--environment",required=True,type=Path)
    args = parser.parse_args()
    try:
        if args.action=="requirements":
            def requested(names):
                return [name+("=="+REQUIRED[name] if name in REQUIRED else "") for name in sorted(names)]
            print(json.dumps(dict(candidate=VERSION,python="CPython 3.12",platform=sys.platform,
                                  base=requested(EXTERNAL),langgraph=requested(LANGGRAPH)),indent=2))
        elif args.action=="inventory":
            files = inventory(args.dependencies.absolute(),LANGGRAPH if args.langgraph else EXTERNAL)
            print(json.dumps(dict(files=files,sha256=supply_pin(files)),indent=2))
        elif args.action=="verify":
            verify(ROOT,args.sha256)
            print("Candidate files match the supplied digest.")
        else:
            pins = (ROOT,args.sha256,args.dependencies,args.dependency_sha256)
            options = dict(graph_dependencies=args.langgraph_dependencies,graph_pin=args.langgraph_sha256,
                           application_environment=args.application_environment)
            if args.action=="check":
                _,state = prepare(*pins,**options)
            else:
                state = install(*pins,args.environment,**options)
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
