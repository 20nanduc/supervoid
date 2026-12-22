"""Locked-by-default separate in-process report API. No remote execution routes."""
from fastapi import FastAPI,Request
from fastapi.responses import JSONResponse
from starlette.requests import ClientDisconnect
from .reports import Reports,MachineAccess,Denied,Unavailable,MAX_BODY
from .auth import HumanAccess,Unauthenticated,Forbidden,AuthUnavailable
from .projects import Invalid,Missing,Conflict

def build_report_app(*,machine=None,human=None,reports=None):
    if any(x is not None for x in (machine,human,reports)) and not (
        type(machine) is MachineAccess and type(human) is HumanAccess and type(reports) is Reports):
        raise ValueError("complete report composition required")
    app=FastAPI(title="ATLAS report sync (synthetic)",docs_url=None,redoc_url=None,openapi_url=None,
                redirect_slashes=False,debug=False)
    def error(status,msg,scheme=None):
        return JSONResponse({"detail":msg},status_code=status,headers={"WWW-Authenticate":scheme} if scheme else None)
    @app.middleware("http")
    async def no_cache(request,call_next):
        r=await call_next(request)
        r.headers["Cache-Control"]="no-store";r.headers["X-Content-Type-Options"]="nosniff"
        return r
    @app.get("/health/live")
    def live():
        return {"mode":"L34_LOCKED" if machine is None else "L34_SYNTHETIC",
                "execution_authorized":False,"publication_authorized":False}
    def guard(request):
        if machine is None:return error(503,"report service unavailable")
        if request.url.query:return error(400,"invalid request")
    @app.post("/api/v1/sync/reports")
    async def ingest(request:Request):
        blocked=guard(request)
        if blocked is not None:return blocked
        try:g=machine.authenticate(request.headers.getlist("authorization"))
        except Denied:return error(401,"authentication required","AtlasMachine")
        except Unavailable:return error(503,"report service unavailable")
        if request.headers.getlist("content-type") != ["application/json"] or request.headers.getlist("content-encoding") not in ([],["identity"]):
            return error(415,"JSON required")
        raw=bytearray()
        try:
            async for chunk in request.stream():
                if len(raw)+len(chunk)>MAX_BODY:return error(413,"request too large")
                raw.extend(chunk)
        except ClientDisconnect:return error(400,"invalid request")
        # Recheck immediately before admission (revocation can occur while receiving).
        try:
            current=machine.authenticate(request.headers.getlist("authorization"))
            if current!=g:return error(401,"authentication required","AtlasMachine")
            receipt,created=reports.accept(current,bytes(raw))
            return JSONResponse(receipt,status_code=201 if created else 200)
        except Denied:return error(401,"authentication required","AtlasMachine")
        except Invalid:return error(400,"invalid summary")
        except Missing:return error(404,"report not found")
        except Conflict:return error(409,"report conflict")
        except Exception:return error(503,"report service unavailable")
    @app.get("/api/v1/projects/{project_id}/reports/{run_id}")
    def read(project_id:str,run_id:str,request:Request):
        blocked=guard(request)
        if blocked is not None:return blocked
        try:
            p=human.authenticate(request.headers.getlist("authorization"),"projects:read")
            return JSONResponse(reports.get(p,project_id,run_id))
        except Unauthenticated:return error(401,"authentication required","Bearer")
        except Forbidden:return error(403,"access denied")
        except (Invalid,Missing):return error(404,"report not found")
        except Exception:return error(503,"report service unavailable")
    return app
app=build_report_app()
