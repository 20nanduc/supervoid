"""FastAPI HTTP boundary. Default app is locked; no real authentication adapter."""
from typing import Annotated, Literal
from fastapi import FastAPI, Depends, HTTPException, Query, Response, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from .projects import Projects, HumanPrincipal, NewProject, Invalid, Missing, Conflict
from .body_guard import ProjectBodyGuard

class CreatePayload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    request_id: str = Field(min_length=36, max_length=36)
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)

class ProjectPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: str
    name: str
    description: str
    created_at: str
    role: Literal["owner", "viewer"]
    setup_state: Literal["not-enrolled"]

class ErrorPayload(BaseModel):
    detail: str

ERRORS = {code: {"model": ErrorPayload} for code in (400, 401, 403, 404, 409, 413, 415, 422, 503)}

class ProjectPage(BaseModel):
    items: list[ProjectPayload]
    next_after: str | None

def require_human() -> HumanPrincipal:
    # No token/header/URL can activate the app. Future L3.2 supplies a verified
    # principal via a reviewed auth dependency. No environment bypass.
    raise HTTPException(status_code=503, detail="authentication unavailable")

def require_projects() -> Projects:
    raise HTTPException(status_code=503, detail="project storage unavailable")

def build_app(*, access=None, project_service=None):
    # Default remains locked. Only explicit internal composition may supply both.
    if (access is None) != (project_service is None):
        raise ValueError("complete composition required")
    read_dependency = write_dependency = require_human
    storage_dependency = require_projects
    if access is not None:
        from .auth import HumanAccess, Unauthenticated, Forbidden, AuthUnavailable
        if type(access) is not HumanAccess or type(project_service) is not Projects:
            raise ValueError("invalid composition")
        def resolve(request: Request, action: str):
            try:
                return access.authenticate(request.headers.getlist("authorization"), action)
            except Unauthenticated:
                raise HTTPException(401, "authentication required", headers={"WWW-Authenticate":"Bearer"}) from None
            except Forbidden:
                raise HTTPException(403, "access denied") from None
            except AuthUnavailable:
                raise HTTPException(503, "authentication unavailable") from None
        def read_dependency(request: Request):
            return resolve(request, "projects:read")
        def write_dependency(request: Request):
            return resolve(request, "projects:write")
        def storage_dependency():
            return project_service
    app = FastAPI(title="ATLAS ENGINE Backend", version="0.1.1",
                  docs_url=None, redoc_url=None, openapi_url=None,
                  debug=False, redirect_slashes=False)

    app.add_middleware(ProjectBodyGuard)

    @app.middleware("http")
    async def response_headers(request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request, _exc):
        # Do not echo input values (e.g., misplaced credentials).
        return JSONResponse(status_code=422, content={"detail": "invalid request"})

    @app.exception_handler(Invalid)
    async def invalid(_request, _exc):
        return JSONResponse(status_code=422, content={"detail": "invalid request"})

    @app.exception_handler(Missing)
    async def missing(_request, _exc):
        return JSONResponse(status_code=404, content={"detail": "project not found"})

    @app.exception_handler(Conflict)
    async def conflict(_request, _exc):
        return JSONResponse(status_code=409, content={"detail": "request conflicts with existing project"})

    @app.get("/health/live")
    def live():
        return {"service": "supervoid-engine-backend", "version": "0.1.1",
                "mode": "L32_BOUND_CANDIDATE" if access is not None else "L32_LOCKED", "execution_authorized": False}

    @app.post("/api/v1/projects", response_model=ProjectPayload, status_code=201,
              responses=ERRORS | {200: {"model": ProjectPayload, "description": "Idempotent retry"}})
    def create(body: CreatePayload, response: Response,
               principal: Annotated[HumanPrincipal, Depends(write_dependency)],
               service: Annotated[Projects, Depends(storage_dependency)]):
        project, created = service.create(principal, NewProject(**body.model_dump()))
        response.status_code = 201 if created else 200
        return project.public()

    @app.get("/api/v1/projects", response_model=ProjectPage, responses={k:ERRORS[k] for k in (401,403,422,503)})
    def list_projects(principal: Annotated[HumanPrincipal, Depends(read_dependency)],
                      service: Annotated[Projects, Depends(storage_dependency)],
                      limit: Annotated[int, Query(ge=1, le=100)] = 25,
                      after: Annotated[str | None, Query(min_length=36, max_length=36)] = None):
        return service.list(principal, after, limit)

    @app.get("/api/v1/projects/{project_id}", response_model=ProjectPayload, responses={k:ERRORS[k] for k in (401,403,404,422,503)})
    def read_project(project_id: str,
                     principal: Annotated[HumanPrincipal, Depends(read_dependency)],
                     service: Annotated[Projects, Depends(storage_dependency)]):
        return service.get(principal, project_id).public()

    return app

app = build_app()
