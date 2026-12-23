"""Submit an explicitly selected synthetic reference report to a local portal.
Requires a short-lived human developer bearer token. Never executes the agent.
"""
import argparse
from getpass import getpass
from hashlib import sha256
from http.client import HTTPConnection
import json
from pathlib import Path
import re
import sys
from uuid import UUID

LIMIT=1024*1024
def uuid4(value):
    try:
        u=UUID(value)
        if u.version!=4 or str(u)!=value: raise ValueError()
    except (ValueError,TypeError,AttributeError): raise argparse.ArgumentTypeError("canonical UUID4 required")
    return value

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--report",required=True,type=Path)
    p.add_argument("--project",required=True,type=uuid4)
    p.add_argument("--port",required=True,type=int)
    a=p.parse_args()
    if not 1024<=a.port<=65535: p.error("invalid local port")
    if not sys.stdin.isatty() or not sys.stderr.isatty(): p.error("interactive terminal required")
    try:
        with a.report.open("rb") as f: raw=f.read(LIMIT+1)
        if not 0<len(raw)<=LIMIT: raise ValueError()
        report=json.loads(raw)
        if (type(report) is not dict or report.get("schema_version")!=2 or
            report.get("identity",{}).get("application_id")!="review-reference-lab"):
            raise ValueError()
        uuid4(report["run_id"])
        token=getpass("Portal developer bearer token (not echoed): ")
        if not 1<=len(token)<=8192 or not re.fullmatch(r"[A-Za-z0-9._~-]+",token): raise ValueError()
        conn=HTTPConnection("127.0.0.1",a.port,timeout=15)
        try:
            conn.request("POST","/api/v1/projects/"+a.project+"/runner-reports",body=raw,
                headers={"Authorization":"Bearer "+token,"Content-Type":"application/json"})
            res=conn.getresponse()
            body=res.read(65537)
            if res.status not in (200,201) or len(body)>65536: raise ValueError()
            receipt=json.loads(body)
            if (receipt.get("project_id")!=a.project or receipt.get("run_id")!=report["run_id"] or
                receipt.get("report_sha256")!=sha256(raw).hexdigest() or
                receipt.get("provenance")!="owner-submitted-unverified-reference" or
                receipt.get("actual_security_verdict") is not None or receipt.get("execution_authorized") is not False):
                raise ValueError()
        finally: conn.close()
        print(json.dumps(receipt,indent=2))
        return 0
    except (OSError,ValueError,TypeError,AttributeError,KeyError, argparse.ArgumentTypeError):
        print("Submission refused or receipt could not be verified. Preserve the report and check portal history before retrying.",file=sys.stderr)
        return 1
if __name__=="__main__": raise SystemExit(main())
