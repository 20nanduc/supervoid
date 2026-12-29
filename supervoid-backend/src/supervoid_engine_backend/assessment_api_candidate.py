"""Isolated bearer-auth assessment API candidate; never mounted by the portal.

Only the existing authenticated HumanAccess supplies the principal. This is
not database-level identity proof and cannot protect a compromised DB caller.
"""
import json
import re
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from .assessments import Assessments, NewAssessment
from .auth import HumanAccess, Unauthenticated, Forbidden, AuthUnavailable
from .body_guard import MAX_BODY, unique_pairs, bad_constant
from .projects import Invalid, Missing, Conflict
from .assessment_postgres_candidate import PostgresAssessmentCandidate


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    request_id: str = Field(min_length=36, max_length=36)
    name: str = Field(min_length=1, max_length=120)
    objective_id: str = Field(min_length=1, max_length=128)
    objective_revision: str = Field(min_length=1, max_length=128)


class BodyGuard:
    async def __call__(self, scope, receive, send):
        # Middleware instance is initialized with an ASGI app below.
        if not (scope["type"] == "http" and scope["method"] == "POST"
                and re.fullmatch(r"/api/v1/projects/[^/]+/assessments", scope["path"])):
            return await self.app(scope, receive, send)
        async def reject(status, detail):
            await JSONResponse({"detail": detail}, status_code=status,
                               headers={"Cache-Control": "no-store"})(scope, receive, send)
        types = [v.lower().strip() for k,v in scope.get("headers",[]) if k.lower()==b"content-type"]
        enc = [v.lower().strip() for k,v in scope.get("headers",[]) if k.lower()==b"content-encoding"]
        if len(types)!=1 or types[0].split(b";",1)[0].strip()!=b"application/json" or enc not in ([],[b"identity"]):
            return await reject(415,"JSON required")
        raw = bytearray()
        while True:
            msg = await receive()
            if msg["type"] == "http.disconnect":
                return
            chunk = msg.get("body", b"")
            if len(raw)+len(chunk)>MAX_BODY:
                return await reject(413,"request too large")
            raw.extend(chunk)
            if not msg.get("more_body", False):
                break
        try:
            json.loads(raw.decode("utf-8"), object_pairs_hook=unique_pairs, parse_constant=bad_constant)
        except (UnicodeError, ValueError, RecursionError):
            return await reject(400,"invalid JSON")
        delivered = False
        async def replay():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type":"http.request","body":bytes(raw),"more_body":False}
            return await receive()
        return await self.app(scope,replay,send)

    def __init__(self, app):
        self.app = app


def build_assessment_candidate_app(*, human=None, service=None, allow_browser_transport=False, creation_check=None):
    if type(allow_browser_transport) is not bool:
        raise ValueError("invalid browser transport setting")
    if (human is None) != (service is None):
        raise ValueError("complete candidate composition required")
    if human is not None and (type(human) is not HumanAccess or type(service) is not Assessments):
        raise ValueError("invalid candidate composition")
    # An HTTP-authenticated principal cannot repair the candidate repository's
    # lack of database-level principal binding. Keep the known unsafe direct
    # candidate out of this API, including explicitly acknowledged test instances.
    if service is not None and isinstance(service.repository, PostgresAssessmentCandidate):
        raise ValueError("unbound database actor cannot be mounted")
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, debug=False)
    app.add_middleware(BodyGuard)

    @app.middleware("http")
    async def headers(request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    def error(code, message):
        return JSONResponse({"detail":message}, status_code=code)

    def authenticate(request, action):
        if human is None:
            raise AuthUnavailable()
        headers = request.headers.getlist("authorization")
        # The internal scheme is allowed only when the caller explicitly
        # composes this app behind a gate that rejects external injection.
        scheme = headers[0].partition(" ")[0] if len(headers) == 1 else ""
        if scheme.lower() != "bearer" and not (allow_browser_transport and scheme == "AtlasBrowser"):
            raise Unauthenticated()
        return human.authenticate(headers, action)

    async def create_impl(request, project_id):
        if request.query_params:
            return error(400,"invalid query")
        try:
            principal = authenticate(request,"projects:write")
            body = Payload.model_validate(await request.json(),strict=True)
            if creation_check is not None:
                creation_check(principal, project_id, body.objective_id, body.objective_revision)
            record, created = service.create(principal,project_id,NewAssessment(**body.model_dump()))
            return JSONResponse(record.public(), status_code=201 if created else 200)
        except (Unauthenticated,):
            return error(401,"authentication required")
        except (Forbidden, PermissionError):
            return error(403,"access denied")
        except Missing:
            return error(404,"resource not found")
        except Conflict:
            return error(409,"request conflict")
        except (ValidationError,Invalid):
            return error(422,"invalid request")
        except Exception:
            return error(503,"assessment unavailable")

    @app.post("/api/v1/projects/{project_id}/assessments")
    async def create(request: Request,project_id: str):
        return await create_impl(request,project_id)

    @app.get("/api/v1/projects/{project_id}/assessments")
    def list_assessments(request: Request,project_id: str):
        try:
            query = request.query_params
            if any(key not in ("limit", "after") or len(query.getlist(key)) != 1 for key in query.keys()):
                return error(400,"invalid query")
            raw_limit = query.get("limit", "25")
            if not raw_limit.isascii() or not raw_limit.isdecimal() or len(raw_limit) > 3:
                return error(400,"invalid query")
            principal = authenticate(request,"projects:read")
            return service.list(principal,project_id,query.get("after"),int(raw_limit))
        except Unauthenticated:
            return error(401,"authentication required")
        except (Forbidden, PermissionError):
            return error(403,"access denied")
        except Missing:
            return error(404,"resource not found")
        except Invalid:
            return error(422,"invalid request")
        except Exception:
            return error(503,"assessment unavailable")

    @app.get("/api/v1/projects/{project_id}/assessments/{assessment_id}")
    def get(request: Request,project_id: str,assessment_id: str):
        if request.query_params:
            return error(400,"invalid query")
        try:
            principal = authenticate(request,"projects:read")
            return service.get(principal,project_id,assessment_id).public()
        except Unauthenticated:
            return error(401,"authentication required")
        except (Forbidden, PermissionError):
            return error(403,"access denied")
        except Missing:
            return error(404,"resource not found")
        except Invalid:
            return error(422,"invalid request")
        except Exception:
            return error(503,"assessment unavailable")
    return app
