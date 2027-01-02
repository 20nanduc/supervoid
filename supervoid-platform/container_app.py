"""Container transport only. No token issuance, writes, report ingestion or execution."""
from pathlib import Path
import json,re,os
import anyio
from starlette.responses import Response,JSONResponse
from supervoid_engine_backend.portal_api import build_portal_app
from supervoid_engine_backend.auth import BROWSER_LIFETIME,Unauthenticated,Forbidden
COOKIE="atlas_local_session"
SESSION="/api/v1/session"
OBJECTIVES="/api/v1/portal/objectives-preview"
from asset_loader import load_assets,HEADERS,MIME
HOST=b"127.0.0.1:8766"
UUID=r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}"
PROJECT=re.compile(r"/api/v1/projects/"+UUID+r"(?:/dashboard|/reports(?:/"+UUID+r")?)?")
ASSESSMENTS=re.compile(r"/api/v1/projects/"+UUID+r"/assessments(?:/setup|/"+UUID+r"(?:/objective|/preflight|/lab-references|/lab-attempts|/evidence-reviews|/application-reviews|/compatibility)?)?")
VERIFIED="/api/v1/verified-fixtures"
VERIFIED_READ=re.compile(VERIFIED+r"/"+UUID+r"(?:/"+UUID+r")?")
RUNNER_READ=re.compile(r"/api/v1/projects/"+UUID+r"/runner-reports(?:/"+UUID+r")?")
GUIDE=re.compile(r"/api/v1/portal/docs/[a-z0-9-]{1,80}")
FIXED={"/api/v1/projects","/api/v1/portal/status","/api/v1/portal/packages","/api/v1/portal/knowledge","/api/v1/portal/docs"}
class Gate:
    def __init__(self,assets,probe,api=None,human=None,host_port=8766,objective_preview=False,assessment_preview=False):
        if type(host_port) is not int or not 1024<=host_port<=65535:raise ValueError("invalid local host port")
        if type(objective_preview) is not bool:raise ValueError("invalid objective preview setting")
        if type(assessment_preview) is not bool:raise ValueError("invalid assessment preview setting")
        self.host=("127.0.0.1:"+str(host_port)).encode("ascii")
        # Cookies are host-scoped, not port-scoped. Distinct names prevent two
        # localhost instances from overwriting each other's browser sessions.
        self.cookie=COOKIE if host_port==8766 else COOKIE+"_"+str(host_port)
        self.assets=dict(assets); self.probe=probe; self.api=api; self.human=human
        self.objective_preview=objective_preview
        self.assessment_preview=assessment_preview
    async def __call__(self,scope,receive,send):
        if scope["type"]=="websocket":
            return await send({"type":"websocket.close","code":1008})
        if scope["type"]!="http":return
        async def reply(body,status=200):
            await JSONResponse(body,status_code=status,headers=HEADERS)(scope,receive,send)
        def h(k):return [v for key,v in scope["headers"] if key.lower()==k]
        path=scope["path"]
        # Docker NAT changes the socket peer address; host publication is restricted separately.
        if (not scope.get("client") or h(b"host")!=[self.host] or h(b"origin") not in ([],[b"http://"+self.host])
            or h(b"sec-fetch-site") not in ([],[b"same-origin"],[b"none"])
            or any(key.lower()==b"forwarded" or key.lower().startswith(b"x-forwarded-") for key,_ in scope["headers"])):
            return await reply({"detail":"service request refused"},403)
        write=scope["method"]=="POST" and path in ("/api/v1/projects",SESSION+"/login",SESSION+"/logout",VERIFIED,VERIFIED+"/enroll",VERIFIED+"/revoke") or (scope["method"]=="POST" and RUNNER_READ.fullmatch(path) and path.endswith("/runner-reports"))
        write = write or (self.assessment_preview and scope["method"]=="POST" and ASSESSMENTS.fullmatch(path) and (path.endswith("/assessments") or path.endswith("/lab-references") or path.endswith("/lab-attempts") or path.endswith(("/evidence-reviews","/application-reviews","/compatibility"))))
        if scope["method"]!="GET" and not write:return await reply({"detail":"service request refused"},404)
        if write:
            if scope.get("query_string") or h(b"transfer-encoding") or len(h(b"content-length"))!=1 or not re.fullmatch(rb"[0-9]{1,7}",h(b"content-length")[0]):
                return await reply({"detail":"service request refused"},400)
            if int(h(b"content-length")[0])>(1048576 if path==VERIFIED or (RUNNER_READ.fullmatch(path) and path.endswith("/runner-reports")) else 16384):return await reply({"detail":"request too large"},413)
        elif h(b"transfer-encoding") or h(b"content-length") not in ([],[b"0"]):
            return await reply({"detail":"service request refused"},400)
        raw=scope.get("raw_path")
        if raw is not None and raw!=path.encode("utf-8"):
            return await reply({"detail":"service request refused"},400)
        if path=="/" or path[1:] in self.assets and path!="/index.html":
            if scope.get("query_string"):return await reply({"detail":"service request refused"},400)
            n="index.html" if path=="/" else path[1:]
            return await Response(self.assets[n],media_type=MIME[Path(n).suffix],headers=HEADERS)(scope,receive,send)
        if path in ("/health/live","/health/ready"):
            if scope.get("query_string"):return await reply({"detail":"service request refused"},400)
            if path.endswith("/live"):return await reply({"service":"supervoid-engine-backend","version":"0.1.5","mode":"local-projects","execution_authorized":False})
            try:await anyio.to_thread.run_sync(self.probe)
            except Exception:return await reply({"ready":False,"authentication":"unavailable","execution_authorized":False},503)
            return await reply({"ready":True,"authentication":"locked" if self.api is None else "cli-token","execution_authorized":False})
        # Cookie credentials are accepted only at this fixed loopback gate.
        # Never let a caller inject the private internal authorization scheme.
        auth=h(b"authorization")
        if any(v.split(b" ",1)[0].lower()==b"atlasbrowser" for v in auth):
            return await reply({"detail":"authentication required"},401)
        handles=[]
        for header in h(b"cookie"):
            for item in header.split(b";"):
                key,sep,value=item.strip().partition(b"=")
                if key==self.cookie.encode():
                    if not sep or not re.fullmatch(rb"[A-Za-z0-9_-]{43}",value):
                        return await reply({"detail":"invalid session"},401)
                    handles.append(value.decode("ascii"))
        if len(handles)>1:return await reply({"detail":"invalid session"},401)
        handle=handles[0] if handles else None
        if path in (SESSION,SESSION+"/login",SESSION+"/logout"):
            if self.human is None:return await reply({"detail":"session unavailable"},503)
            if scope.get("query_string"):return await reply({"detail":"invalid request"},400)
            method=scope["method"]
            if path==SESSION and method=="GET":
                try:await anyio.to_thread.run_sync(self.human.authenticate_browser,handle,"projects:read")
                except Unauthenticated:return await reply({"detail":"authentication required"},401)
                except Exception:return await reply({"detail":"session unavailable"},503)
                return await reply({"authenticated":True})
            if method!="POST" or path==SESSION:return await reply({"detail":"service request refused"},404)
            if h(b"origin")!=[b"http://"+self.host] or h(b"content-length")!=[b"0"]:
                return await reply({"detail":"session request refused"},403)
            # An empty body is mandatory, and no token appears in URL or response.
            body=await receive()
            if body.get("type")!="http.request" or body.get("body",b"") or body.get("more_body"):
                return await reply({"detail":"session request refused"},400)
            if path==SESSION+"/login":
                try:
                    new=await anyio.to_thread.run_sync(self.human.open_browser_session,[a.decode("ascii") for a in auth])
                except (Unauthenticated,Forbidden,UnicodeError):return await reply({"detail":"authentication required"},401)
                except Exception:return await reply({"detail":"session unavailable"},503)
                if handle:self.human.close_browser_session(handle)
                response=JSONResponse({"authenticated":True},headers=HEADERS)
                # Loopback HTTP only; TLS deployments require Secure cookies.
                response.set_cookie(self.cookie,new,max_age=BROWSER_LIFETIME,path="/api/v1/",httponly=True,samesite="strict")
            else:
                if auth:return await reply({"detail":"session request refused"},400)
                if handle:self.human.close_browser_session(handle)
                response=JSONResponse({"authenticated":False},headers=HEADERS)
                response.delete_cookie(self.cookie,path="/api/v1/",httponly=True,samesite="strict")
            return await response(scope,receive,send)
        if handle:
            if auth:return await reply({"detail":"ambiguous authentication"},401)
            if write and h(b"origin")!=[b"http://"+self.host]:
                return await reply({"detail":"session request refused"},403)
            scope={**scope,"headers":[*scope["headers"],(b"authorization",b"AtlasBrowser "+handle.encode("ascii"))]}
        if not (path in FIXED or (self.objective_preview and path==OBJECTIVES and scope["method"]=="GET") or (self.assessment_preview and ASSESSMENTS.fullmatch(path)) or PROJECT.fullmatch(path) or GUIDE.fullmatch(path) or VERIFIED_READ.fullmatch(path) or RUNNER_READ.fullmatch(path) or (write and path in (VERIFIED,VERIFIED+"/enroll",VERIFIED+"/revoke"))):
            return await reply({"detail":"service request refused"},404)
        from urllib.parse import parse_qsl
        try:
            q=parse_qsl(scope.get("query_string",b"").decode("ascii"),keep_blank_values=True,strict_parsing=True,max_num_fields=4)
        except (ValueError,UnicodeError):return await reply({"detail":"invalid query"},400)
        allowed={"limit","property","after_id","after_revision"} if path==OBJECTIVES and self.objective_preview else {"limit","after"} if path=="/api/v1/projects" or (self.assessment_preview and ASSESSMENTS.fullmatch(path) and path.endswith("/assessments")) else {"limit","after","fixture_verdict"} if path.endswith("/reports") else {"after"} if path.endswith(("/lab-references","/evidence-reviews","/application-reviews")) else {"after"} if RUNNER_READ.fullmatch(path) and path.endswith("/runner-reports") else {"after"} if VERIFIED_READ.fullmatch(path) and path.count("/")==4 else set()
        if len({k for k,v in q})!=len(q) or any(k not in allowed for k,v in q):return await reply({"detail":"invalid query"},400)
        if self.api is None:return await reply({"detail":"service unavailable"},404 if write else 503)
        async def guarded(m):
            if m["type"]=="http.response.start":
                hs={k.lower().encode():v.encode() for k,v in HEADERS.items()}
                m={**m,"headers":[(k,v) for k,v in m.get("headers",[]) if k.lower() not in hs]+list(hs.items())}
            await send(m)
        await self.api(scope,receive,guarded)
