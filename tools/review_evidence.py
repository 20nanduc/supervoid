"""Opt-in, synthetic evidence intake. No execution route or network enrollment."""
import re
import time

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from supervoid_application.connection import read_local
from supervoid_application.evidence import (LIMIT, binding, canonical, installation,
                                            report, validate_policy, validate_request)
from supervoid_application.portal_preflight import CARD, _digest
from supervoid_application.preflight import _json_document
from supervoid_engine_backend.assessments import Assessment
from supervoid_engine_backend.auth import Forbidden, Unauthenticated
from supervoid_engine_backend.projects import Conflict, Invalid, Missing, uuid4_text

PATH = "/api/v1/projects/{project_id}/assessments/{assessment_id}/evidence-reviews"


def require(value):
    if not value:
        raise Invalid("review unavailable")


def attach_reviews(app, projects, human, catalog, certificate, policy_path):
    """Only the explicitly provisioned, pinned profile may write to this workspace."""
    instance = installation(certificate)
    policy = _json_document(read_local(policy_path))
    validate_policy(policy)
    policy_id = _digest(policy)
    with projects.connection() as db:
        require(db.execute("PRAGMA user_version").fetchone()==(2,))
        require(db.execute("SELECT transport FROM synthetic_installation").fetchone()==(instance,))
        require(db.execute("SELECT 1 FROM project WHERE project_id=?",(policy["project_id"],)).fetchone()==(1,))

    def transact(request, project, assessment, *, packet=None, after=None):
        writing = packet is not None
        p = human.authenticate(request.headers.getlist("authorization"),
                               "projects:write" if writing else "projects:read")
        uuid4_text(project)
        uuid4_text(assessment)
        if after is not None:
            uuid4_text(after)
        if project!=policy["project_id"]:
            raise Missing("review unavailable")
        require(_digest(catalog.get("AE-OBJ-001","v1"))==CARD)
        with projects.connection() as db:
            db.execute("BEGIN IMMEDIATE" if writing else "BEGIN")
            # Re-read the independently provisioned policy. Removal or drift disables intake.
            require(_digest(_json_document(read_local(policy_path)))==policy_id)
            row = db.execute("""SELECT a.assessment_id,a.project_id,a.name,a.objective_id,a.revision,a.created_at
                FROM fixture_assessment a JOIN project_member m USING(organization_id,project_id)
                JOIN fixture_objective o ON a.objective_id=o.objective_id AND a.revision=o.revision
                WHERE a.organization_id=? AND a.project_id=? AND a.assessment_id=?
                AND a.creator_id=? AND m.user_id=? AND m.role='owner' AND a.objective_id='AE-OBJ-001'
                AND a.revision='v1' AND o.selectable=1""",
                (p.organization_id,project,assessment,p.user_id,p.user_id)).fetchone()
            if not row:
                raise Missing("review unavailable")
            scope = binding(Assessment(*row).public(),_digest([p.organization_id,p.user_id,project]),instance)
            def registration(body):
                run_id = body["run_id"]
                registered = db.execute("""SELECT assessment_id,owner,policy,request_hash,registered_at
                    FROM evidence_request WHERE run_id=?""",(run_id,)).fetchone()
                details = (assessment,p.user_id,policy_id,_digest(body))
                if registered is not None and registered[:4]!=details:
                    raise Conflict("registration conflict")
                return details,registered[4] if registered is not None else None

            if writing and set(packet)=={"registration"}:
                body = packet["registration"]
                validate_request(body,policy,scope=scope)
                details,registered = registration(body)
                now = int(time.time())
                require(body["created"]<=now<body["valid_until"])
                if registered is None:
                    registered = now
                    db.execute("INSERT INTO evidence_request VALUES (?,?,?,?,?,?)",
                               (body["run_id"],*details,registered))
                require(body["created"]<=registered<=now)
                return dict(project_id=project,assessment_id=assessment,run_id=body["run_id"],
                            request_sha256=details[3],registered_at=registered,execution_authorized=False)
            if writing:
                result = report(packet,policy,scope=scope)
                summary = result["summary"]
                run, digest = summary["run_id"],_digest(result)
                _,registered = registration(packet["request"])
                if registered is None:
                    raise Conflict("unregistered request")
                require(packet["request"]["created"]<=registered<=packet["owner"]["statement"]["approved_at"])
                ids = (summary["reporter"]["execution_id"],summary["editor"]["execution_id"])
                values = (run,assessment,p.user_id,policy_id,summary["request_sha256"],*ids,digest,canonical(packet))
                previous = db.execute("SELECT * FROM signed_review WHERE run_id=?",(run,)).fetchone()
                if previous is None:
                    if db.execute("""SELECT 1 FROM signed_review WHERE reporter_execution IN (?,?)
                            OR editor_execution IN (?,?) OR request_hash=?""",(*ids,*ids,values[4])).fetchone():
                        raise Conflict("submission conflict")
                    db.execute("INSERT INTO signed_review VALUES (?,?,?,?,?,?,?,?,?)",values)
                elif previous!=values:
                    raise Conflict("submission conflict")
                return dict(project_id=project,assessment_id=assessment,run_id=run,
                            report_sha256=digest,evidence_sha256=summary["evidence_sha256"])
            rows = db.execute("""SELECT run_id,report_hash,packet,request_hash,reporter_execution,editor_execution
                FROM signed_review WHERE assessment_id=? AND owner=? AND policy=?
                AND (? IS NULL OR run_id>?) ORDER BY run_id LIMIT 26""",
                (assessment,p.user_id,policy_id,after,after)).fetchall()
            items = []
            for run,digest,raw,plan,reporter,editor in rows[:25]:
                saved = _json_document(raw)
                # A restore has a new TLS key. Permit reading the retained record only.
                archived = saved["request"]["installation_sha256"]
                result = report(saved,policy,scope=scope|{"installation_sha256":archived})
                summary = result["summary"]
                _,registered = registration(saved["request"])
                require(registered is not None and saved["request"]["created"]<=registered
                        <=saved["owner"]["statement"]["approved_at"])
                require(canonical(saved)==raw and _digest(result)==digest and summary["run_id"]==run
                        and summary["request_sha256"]==plan and summary["reporter"]["execution_id"]==reporter
                        and summary["editor"]["execution_id"]==editor)
                items.append(dict(summary=summary,report_sha256=digest,prior_installation=archived!=instance))
            return dict(items=items,next_after=rows[24][0] if len(rows)>25 else None)

    def failure(exc):
        status = (401 if isinstance(exc,Unauthenticated) else 403 if isinstance(exc,Forbidden)
                  else 404 if isinstance(exc,Missing) else 409 if isinstance(exc,Conflict)
                  else 400 if isinstance(exc,(Invalid,ValueError,TypeError,KeyError,RecursionError,OverflowError))
                  else 503)
        return JSONResponse({"detail":"review unavailable"},status_code=status)

    @app.post(PATH,include_in_schema=False)
    async def submit(request: Request, project_id: str, assessment_id: str):
        try:
            challenges = request.headers.getlist("x-supervoid-challenge")
            auth = request.headers.getlist("authorization")
            require(request.scope["scheme"]=="https" and not request.query_params
                    and len(auth)==1 and auth[0].startswith("Bearer ")
                    and len(challenges)==1 and re.fullmatch("[0-9a-f]{64}",challenges[0])
                    and request.headers.getlist("content-type")==["application/json"]
                    and not request.headers.getlist("content-encoding"))
            raw = bytearray()
            async for chunk in request.stream():
                require(len(raw)+len(chunk)<=LIMIT)
                raw.extend(chunk)
            packet = _json_document(bytes(raw))
            require(type(packet) is dict and canonical(packet)==raw)
            receipt = await run_in_threadpool(transact,request,project_id,assessment_id,packet=packet)
            return dict(challenge=challenges[0],receipt=receipt)
        except Exception as exc:
            return failure(exc)

    @app.get(PATH,include_in_schema=False)
    def history(request: Request, project_id: str, assessment_id: str):
        try:
            require(not request.query_params or (set(request.query_params)=={"after"}
                    and len(request.query_params.getlist("after"))==1))
            return transact(request,project_id,assessment_id,after=request.query_params.get("after"))
        except Exception as exc:
            return failure(exc)
