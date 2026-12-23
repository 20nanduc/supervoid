"""Opt-in local SQLite qualification intake; not the deployed PostgreSQL runtime.

The repository connection must be trusted and share the project membership schema.
No native evidence authenticity or execution authority is conferred.
"""
import secrets
from starlette.concurrency import run_in_threadpool
import time
from hmac import compare_digest
from uuid import uuid4
from fastapi import Request
from fastapi.responses import JSONResponse
from supervoid_engine_local.sync import PREFIX,MAX_PACKET,verify_packet,receipt,digest
from supervoid_engine_local.explanation import fixture_explanation,render_markdown
from supervoid_engine_runtime_offline import canonical,parse,shape,uid,sha
from .auth import Unauthenticated,Forbidden
from .projects import Missing,Conflict
from .reports import Denied

SCHEMA="""
CREATE TABLE verified_fixture_grant (
 id TEXT PRIMARY KEY, secret_hash TEXT NOT NULL, org TEXT NOT NULL,
 project TEXT NOT NULL, owner TEXT NOT NULL, local_project TEXT NOT NULL,
 run TEXT NOT NULL, packet_hash TEXT NOT NULL, expires INTEGER NOT NULL,
 revoked INTEGER NOT NULL CHECK(revoked IN (0,1)),
 FOREIGN KEY(org,project) REFERENCES project(organization_id,project_id));
CREATE TABLE verified_fixture_packet (
 org TEXT NOT NULL, project TEXT NOT NULL, run TEXT NOT NULL,
 raw BLOB NOT NULL, packet_hash TEXT NOT NULL, grant_id TEXT NOT NULL,
 accepted_at INTEGER NOT NULL, PRIMARY KEY(org,project,run),
 FOREIGN KEY(org,project) REFERENCES project(organization_id,project_id),
 FOREIGN KEY(grant_id) REFERENCES verified_fixture_grant(id));
"""

class SQLiteVerifiedSync:
    def __init__(self,projects,*,create=False,clock=time.time):
        self.projects=projects;self.clock=clock
        if create:
            with projects.connection() as c:c.executescript(SCHEMA)
    def _member(self,c,org,project,user,owner=False):
        row=c.execute("SELECT role FROM project_member WHERE organization_id=? AND project_id=? AND user_id=?",
                      (org,project,user)).fetchone()
        if row is None or (owner and row[0]!="owner"):raise Missing()
    def enroll(self,p,d):
        shape(d,"portal_project_id local_project_id run_id packet_sha256")
        for k in ("portal_project_id","local_project_id","run_id"):uid(d[k])
        sha(d["packet_sha256"])
        cid=str(uuid4());secret=secrets.token_hex(32);expires=int(self.clock())+300
        with self.projects.connection() as c:
            c.execute("BEGIN IMMEDIATE")
            self._member(c,p.organization_id,d["portal_project_id"],p.user_id,True)
            c.execute("INSERT INTO verified_fixture_grant VALUES (?,?,?,?,?,?,?,?,?,0)",
                (cid,digest(secret.encode()),p.organization_id,d["portal_project_id"],p.user_id,
                 d["local_project_id"],d["run_id"],d["packet_sha256"],expires))
        return {"credential_id":cid,"secret":secret,"expires_at":expires}
    def _grant(self,c,headers):
        try:
            if len(headers)!=1 or len(headers[0])>128:raise ValueError()
            scheme,token=headers[0].split(" ");cid,secret=token.split(".")
            if scheme!="AtlasMachine":raise ValueError()
            uid(cid);sha(secret)
        except Exception:raise Denied() from None
        row=c.execute("SELECT * FROM verified_fixture_grant WHERE id=?",(cid,)).fetchone()
        if row is None or row[9] or int(self.clock())>=row[8] or not compare_digest(row[1],digest(secret.encode())):
            raise Denied()
        try:self._member(c,row[2],row[3],row[4],True)
        except Missing:raise Denied() from None
        return row
    def authenticate(self,headers):
        with self.projects.connection() as c:return self._grant(c,headers)[0]
    def revoke(self,p,d):
        shape(d,"credential_id portal_project_id")
        uid(d["credential_id"]);uid(d["portal_project_id"])
        with self.projects.connection() as c:
            c.execute("BEGIN IMMEDIATE")
            self._member(c,p.organization_id,d["portal_project_id"],p.user_id,True)
            cur=c.execute("UPDATE verified_fixture_grant SET revoked=1 WHERE id=? AND org=? AND project=?",
                (d["credential_id"],p.organization_id,d["portal_project_id"]))
            if cur.rowcount!=1:raise Missing()
        return {"revoked":True}
    def accept(self,headers,raw):
        d,_=verify_packet(raw);pin=digest(raw)
        with self.projects.connection() as c:
            c.execute("BEGIN IMMEDIATE")
            g=self._grant(c,headers)
            if (d["portal_project_id"],d["local_project_id"],d["run_id"],pin)!=(g[3],g[5],g[6],g[7]):
                raise Denied()
            key=(g[2],g[3],g[6])
            old=c.execute("SELECT raw,packet_hash FROM verified_fixture_packet WHERE org=? AND project=? AND run=?",key).fetchone()
            if old is not None:
                if old!=(raw,pin):raise Conflict()
                return receipt(d,pin),False
            c.execute("INSERT INTO verified_fixture_packet VALUES (?,?,?,?,?,?,?)",key+(raw,pin,g[0],int(self.clock())))
        return receipt(d,pin),True
    def list_runs(self,p,project,after=None):
        uid(project)
        if after is not None:uid(after)
        with self.projects.connection() as c:
            c.execute("BEGIN")
            self._member(c,p.organization_id,project,p.user_id)
            query="SELECT run FROM verified_fixture_packet WHERE org=? AND project=?"
            args=(p.organization_id,project)
            if after is not None:
                query+=" AND run>?";args+=(after,)
            rows=c.execute(query+" ORDER BY run LIMIT 26",args).fetchall()
        ids=[r[0] for r in rows]
        return {"project_id":project,"run_ids":ids[:25],"next_after":ids[24] if len(ids)>25 else None,
                "security_verdict":None,"execution_authorized":False}
    def read(self,p,project,run):
        uid(project);uid(run)
        with self.projects.connection() as c:
            c.execute("BEGIN")
            self._member(c,p.organization_id,project,p.user_id)
            row=c.execute("""SELECT v.raw,v.packet_hash,g.packet_hash,g.local_project,g.org,g.project,g.run
                FROM verified_fixture_packet v JOIN verified_fixture_grant g ON g.id=v.grant_id
                WHERE v.org=? AND v.project=? AND v.run=?""",(p.organization_id,project,run)).fetchone()
            if row is None:raise Missing()
            raw,pin,grant_pin,local,org,proj,rid=row
            if digest(raw)!=pin or pin!=grant_pin or (org,proj,rid)!=(p.organization_id,project,run):raise RuntimeError()
        d,b=verify_packet(raw)
        if (d["portal_project_id"],d["run_id"],d["local_project_id"])!=(project,run,local):raise RuntimeError()
        view=fixture_explanation(b["report"],b["fixture"],expected_sha256=d["fixture_sha256"])
        return {"receipt":receipt(d,pin),"explanation":view,"explanation_text":render_markdown(view)}

