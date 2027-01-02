"""Installed workspace entry point for the single synthetic review candidate."""
from hashlib import sha256
from importlib.metadata import distributions
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
STACK = ROOT / "runtime"
HELP = """Supervoid local workspace · I01 development candidate

First time here? Open a private terminal in a new working folder.
  1. Check the installation with supervoid workspace doctor
  2. Start the portal with supervoid workspace init "review portal" --application-records
  3. Enter open and login at the launcher. Choose a project and open Assessments.
  4. Save a draft and copy its Agent integration command into a second terminal.
For an existing portal use resume with its original directory.

  supervoid workspace doctor [--langgraph] [--format {auto,text,json}]
  supervoid workspace init DIRECTORY [--application-records]
  supervoid workspace resume DIRECTORY [--evidence-policy POLICY]
  supervoid workspace backup DIRECTORY --destination SNAPSHOT
  supervoid workspace restore SNAPSHOT --destination DIRECTORY
  supervoid workspace enable-evidence DIRECTORY --destination SNAPSHOT
  supervoid workspace enable-application DIRECTORY --destination SNAPSHOT
  supervoid workspace resume DIRECTORY --application-policy POLICY --policy-sha256 DIGEST
  supervoid workspace disposable
  supervoid assessment preflight --help
  supervoid assessment application {review,connect,inventory,requirements,prepare-policy,policy-digest,plan,start,bind,control-message,reserve-control,run,status,cancel,normalize,issuer,collect,show,sync,recover-report} --help
  supervoid assessment lab {connect,plan,run,status,cancel,recover,show,sync} --help
  supervoid assessment evidence {pins,register,ingest,show,sync} --help

Workspace init and resume start the local portal in a private terminal.
Use login, open, policy (v5 or v6) or stop at the prompt. Application reviews consume independent
test records. The review command never starts the application.
Existing companion and offline commands are available with supervoid --help.
"""


class Refusal(Exception):
    pass


def require(condition, reason):
    if not condition:
        raise Refusal(reason)


def digest(path):
    require(path.is_file() and not path.is_symlink() and not path.is_junction()
            and path.stat().st_nlink==1, "missing-or-linked-file")
    return sha256(path.read_bytes()).hexdigest()


def doctor(*, langgraph=False):
    """Detect mixed installations before importing the workspace or application."""
    require(sys.version_info[:2]==(3,12) and sys.prefix!=sys.base_prefix, "dedicated-python-312-venv-required")
    inventory = ROOT/"workspace-lock.json"
    require(not inventory.is_symlink() and inventory.stat().st_nlink==1, "invalid-lock")
    lock = json.loads(inventory.read_bytes())
    expected = dict(lock["packages"])
    if langgraph:
        expected.update({"langgraph":"1.3.0","langchain-core":"1.9.5"})
    found = {name:[] for name in expected}
    for dist in distributions():
        name = re.sub("[-_.]+","-",dist.name.lower())
        if name in found:
            found[name].append(dist)
    for name, pin in expected.items():
        require(len(found[name])==1 and found[name][0].version==pin, "missing-or-mixed-"+name)
    base = ROOT.parent
    require(base.is_relative_to(Path(sys.prefix).resolve()), "foreign-workspace")
    for name in expected:
        require(found[name][0].locate_file("").resolve()==base, "foreign-"+name)
    payload = lock["files"]
    # The inventory is embedded in the independently pinned wheel. It detects
    # post-install drift but is not a substitute for authenticating that wheel.
    actual = set()
    for folder in {part.split("/")[0] for part in payload}:
        root = base / folder
        require(root.is_dir() and not root.is_symlink() and not root.is_junction(), "invalid-package-root")
        for path in root.rglob("*"):
            rel = path.relative_to(base)
            require(not path.is_symlink() and not path.is_junction(), "linked-package-file")
            if path.is_dir() or ("__pycache__" in rel.parts and path.suffix==".pyc"):
                continue
            if path==ROOT/"workspace-lock.json":
                continue
            actual.add(rel.as_posix())
    require(actual==set(payload), "package-inventory-mismatch")
    for name, pin in payload.items():
        require(digest(base/name)==pin, "package-digest-mismatch")
    if langgraph:
        # Check imports from this fresh SDK environment only. No graph or
        # application object is created and no observation is started.
        from langchain_core.callbacks import BaseCallbackHandler
        from langchain_core.messages import HumanMessage
        from langgraph.graph import StateGraph
        from supervoid_engine.integrations.langgraph import RuntimeObserver
        from .capture import capture
        require(issubclass(RuntimeObserver,BaseCallbackHandler) and callable(capture)
                and isinstance(HumanMessage,type) and isinstance(StateGraph,type),"langgraph-adapter-unavailable")
    return dict(schema_version=1,version=expected["supervoid"],profile="local-review-workspace",
                langgraph_import_checked=langgraph,
                packages=expected,verified_files=len(payload),objective="AE-OBJ-001",revision="v1",
                application_review="independent-receipts-only",
                execution_authorized=False,actual_target_qualified=False,security_verdict=None)


