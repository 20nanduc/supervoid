"""Local report access, without executing unknown applications."""
import argparse
import json
from .journal import Journal

def main(argv=None):
    parser=argparse.ArgumentParser(prog="supervoid-engine")
    parser.add_argument("--journal",default=".supervoid-engine/events.sqlite")
    sub=parser.add_subparsers(dest="action",required=True)
    sub.add_parser("runs")
    verify=sub.add_parser("verify")
    verify.add_argument("run_id")
    report=sub.add_parser("report")
    report.add_argument("run_id")
    events=sub.add_parser("events")
    events.add_argument("run_id")
    events.add_argument("--after",type=int,default=0)
    args=parser.parse_args(argv)
    journal=Journal(args.journal)
    if args.action=="runs":
        data=journal.runs()
    elif args.action=="verify":
        data={"run_id":args.run_id,"integrity":journal.integrity(args.run_id)}
    elif args.action=="events":
        data=journal.events(args.run_id,args.after)
    else:
        data=journal.report(args.run_id)
        if data is None:
            parser.error("No finalized report for run")
    print(json.dumps(data,indent=2))
    return 0

if __name__=="__main__":
    raise SystemExit(main())
