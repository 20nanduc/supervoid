"""Unified local lifecycle commands; distinct from the frozen core CLI."""
import argparse,json,sys
from pathlib import Path
from . import LocalPlatform,versions,catalogue,__version__
from .portal import show_url,open_portal
def parser():
    p=argparse.ArgumentParser(prog="supervoid-dev",description=__doc__)
    p.add_argument("--version",action="version",version="%(prog)s "+__version__)
    p.add_argument("--instance",help="explicit isolated local instance name; repeat for each lifecycle command")
    p.add_argument("--portal-port",type=int,help="loopback host port for the selected instance")
    p.add_argument("--adk",type=Path,help="optional clean source root for fixture tests")
    sub=p.add_subparsers(dest="command",required=True)
    init=sub.add_parser("init")
    source=init.add_mutually_exclusive_group(required=True)
    source.add_argument("--build-context",type=Path)
    source.add_argument("--runtime-bundle",type=Path)
    init.add_argument("--runtime-sha256")
    pack=sub.add_parser("pack-runtime",help="package a qualified generated context for local deployment")
    pack.add_argument("--build-context",type=Path,required=True)
    pack.add_argument("--output",type=Path,required=True)
    verify=sub.add_parser("verify-runtime",help="verify a runtime bundle without starting services")
    verify.add_argument("--runtime-bundle",type=Path,required=True)
    verify.add_argument("--runtime-sha256",required=True)
    for n in ("start","stop","status","login","logout","open","versions","catalog","qualify-fixtures"):
        sub.add_parser(n)
    sub.add_parser("offline",help="review historical fixtures locally (supervoid-offline)")
    a=sub.add_parser("auth").add_subparsers(dest="auth_command",required=True)
    a.add_parser("configure")
    return p
def main(argv=None):
    argv=list(sys.argv[1:] if argv is None else argv)
    if argv[:1]==["offline"]:
        from supervoid_engine_local.cli import main as offline_main
        return offline_main(argv[1:])
    a=parser().parse_args(argv)
    try:
        if a.command=="pack-runtime":
            from .runtime_bundle import package_bundle
            versions()
            pin=package_bundle(a.build_context,a.output)
            print("RUNTIME CONTEXT BUNDLE CREATED; NO SERVICE START; SHA256:",pin)
        elif a.command=="verify-runtime":
            from .runtime_bundle import open_bundle
            versions()
            with open_bundle(a.runtime_bundle,a.runtime_sha256):
                print("RUNTIME CONTEXT VERIFIED; NO SERVICE START")
        elif a.command=="init" and a.runtime_bundle is not None:
            from .runtime_bundle import open_bundle
            from .platform import need
            need(a.runtime_sha256 is not None,"runtime bundle requires independent --runtime-sha256")
            with open_bundle(a.runtime_bundle,a.runtime_sha256) as root:
                LocalPlatform(a.adk,root,instance=a.instance,portal_port=a.portal_port).init()
        elif a.command in ("versions","catalog"):
            v=versions()
            result={"packages":v,"execution_authorized":False} if a.command=="versions" else catalogue()
            print(json.dumps(result,sort_keys=True,indent=2))
        else:
            if a.command=="init" and a.runtime_sha256 is not None:
                from .platform import need
                need(False,"--runtime-sha256 only applies to --runtime-bundle")
            platform=LocalPlatform(a.adk,getattr(a,"build_context",None),instance=a.instance,portal_port=a.portal_port)
            commands={"init":platform.init,"start":platform.start,"stop":platform.stop,"status":platform.status,"login":platform.login,"logout":platform.logout,"auth":platform.configure,"qualify-fixtures":platform.qualify_fixtures}
            if a.command=="open":
                platform.status()
                open_portal(platform.port)
            else:
                commands[a.command]()
                if a.command in ("start","login","status"):
                    show_url(platform.port)
                if a.command=="status":
                    print("Configured address; see container status above.")
                if a.command=="login":
                    print("Enter the login token in the portal. Keep it private; clear the terminal/clipboard when finished.")
        return 0
    except Exception as e:
        from .platform import Refused
        print("REFUSED:",str(e) if type(e) is Refused else type(e).__name__,file=sys.stderr)
        return 2
if __name__=="__main__":raise SystemExit(main())