def attach_verified_sync(app,*,human,repository):
    """Explicit lab composition. Never attach automatically to the normal portal."""
    def response(status,data):
        return JSONResponse(data,status_code=status,headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff"})
    async def body(request,limit):
        if request.url.query or request.headers.getlist("content-type")!=["application/json"] or request.headers.getlist("content-encoding") not in ([],["identity"]):
            raise ValueError()
        raw=bytearray()
        async for chunk in request.stream():
            if len(raw)+len(chunk)>limit:raise OverflowError()
            raw.extend(chunk)
        return bytes(raw)
    def error(e):
        status=401 if isinstance(e,(Denied,Unauthenticated)) else 403 if isinstance(e,Forbidden) else 404 if isinstance(e,Missing) else 409 if isinstance(e,Conflict) else 413 if isinstance(e,OverflowError) else 400 if isinstance(e,(ValueError,TypeError)) else 503
        return response(status,{"detail":"verified fixture operation refused"})
    @app.post(PREFIX+"/enroll")
    async def enroll(request:Request):
        try:
            raw=await body(request,4096)
            p=human.authenticate(request.headers.getlist("authorization"),"projects:write")
            d=parse(raw)
            if canonical(d)!=raw:raise ValueError()
            return response(201,repository.enroll(p,d))
        except Exception as e:return error(e)
    @app.post(PREFIX+"/revoke")
    async def revoke(request:Request):
        try:
            raw=await body(request,4096)
            p=human.authenticate(request.headers.getlist("authorization"),"projects:write")
            d=parse(raw)
            if canonical(d)!=raw:raise ValueError()
            return response(200,repository.revoke(p,d))
        except Exception as e:return error(e)
    @app.post(PREFIX)
    async def ingest(request:Request):
        try:
            headers=request.headers.getlist("authorization")
            repository.authenticate(headers)
            raw=await body(request,MAX_PACKET)
            r,created=await run_in_threadpool(repository.accept,headers,raw)
            return response(201 if created else 200,r)
        except Exception as e:return error(e)
    @app.get(PREFIX+"/{project}")
    def history(project:str,request:Request):
        try:
            q=request.query_params
            if set(q)-{"after"} or len(q.getlist("after"))>1:raise ValueError()
            p=human.authenticate(request.headers.getlist("authorization"),"projects:read")
            return response(200,repository.list_runs(p,project,q.get("after")))
        except Exception as e:return error(e)
    @app.get(PREFIX+"/{project}/{run}")
    def read(project:str,run:str,request:Request):
        try:
            if request.url.query:raise ValueError()
            p=human.authenticate(request.headers.getlist("authorization"),"projects:read")
            return response(200,repository.read(p,project,run))
        except Exception as e:return error(e)
    return app