def main():
    import uvicorn
    from database import engine,verify_runtime,RUNTIME
    assets,_=load_assets(Path("/app/dist"),json.loads(Path("/app/assets.json").read_text()))
    e=engine(RUNTIME)
    try:
        verify_runtime(e)
        from local_auth import load_config,policy_for
        from supervoid_engine_backend.auth import HumanAccess
        from supervoid_engine_backend.auth_postgres import PostgresIdentityDirectory
        from supervoid_engine_backend.postgres import PostgresProjects
        from supervoid_engine_backend.portal_postgres import PostgresPortalReads
        from supervoid_engine_backend.projects import Projects
        from supervoid_engine_backend.portal import Portal
        from supervoid_engine_backend.reports import Reports
        config=load_config(Path("/run/secrets/auth_config"))
        reads=PostgresPortalReads(e)
        human=HumanAccess(policy_for(config),PostgresIdentityDirectory(e))
        from catalog_manifest import load_runtime_catalog
        catalog=load_runtime_catalog(Path("/app/objective_catalog.json"),Path("/app/wheelhouse"))
        api=build_portal_app(human=human,projects=Projects(PostgresProjects(e)),reports=Reports(reads),portal=Portal(reads),objective_preview=catalog)
        from supervoid_engine_backend.verified_sync import attach_verified_sync
        from supervoid_engine_backend.verified_postgres import PostgresVerifiedSync
        attach_verified_sync(api,human=human,repository=PostgresVerifiedSync(e))
        from supervoid_engine_backend.runner_reports import attach_runner_reports,RunnerReports
        from supervoid_engine_backend.verified_postgres import _RepositoryConnection
        attach_runner_reports(api,human=human,repository=RunnerReports(_RepositoryConnection(e)))
        raw_port=os.environ.get("ATLAS_PUBLIC_PORT","8766")
        if not raw_port.isascii() or not re.fullmatch(r"[0-9]{4,5}",raw_port) or not 1024<=int(raw_port)<=65535:
            raise ValueError("invalid portal host-port configuration")
        app=Gate(assets,lambda:verify_runtime(e),api,human,host_port=int(raw_port),objective_preview=True)
        uvicorn.run(app,host="0.0.0.0",port=8766,workers=1,proxy_headers=False,access_log=False,server_header=False,ws="none",http="h11",lifespan="off",log_level="critical",limit_concurrency=24,timeout_keep_alive=5)
    finally:e.dispose()
if __name__=="__main__":
    try:main()
    except Exception as e:
        print("PORTAL REFUSED:",type(e).__name__,flush=True)
        raise SystemExit(2) from None