def installed(args):
    if args[1:] in ([],["--help"],["-h"]):
        print(HELP)
        return 0
    if args[:2]==["workspace","doctor"]:
        import argparse
        parser=argparse.ArgumentParser(prog="supervoid workspace doctor",allow_abbrev=False,
            description="Verify installed packages and portal assets without starting your agent.")
        parser.add_argument("--langgraph",action="store_true",help="Check optional LangGraph imports too")
        parser.add_argument("--format",choices=("auto","text","json"),default="auto",
                            help="Readable in a terminal, JSON when piped")
        options=parser.parse_args(args[2:])
        state = doctor(langgraph=options.langgraph)
        # Verify native modules and the packaged portal assets without starting
        # a listener, creating a directory or invoking any workflow.
        import fastapi, uvicorn, jwt, httpx, cryptography
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        from supervoid_application.portal_preflight import CARD, _digest
        sys.path[:0] = [str(STACK/"supervoid-backend/src"),str(STACK/"supervoid-platform")]
        from asset_loader import load_assets
        from catalog_manifest import load_runtime_catalog
        load_assets(STACK/"supervoid-frontend/dist")
        catalog = load_runtime_catalog(STACK/"supervoid-platform/objective_catalog.json",
                                       STACK/"release/wheelhouse")
        require(_digest(catalog.get("AE-OBJ-001","v1"))==CARD, "objective-drift")
        if options.format=="text" or (options.format=="auto" and sys.stdout.isatty()):
            print(f"Supervoid {state['version']} | Local workspace")
            print(f"Installation verified   {state['verified_files']} files")
            print("Objective               I01 / AE-OBJ-001 v1 | Review status authorization")
            print("LangGraph imports       "+("checked" if options.langgraph else "unchecked (optional)"))
            print("Application execution   not authorized. No security verdict.")
            print('New portal       supervoid workspace init "review portal" --application-records')
            print('Existing portal  supervoid workspace resume "review portal"')
            print('Use your own private portal directory. For package details add --format json.')
        else:
            print(json.dumps(state,sort_keys=True))
        return 0
    doctor()
    if args[0]=="workspace":
        actions = ("init","resume","backup","restore","enable-evidence","enable-application","disposable")
        require(args[1] in actions, "unknown-workspace-command")
        flag = "--confirm-disposable" if args[1]=="disposable" else "--"+args[1]
        script, params = "review_workspace.py", [flag,*args[2:]]
    else:
        require(args[0]=="assessment", "unknown-command")
        if args[1]=="preflight":
            from supervoid_application.preflight import main
            return main(args[2:])
        if args[1]=="application":
            from .application_cli import main
            return main(args[2:])
        if args[1]=="evidence":
            from supervoid_application.evidence_cli import main
            return main(args[2:])
        require(args[1]=="lab", "unknown-assessment-command")
        script, params = "named_review.py", args[2:]
    target = STACK/"tools"/script
    sys.argv = [str(target),*params]
    runpy.run_path(str(target),run_name="__main__")
    return 0


def main():
    args = sys.argv[1:]
    if not args:
        print(HELP)
        return 0
    if args[:1] not in (["workspace"],["assessment"]):
        if args in (["-h"],["--help"]):
            print(HELP)
        from .cli import main as legacy
        return legacy(args)
    # Never put a developer's working directory on the workspace import path.
    cmd = [sys.executable,"-I","-B","-m","supervoid.workspace",*args]
    if os.name=="posix":
        os.execv(sys.executable,cmd)
    return subprocess.call(cmd)


if __name__=="__main__":
    try:
        sys.exit(installed(sys.argv[1:]))
    except Refusal as exc:
        print("Workspace refused ("+str(exc)+"). Check the candidate and environment.",file=sys.stderr)
        sys.exit(2)
    except (OSError,ImportError,TypeError,ValueError,KeyError,AttributeError,IndexError,RuntimeError):
        print("Workspace unavailable. Verify dependencies and installed files.",file=sys.stderr)
        sys.exit(2)
