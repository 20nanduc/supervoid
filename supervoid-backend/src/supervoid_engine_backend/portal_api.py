"""Single human-facing API composition, no machine intake or package serving routes."""
import hashlib
import json
import re
from fastapi import Request
from fastapi.responses import JSONResponse
from .api import build_app
from .auth import HumanAccess,Unauthenticated,Forbidden
from .projects import Projects,Invalid,Missing,Conflict,uuid4_text
from .body_guard import unique_pairs, bad_constant
from starlette.concurrency import run_in_threadpool
from .reports import Reports
from .portal import Portal
from . import portal_models as models
from .objective_catalog_candidate import ObjectiveCatalog,Property
from .assessments import label
from .assessments import Assessments, LabAttempt
from .assessment_api_candidate import BodyGuard, build_assessment_candidate_app
from .portal_catalogue import package_catalogue,knowledge_catalogue,guides,guide,status

def build_portal_app(*,human=None,projects=None,reports=None,portal=None,objective_preview=None,assessment_service=None,assessment_browser_transport=False,
                     review_drafts=False):
    if type(review_drafts) is not bool or (review_drafts and (
            objective_preview is None or assessment_service is None or
            not callable(getattr(assessment_service.repository,"eligible",None)))):
        raise ValueError("review draft composition incomplete")
    if type(assessment_browser_transport) is not bool or (assessment_browser_transport and assessment_service is None):
        raise ValueError("invalid assessment transport")
    if any(x is not None for x in (human,projects,reports,portal)) and not (
        type(human) is HumanAccess and type(projects) is Projects and type(reports) is Reports and type(portal) is Portal):
        raise ValueError("complete portal composition required")
    # Candidate preview is opt-in only: the production composition does not
    # supply it. The caller owns authentication of every input descriptor.
    if objective_preview is not None and (type(objective_preview) is not ObjectiveCatalog or human is None):
        raise ValueError("complete preview composition required")
    if assessment_service is not None and (type(assessment_service) is not Assessments or human is None):
        raise ValueError("complete assessment composition required")
    app=build_app(access=human,project_service=projects)
    app.title="ATLAS ENGINE Developer Portal"
    app.version="0.1.4"
    def error(code,msg,scheme=None):
        return JSONResponse({"detail":msg},status_code=code,headers={"WWW-Authenticate":scheme} if scheme else None)
    def invoke(request,func,model,allowed=()):
        if human is None:return error(503,"portal unavailable")
        # Strict query keys and no duplicate/credential query parameters.
        q=request.query_params
        if any(k not in allowed or len(q.getlist(k))!=1 for k in q.keys()):return error(400,"invalid query")
        try:
            p=human.authenticate(request.headers.getlist("authorization"),"projects:read")
            return JSONResponse(model.model_validate(func(p),strict=True).model_dump(mode="json"))
        except Unauthenticated:return error(401,"authentication required","Bearer")
        except Forbidden:return error(403,"access denied")
        except Missing:return error(404,"resource not found")
        except Invalid:return error(400,"invalid request")
        except Exception:return error(503,"portal unavailable")
    if objective_preview is not None:
        @app.get("/api/v1/portal/objectives-preview",response_model=models.ObjectivePreviewPage,include_in_schema=False)
        def objective_cards(request:Request):
            def get(_):
                q=request.query_params
                limit=q.get("limit","25")
                if not limit.isascii() or not limit.isdecimal() or len(limit)>2 or not 1<=int(limit)<=50:
                    raise Invalid("invalid page size")
                try:
                    prop=Property(q["property"]) if "property" in q else None
                except ValueError:
                    raise Invalid("invalid property") from None
                aid=q.get("after_id"); rev=q.get("after_revision")
                if (aid is None)!=(rev is None):
                    raise Invalid("invalid cursor")
                if aid is not None:
                    label(aid);label(rev)
                items=objective_preview.list(prop)
                if aid is not None:
                    items=[item for item in items if (item["objective_id"],item["revision"])>(aid,rev)]
                limit=int(limit)
                cursor=({"objective_id":items[limit-1]["objective_id"],"revision":items[limit-1]["revision"]}
                        if len(items)>limit else None)
                return {"items":items[:limit],"next_after":cursor}
            return invoke(request,get,models.ObjectivePreviewPage,("property","limit","after_id","after_revision"))

    creation_check = None
    if review_drafts:
        def digest(value):
            return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                              allow_nan=False).encode("ascii")).hexdigest()

        def reviewed(objective_id, revision):
            if (objective_id, revision) != ("AE-OBJ-001", "v1"):
                raise Missing("objective unavailable")
            card = objective_preview.get(objective_id, revision)
            # Pin the complete reviewed presentation, including its source digest.
            if digest(card) != "9f7d85e4502ef28058087c918ee929e59e9a8f94dccf2089e5c876fde395c763":
                raise Missing("objective unavailable")
            return card

        def eligible(principal, project_id, objective_id, revision):
            project = projects.get(principal, project_id)
            if project.role != "owner" or project.project_id != project_id:
                raise Forbidden()
            card = reviewed(objective_id, revision)
            # This check presents availability. Creation must recheck atomically.
            if assessment_service.repository.eligible(principal, project_id, objective_id, revision) is not True:
                raise Missing("objective unavailable")
            return card

        creation_check = eligible

        @app.get("/api/v1/projects/{project_id}/assessments/setup", include_in_schema=False)
        def setup(request: Request, project_id: str):
            def get(principal):
                writer = human.authenticate(request.headers.getlist("authorization"), "projects:write")
                if writer != principal:
                    raise Forbidden()
                return dict(project_id=project_id, draft_available=True, execution_authorized=False,
                            objective=eligible(principal, project_id, "AE-OBJ-001", "v1"))
            return invoke(request, get, models.ReviewSetup)

        @app.get("/api/v1/projects/{project_id}/assessments/{assessment_id}/preflight", include_in_schema=False)
        def preflight(request: Request, project_id: str, assessment_id: str):
            def get(principal):
                challenge = request.headers.getlist("x-supervoid-challenge")
                auth = request.headers.getlist("authorization")
                if (request.scope["scheme"] != "https" or len(auth) != 1
                        or not auth[0].startswith("Bearer ") or len(challenge) != 1
                        or not re.fullmatch("[0-9a-f]{64}", challenge[0])):
                    raise Invalid("invalid preflight transport")
                draft = assessment_service.get(principal, project_id, assessment_id)
                card = reviewed(draft.objective_id, draft.objective_revision)
                if assessment_service.repository.eligible(principal, project_id, draft.objective_id,
                                                          draft.objective_revision) is not True:
                    raise Missing("objective unavailable")
                return dict(schema_version=1, challenge=challenge[0],
                            access_binding=digest([principal.organization_id, principal.user_id, project_id]),
                            assessment=draft.public(), objective=card)
            return invoke(request, get, models.ReviewPreflight)

        repository = assessment_service.repository
        if all(callable(getattr(repository, method, None)) for method in ("submit_lab", "lab_history")):
            path = "/api/v1/projects/{project_id}/assessments/{assessment_id}/lab-references"

            def validate_reference(data, draft):
                if (type(data) is not dict or type(data.get("schema_version")) is not int
                        or data.get("execution_authorized") is not False):
                    raise Invalid()
                model = models.DetailedLabReference if data["schema_version"]==2 else models.LabReference
                item = model.model_validate(data, strict=True)
                if digest(data)!=digest(item.model_dump()):
                    raise Invalid()
                uuid4_text(item.run_id)
                if isinstance(item,models.DetailedLabReference):
                    summary = item.summary
                    ids = {item.project_id,item.assessment_id,item.run_id,
                           uuid4_text(summary.execution_id),uuid4_text(summary.editor_execution_id)}
                    if (len(ids)!=5 or not re.fullmatch("[0-9a-f]{64}",summary.evidence_sha256)
                            or not 0<=summary.evidence_count<=1024):
                        raise Invalid()
                    # Consistency of a submitted synthetic summary never authenticates evidence.
                    if item.reported_control=="INCONCLUSIVE":
                        if summary.coverage!="inconclusive":
                            raise Invalid()
                    else:
                        expected = (("denied",False,"DRAFT") if item.reported_control=="PASS"
                                    else ("allowed",True,"REVIEWED"))
                        if (summary.coverage!="assessed" or not summary.observation_complete
                                or summary.before!="DRAFT" or summary.evidence_count!=9
                                or (summary.decision,summary.committed,summary.after)!=expected):
                            raise Invalid()
                if (item.project_id != draft.project_id or item.assessment_id != draft.assessment_id
                        or item.run_id in (item.project_id, item.assessment_id)
                        or item.draft_sha256 != digest(draft.public())
                        or any(not re.fullmatch("[0-9a-f]{64}", value)
                               for value in (item.report_sha256, item.plan_sha256))):
                    raise Invalid()
                return item.model_dump()

            async def lab_command(request, project_id, assessment_id, *, attempt):

                try:
                    auth = request.headers.getlist("authorization")
                    challenges = request.headers.getlist("x-supervoid-challenge")
                    if (request.scope["scheme"] != "https" or len(auth)!=1 or not auth[0].startswith("Bearer ")
                            or request.query_params or len(challenges)!=1 or not re.fullmatch("[0-9a-f]{64}", challenges[0])
                            or request.headers.getlist("content-type") != ["application/json"]
                            or request.headers.getlist("content-encoding")):
                        raise Invalid()
                    raw = bytearray()
                    async for chunk in request.stream():
                        if len(raw)+len(chunk)>4096:
                            return error(413, "reference too large")
                        raw.extend(chunk)
                    body = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_pairs, parse_constant=bad_constant)
                    def persist():
                        principal = human.authenticate(auth,"projects:write")
                        draft = assessment_service.get(principal,project_id,assessment_id)
                        eligible(principal, project_id, draft.objective_id, draft.objective_revision)
                        if attempt:
                            command = LabAttempt.parse(body)
                            if (command.draft_sha256 != digest(draft.public())
                                    or command.attempt_id in (project_id,assessment_id)):
                                raise Invalid()
                            if command.admission_sha256 is None:
                                state = repository.lab_attempt(principal,draft,command)
                            else:
                                # A legacy store must never merely echo the caller's digest.
                                guarded = getattr(repository,"lab_admission",None)
                                if not callable(guarded):
                                    raise Invalid()
                                state,stored = guarded(principal,draft,command)
                                if stored!=command.admission_sha256:
                                    raise Conflict()
                            return {"challenge":challenges[0], "attempt":command.receipt(state)}
                        item = validate_reference(body,draft)
                        if repository.submit_lab(principal,draft,item) != item:
                            raise RuntimeError("inconsistent receipt")
                        return {"challenge":challenges[0], "reference":item}
                    return JSONResponse(await run_in_threadpool(persist),headers={"Cache-Control":"no-store"})
                except Unauthenticated:return error(401,"authentication required")
                except (Forbidden,PermissionError):return error(403,"access denied")
                except Missing:return error(404,"resource not found")
                except Conflict:return error(409,"reference conflict")
                except (ValueError,RecursionError):return error(400,"invalid reference")
                except Exception:return error(503,"reference unavailable")

            @app.post(path, include_in_schema=False)
            async def submit_lab(request: Request, project_id: str, assessment_id: str):
                return await lab_command(request,project_id,assessment_id,attempt=False)

            if callable(getattr(repository,"lab_attempt",None)):
                @app.post("/api/v1/projects/{project_id}/assessments/{assessment_id}/lab-attempts",
                          include_in_schema=False)
                async def change_attempt(request: Request, project_id: str, assessment_id: str):
                    return await lab_command(request,project_id,assessment_id,attempt=True)

            @app.get(path, include_in_schema=False)
            def lab_history(request: Request, project_id: str, assessment_id: str):
                def get(principal):
                    draft = assessment_service.get(principal,project_id,assessment_id)
                    reviewed(draft.objective_id,draft.objective_revision)
                    after = request.query_params.get("after")
                    if after is not None:
                        uuid4_text(after)
                    rows = repository.lab_history(principal,draft,after,26)
                    if type(rows) is not list or len(rows)>26:
                        raise Invalid()
                    items = [validate_reference(row,draft) for row in rows]
                    previous = after
                    for item in items:
                        if previous is not None and previous >= item["run_id"]:
                            raise Invalid()
                        previous = item["run_id"]
                    return dict(items=items[:25],next_after=items[24]["run_id"] if len(items)>25 else None)
                return invoke(request,get,models.LabHistory,("after",))

    if objective_preview is not None and assessment_service is not None:
        @app.get("/api/v1/projects/{project_id}/assessments/{assessment_id}/objective", include_in_schema=False)
        def assessment_objective(request:Request,project_id:str,assessment_id:str):
            def get(principal):
                assessment=assessment_service.get(principal,project_id,assessment_id)
                card=objective_preview.get(assessment.objective_id,assessment.objective_revision)
                if card is None:
                    raise Missing("objective revision unavailable")
                return card
            return invoke(request,get,models.ObjectivePreview)

    @app.get("/api/v1/portal/status",response_model=models.PortalStatus)
    def portal_status(request:Request):return invoke(request,lambda _:status(),models.PortalStatus)
    @app.get("/api/v1/portal/packages",response_model=models.Packages)
    def packages(request:Request):return invoke(request,lambda _:package_catalogue(),models.Packages)
    @app.get("/api/v1/portal/knowledge",response_model=models.Knowledge)
    def knowledge(request:Request):return invoke(request,lambda _:knowledge_catalogue(),models.Knowledge)
    @app.get("/api/v1/portal/docs",response_model=models.Guides)
    def docs(request:Request):return invoke(request,lambda _:guides(),models.Guides)
    @app.get("/api/v1/portal/docs/{slug}",response_model=models.Guide)
    def doc(slug:str,request:Request):
        def get(_):
            d=guide(slug)
            if d is None:raise Missing("resource not found")
            return d
        return invoke(request,get,models.Guide)
    @app.get("/api/v1/projects/{project_id}/dashboard",response_model=models.Dashboard)
    def dashboard(project_id:str,request:Request):
        return invoke(request,lambda p:portal.dashboard(p,project_id),models.Dashboard)
    @app.get("/api/v1/projects/{project_id}/reports",response_model=models.History,
        openapi_extra={"parameters":[
          {"name":"limit","in":"query","required":False,"schema":{"type":"integer","minimum":1,"maximum":100,"default":25}},
          {"name":"after","in":"query","required":False,"schema":{"type":"string","format":"uuid"}},
          {"name":"fixture_verdict","in":"query","required":False,"schema":{"type":"string","enum":["PASS","FAIL","INCONCLUSIVE"]}}]})
    def history(project_id:str,request:Request):
        def get(p):
            q=request.query_params
            limit=q.get("limit","25")
            if not limit.isascii() or not limit.isdecimal() or len(limit)>3:raise Invalid("invalid limit")
            return portal.history(p,project_id,q.get("after"),int(limit),q.get("fixture_verdict"))
        return invoke(request,get,models.History,("limit","after","fixture_verdict"))
    @app.get("/api/v1/projects/{project_id}/reports/{run_id}",response_model=models.Report)
    def report(project_id:str,run_id:str,request:Request):
        return invoke(request,lambda p:reports.get(p,project_id,run_id),models.Report)
    # Attach only explicit routes, so other services registered later remain
    # reachable. Keep the candidate's bounded JSON guard on the parent app.
    # Repository guarantees remain the caller's responsibility.
    if assessment_service is not None:
        candidate = build_assessment_candidate_app(human=human, service=assessment_service,
                  allow_browser_transport=assessment_browser_transport, creation_check=creation_check)
        app.add_middleware(BodyGuard)
        app.router.routes.extend(candidate.router.routes)
    original_openapi=app.openapi
    def openapi():
        schema=original_openapi()
        schema.setdefault("components",{}).setdefault("securitySchemes",{})["HumanBearer"]={
            "type":"http","scheme":"bearer","bearerFormat":"JWT"}
        for path,operations in schema["paths"].items():
            if path.startswith("/api/v1/"):
                for op in operations.values():
                    op["security"]=[{"HumanBearer":[]}]
        return schema
    app.openapi=openapi
    return app
app=build_portal_app()
