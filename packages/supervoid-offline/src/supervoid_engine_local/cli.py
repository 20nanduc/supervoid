"""Local fixture CLI; no target or worker execution."""
import argparse
import sys
from pathlib import Path
from supervoid_engine_runtime_offline import canonical
from supervoid_engine_review_offline.cli import read_file
from .store import Workspace
from .catalog import catalogue
from .demo import load_demo, review_example, EXAMPLES

def parser():
    p=argparse.ArgumentParser(prog="supervoid-offline",description=__doc__)
    from . import __version__
    p.add_argument("--version",action="version",version="%(prog)s "+__version__)
    sub=p.add_subparsers(dest="command",required=True)
    review = sub.add_parser("review-example", allow_abbrev=False,
                            help="Review one pinned historical example. Never runs an agent.")
    review.add_argument("--objective", required=True, action="append")
    review.add_argument("--example", required=True, action="append", choices=EXAMPLES)
    review.add_argument("--workspace", required=True, type=Path, action="append")
    for name in ("catalog","init","demo","projects","register","import-fixture","runs","report","explain","export","sync-fixture"):
        q=sub.add_parser(name)
        if name!="catalog":q.add_argument("--workspace",type=Path,required=True)
        if name=="register":q.add_argument("--config",type=Path,required=True)
        if name in ("import-fixture","runs","report","explain","export","sync-fixture"):q.add_argument("--project",required=True)
        if name in ("report","explain","export","sync-fixture"):q.add_argument("--run",required=True)
        if name=="sync-fixture":
            q.add_argument("--portal-project",required=True)
            q.add_argument("--portal-port",type=int,required=True,help="explicit loopback portal port")
        if name=="explain":q.add_argument("--format",choices=("markdown","json"),default="markdown")
        if name=="import-fixture":
            for arg in ("fixture","scope","report"):q.add_argument("--"+arg,type=Path,required=True)
            q.add_argument("--scope-sha256",required=True)
    return p
def dispatch(a,examples):
    cmd=a.command
    if cmd == "review-example":
        if any(len(v) != 1 for v in (a.workspace, a.objective, a.example)):
            raise ValueError("EXACTLY_ONE_SELECTION")
        return canonical(review_example(a.workspace[0], examples, a.objective[0], a.example[0]))
    if cmd=="catalog":return canonical(catalogue())
    if cmd=="init":
        Workspace.create(a.workspace)
        return canonical({"status":"created","mode":"LOCAL_FIXTURE_ONLY","execution_authorized":False})
    if cmd=="demo":return canonical(load_demo(a.workspace,examples))
    w=Workspace(a.workspace)
    if cmd=="projects":return canonical(w.projects())
    if cmd=="register":return canonical(w.register(read_file(a.config)))
    if cmd=="import-fixture":return canonical(w.import_fixture(a.project,fixture=read_file(a.fixture),
        scope=read_file(a.scope),scope_sha256=a.scope_sha256,report=read_file(a.report)))
    if cmd=="runs":return canonical(w.list_runs(a.project))
    if cmd=="report":return w.report(a.project,a.run)
    if cmd=="explain":
        from .explanation import render_markdown
        view=w.explain(a.project,a.run)
        return canonical(view) if a.format=="json" else render_markdown(view).encode("utf-8")
    if cmd=="sync-fixture":
        from getpass import getpass
        from .sync import packet,sync_exchange,validate_port
        if not sys.stdin.isatty() or not sys.stderr.isatty():raise ValueError("INTERACTIVE_REQUIRED")
        validate_port(a.portal_port)
        raw=packet(w,a.project,a.run,a.portal_project)
        token=getpass("Portal enrollment token (not echoed): ")
        return canonical(sync_exchange(raw,token,portal_port=a.portal_port))
    if cmd=="export":return w.export_envelope(a.project,a.run)
    raise ValueError("COMMAND")

def main(argv=None):
    a=parser().parse_args(argv)
    try:
        result=dispatch(a,Path(__file__).with_name("examples"))
        sys.stdout.buffer.write(result)
        if a.command not in ("report","export","explain"):
            sys.stdout.buffer.write(b"\n")
        return 0
    except Exception:
        print("REFUSED: offline operation failed; verify inputs and workspace; preserve state",file=sys.stderr)
        return 2

if __name__=="__main__":
    raise SystemExit(main())
