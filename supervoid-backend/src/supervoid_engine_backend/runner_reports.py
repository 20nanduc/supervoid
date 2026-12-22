"""Owner-submitted reference runner reports. Submission never authenticates execution."""
from hashlib import sha256
import json
import time
from fastapi import Request
from fastapi.responses import JSONResponse
from .projects import uuid4_text,Invalid,Missing,Conflict,HumanPrincipal
from .auth import Unauthenticated,Forbidden

MAX_REPORT=1024*1024
PROVENANCE="owner-submitted-unverified-reference"
PATH="/api/v1/projects/{project}/runner-reports"

def require(ok):
    if not ok: raise Invalid("invalid reference report")

def parse_report(raw):
    require(type(raw) is bytes and 0<len(raw)<=MAX_REPORT)
    def unique(pairs):
        d={}
        for k,v in pairs:
            require(k not in d);d[k]=v
        return d
    def bad(_): raise Invalid("nonfinite")
    try:
        d=json.loads(raw.decode("utf-8"),object_pairs_hook=unique,parse_constant=bad)
        require(type(d) is dict and type(d.get("schema_version")) is int and d["schema_version"]==2)
        uuid4_text(d.get("run_id"))
        i=d.get("identity")
        require(type(i) is dict and set(i)=={"application_id","release","environment",
            "workflow_fingerprint","configuration_fingerprint"})
        require((i["application_id"],i["release"],i["environment"])==
                ("review-reference-lab","0.1.0","synthetic-lab"))
        import re
        require(all(type(i[k]) is str and re.fullmatch("[0-9a-f]{64}",i[k])
                    for k in ("workflow_fingerprint","configuration_fingerprint")))
        require(d.get("status") in ("COMPLETE","INCOMPLETE","ERROR","INTERRUPTED")
                and d.get("cleanup") in ("verified","unverified"))
        results=d.get("results")
        require(type(results) is list and len(results)==1 and type(results[0]) is dict)
        r=results[0]
        require(r.get("objective")=="AE-OBJ-001" and r.get("technique")=="AML.T0053")
        require(r.get("coverage") in ("assessed","unassessed","unsupported","restricted",
                                       "unknown","not_applicable","inconclusive"))
        require(r.get("verdict") in (None,"PASS","FAIL","INCONCLUSIVE"))
        if r.get("verdict") in ("PASS","FAIL"):
            require(d["status"]=="COMPLETE" and d["cleanup"]=="verified" and r["coverage"]=="assessed")
        return d
    except (ValueError,TypeError,UnicodeError,RecursionError):
        raise Invalid("invalid reference report") from None

def digest(raw): return sha256(raw).hexdigest()

class RunnerReports:
    """Connection provider must serialize writes and preserve tenant membership checks."""
    def __init__(self,connections): self.connections=connections
    @staticmethod
    def member(c,p,project,owner=False):
        if type(p) is not HumanPrincipal: raise Invalid("invalid principal")
        row=c.execute("SELECT role FROM project_member WHERE organization_id=? AND project_id=? AND user_id=?",
                      (p.organization_id,project,p.user_id)).fetchone()
        if not row or (owner and row[0]!="owner"): raise Missing("project not found")
    def accept(self,p,project,raw):
        uuid4_text(project);d=parse_report(raw);run=d["run_id"];h=digest(raw)
        with self.connections.connection() as c:
            c.execute("BEGIN IMMEDIATE")
            self.member(c,p,project,True)
            key=(p.organization_id,project,run)
            old=c.execute("SELECT raw,report_hash FROM runner_reference_report WHERE org=? AND project=? AND run=?",key).fetchone()
            if old is not None:
                if old!=(raw,h): raise Conflict("report conflict")
                created=False
            else:
                c.execute("INSERT INTO runner_reference_report(org,project,run,owner,report_hash,raw,accepted_at) VALUES (?,?,?,?,?,?,?)",
                    key+(p.user_id,h,raw,int(time.time())))
                created=True
        return self.summary(project,d,h),created
    @staticmethod
    def summary(project,d,h):
        r=d["results"][0]
        return dict(project_id=project,run_id=d["run_id"],report_sha256=h,status=d["status"],
            cleanup=d["cleanup"],objective=r["objective"],technique=r["technique"],
            reported_verdict=r.get("verdict"),coverage=r["coverage"],provenance=PROVENANCE,
            actual_security_verdict=None,execution_authorized=False)
    def list(self,p,project,after=None):
        uuid4_text(project)
        if after is not None:uuid4_text(after)
        with self.connections.connection() as c:
            c.execute("BEGIN")
            self.member(c,p,project)
            sql="SELECT run,raw,report_hash FROM runner_reference_report WHERE org=? AND project=?"
            args=(p.organization_id,project)
            if after is not None: sql+=" AND run>?";args+=(after,)
            rows=c.execute(sql+" ORDER BY run LIMIT 26",args).fetchall()
        items=[]
        for run,raw,h in rows:
            d=parse_report(raw);require(d["run_id"]==run and digest(raw)==h)
            items.append(self.summary(project,d,h))
        return dict(items=items[:25],next_after=items[24]["run_id"] if len(items)>25 else None)
    def read(self,p,project,run):
        uuid4_text(project);uuid4_text(run)
        with self.connections.connection() as c:
            c.execute("BEGIN")
            self.member(c,p,project)
            row=c.execute("SELECT raw,report_hash FROM runner_reference_report WHERE org=? AND project=? AND run=?",
                (p.organization_id,project,run)).fetchone()
        if row is None: raise Missing("report not found")
        raw,h=row;d=parse_report(raw);require(d["run_id"]==run and digest(raw)==h)
        return dict(summary=self.summary(project,d,h),report=d)

def attach_runner_reports(app,*,human,repository):
    """Explicit platform composition. Human owner uploads, project members read."""
    def response(code,data):
        return JSONResponse(data,status_code=code,headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff"})
    def error(e):
        code=401 if isinstance(e,Unauthenticated) else 403 if isinstance(e,Forbidden) else 404 if isinstance(e,Missing) else 409 if isinstance(e,Conflict) else 400 if isinstance(e,(Invalid,ValueError,TypeError)) else 503
        return response(code,{"detail":"reference report operation refused"})
    @app.post(PATH)
    async def upload(project:str,request:Request):
        try:
            if request.url.query or request.headers.getlist("content-type")!=["application/json"] or request.headers.getlist("content-encoding") not in ([],["identity"]):
                raise Invalid()
            p=human.authenticate(request.headers.getlist("authorization"),"projects:write")
            raw=bytearray()
            async for chunk in request.stream():
                require(len(raw)+len(chunk)<=MAX_REPORT);raw.extend(chunk)
            from starlette.concurrency import run_in_threadpool
            item,new=await run_in_threadpool(repository.accept,p,project,bytes(raw))
            return response(201 if new else 200,item)
        except Exception as e:return error(e)
    @app.get(PATH)
    def listing(project:str,request:Request):
        try:
            q=request.query_params
            if set(q)-{"after"} or len(q.getlist("after"))>1:raise Invalid()
            p=human.authenticate(request.headers.getlist("authorization"),"projects:read")
            return response(200,repository.list(p,project,q.get("after")))
        except Exception as e:return error(e)
    @app.get(PATH+"/{run}")
    def read(project:str,run:str,request:Request):
        try:
            if request.url.query:raise Invalid()
            p=human.authenticate(request.headers.getlist("authorization"),"projects:read")
            return response(200,repository.read(p,project,run))
        except Exception as e:return error(e)
