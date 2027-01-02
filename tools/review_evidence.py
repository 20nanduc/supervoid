"""Separate opt-in signed receipt profiles. No execution route or network enrollment."""
from pathlib import Path
import secrets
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


def _current_scope(db,p,project,assessment,instance):
    row = db.execute("""SELECT a.assessment_id,a.project_id,a.name,a.objective_id,a.revision,a.created_at
        FROM fixture_assessment a JOIN project_member m USING(organization_id,project_id)
        JOIN fixture_objective o ON a.objective_id=o.objective_id AND a.revision=o.revision
        WHERE a.organization_id=? AND a.project_id=? AND a.assessment_id=?
        AND a.creator_id=? AND m.user_id=? AND m.role='owner' AND a.objective_id='AE-OBJ-001'
        AND a.revision='v1' AND o.selectable=1""",
        (p.organization_id,project,assessment,p.user_id,p.user_id)).fetchone()
    if not row:
        raise Missing("review unavailable")
    return binding(Assessment(*row).public(),_digest([p.organization_id,p.user_id,project]),instance)


def _prepare(projects, human, catalog, certificate, policy_path, *, application_pin, registration_key,
             current_owner=None):
    """Only the explicitly provisioned, pinned profile may write to this workspace."""
    instance = installation(certificate)
    policy = _json_document(read_local(policy_path))
    application = application_pin is not None
    evaluate,validate = report,validate_request
    if application:
        require(registration_key is not None)
        from supervoid import application_review as protocol
        protocol.trusted(policy,application_pin,active=True)
        evaluate,validate = protocol.report,protocol.validate_request
    else:
        validate_policy(policy)
    strict = application and policy["profile"]==protocol.lifecycle.PROFILE
    policy_id = _digest(policy)
    with projects.connection() as db:
        version, = db.execute("PRAGMA user_version").fetchone()
        require(version in (3,4,5,6) if application else version in (2,3,4,5,6))
        require(not strict or version>=4)
        if strict and "authority_key" in policy:
            require(version==6)
        require(db.execute("SELECT transport FROM synthetic_installation").fetchone()==(instance,))
        require(db.execute("SELECT 1 FROM project WHERE project_id=?",(policy["project_id"],)).fetchone()==(1,))
        if current_owner is not None:
            require(application and strict and version>=5)
            require(_digest(catalog.get("AE-OBJ-001","v1"))==CARD)
            live = _current_scope(db,current_owner,policy["project_id"],policy["assessment_id"],instance)
            require(all(policy[k]==value for k,value in live.items()))

    def transact(request, project, assessment, *, packet=None, after=None):
        control = application and packet is not None and set(packet)=={"action","request","registration"}
        recover = application and packet is not None and packet.get("action")=="recover-report"
        writing = packet is not None and not recover and not (control and packet["action"] in ("status","inspect"))
        p = human.authenticate(request.headers.getlist("authorization"),
                               "projects:write" if writing else "projects:read")
        uuid4_text(project)
        uuid4_text(assessment)
        if after is not None:
            uuid4_text(after)
        if project!=policy["project_id"] or (application and assessment!=policy["assessment_id"]):
            raise Missing("review unavailable")
        require(_digest(catalog.get("AE-OBJ-001","v1"))==CARD)
        with projects.connection() as db:
            db.execute("BEGIN IMMEDIATE" if writing else "BEGIN")
            # Re-read the independently provisioned policy. Removal or drift disables intake.
            require(_digest(_json_document(read_local(policy_path)))==policy_id)
            if application:
                protocol.trusted(policy,application_pin,active=True)
            scope = _current_scope(db,p,project,assessment,instance)
            if application:
                # An original installation can display its own history. Restored
                # copies can only replay history bound to the archived key.
                require(all(scope[k]==policy[k] for k in protocol.SCOPE if k!="installation_sha256"))
            def registration(body):
                run_id = body["run_id"]
                registered = db.execute("""SELECT assessment_id,owner,policy,request_hash,registered_at
                    FROM evidence_request WHERE run_id=?""",(run_id,)).fetchone()
                details = (assessment,p.user_id,policy_id,_digest(body))
                if registered is not None and registered[:4]!=details:
                    raise Conflict("registration conflict")
                return details,registered[4] if registered is not None else None

            def nonce(run):
                row = db.execute("SELECT nonce FROM application_registration WHERE run_id=?",(run,)).fetchone()
                require(row is not None)
                return row[0]

            def reserve(body, owner, lease, *, bound_at=None):
                # A reservation only binds passive records. Never recycle
                # identifiers from a cancelled, expired or quarantined review.
                run = body["run_id"]
                details = lease["statement"]
                approval = owner["statement"]
                fields = (details["lease_id"],_digest(lease))
                rows = [(approval["instances"][role], details["stores"][role],
                         approval[role]["execution_id"], run, role) for role in ("editor","reporter")]
                previous = db.execute("SELECT lease_id,lease_hash,bound_at FROM observation_lease WHERE run_id=?",
                                      (run,)).fetchone()
                if previous is None:
                    require(bound_at is None)
                    now = int(time.time())
                    if db.execute("SELECT 1 FROM observation_lease WHERE lease_id=? OR lease_hash=?",fields).fetchone():
                        raise Conflict("lease replay")
                    for item in rows:
                        if db.execute("""SELECT 1 FROM observation_instance
                            WHERE instance=? OR store_hash=? OR execution=?""",item[:3]).fetchone():
                            raise Conflict("resource conflict")
                        if db.execute("""SELECT 1 FROM signed_review
                            WHERE reporter_execution=? OR editor_execution=?""",(item[2],item[2])).fetchone():
                            raise Conflict("execution replay")
                    db.execute("INSERT INTO observation_lease VALUES (?,?,?,?)",(run,*fields,now))
                    db.executemany("INSERT INTO observation_instance VALUES (?,?,?,?,?)",rows)
                    return now
                retained = db.execute("SELECT * FROM observation_instance WHERE run_id=? ORDER BY role",(run,)).fetchall()
                if previous[:2]!=fields or rows!=retained:
                    raise Conflict("binding mismatch")
                require(bound_at is None or bound_at==previous[2])
                return previous[2]

            def reservation(body, receipt):
                run = body["run_id"]
                row = db.execute("SELECT lease_hash,bound_at,lease_id FROM observation_lease WHERE run_id=?",
                                 (run,)).fetchone()
                instances = {r:[i,s,e] for r,i,s,e in db.execute(
                    "SELECT role,instance,store_hash,execution FROM observation_instance WHERE run_id=?",(run,))}
                captures = {}
                if version>=5:
                    captures = {r:dict(opened=o,closed=c,digest=d) for r,o,c,d in db.execute(
                        "SELECT role,opened,closed,digest FROM observation_capture WHERE run_id=?",(run,))}
                if row is None:
                    require(not instances and not captures)
                    return None
                require(set(instances)==set(protocol.ROLES))
                value = dict(lease_sha256=row[0],bound_at=row[1],
                             instances_sha256=_digest([row[2],instances]),captures=captures)
                protocol.lifecycle.inspect_reservation(body,receipt,value)
                return value

            def require_registration(document, registered, *, historical=True):
                if application:
                    issued = document["registration"]
                    require(issued["registered_at"]==registered and issued["nonce"]==nonce(document["request"]["run_id"]))
                    if strict:
                        examined = document["examiner"]["statement"]
                        reserve(document["request"],document["owner"],examined["lease"],
                                bound_at=examined["binding"]["bound_at"])
                        try:
                            current = reservation(document["request"],issued)
                            protocol.lifecycle.match_records(current,document,historical=historical)
                            if "runtime_keys" in policy:
                                from supervoid.host_runtime import match_claims
                                claims = {role:(digest,start,end) for role,digest,start,end in db.execute(
                                    "SELECT role,grant_hash,claimed,expires FROM control_claim WHERE run_id=?",
                                    (document["request"]["run_id"],))}
                                match_claims(document,current,claims)
                        except ValueError:
                            raise Conflict("incomplete or changed capture") from None

            if strict and version>=5 and writing and set(packet)=={
                    "action","request","registration","owner","lease","binding","role","digest"}:
                action,role,digest = packet["action"],packet["role"],packet["digest"]
                require(role in protocol.ROLES and action in
                        ("open-capture","close-capture","reserve-control","run","check-host"))
                body,receipt,owner,lease,bound = (packet[k] for k in
                    ("request","registration","owner","lease","binding"))
                validate(body,policy,scope=scope)
                _,registered = registration(body)
                run = body["run_id"]
                require(registered is not None and registered==receipt["registered_at"]
                        and receipt["nonce"]==nonce(run))
                details = protocol.lifecycle.verify_lease(body,receipt,policy,owner,lease,live=True)
                protocol.lifecycle.validate_binding(body,receipt,owner,lease,bound)
                reserve(body,owner,lease,bound_at=bound["bound_at"])
                now = int(time.time())
                require(bound["bound_at"]<=now<details["expires"])
                if db.execute("SELECT 1 FROM signed_review WHERE run_id=?",(run,)).fetchone():
                    raise Conflict("completed review")
                rows = {r:(opened,closed,saved) for r,opened,closed,saved in db.execute(
                    "SELECT role,opened,closed,digest FROM observation_capture WHERE run_id=?",(run,))}
                hosted = "runtime_keys" in policy
                if action=="check-host" or (hosted and action=="open-capture"):
                    from supervoid import control_grant
                    require(hosted and "origin" not in request.headers and "cookie" not in request.headers)
                    active = db.execute("SELECT grant_hash,claimed,expires FROM control_claim WHERE run_id=? AND role=?",
                                        (run,role)).fetchone()
                    require(active and active[1]<=now<active[2])
                    try:
                        grant = _json_document(read_local(Path(str(policy_path)+"."+role+".grant.json")))
                    except FileNotFoundError:
                        raise Invalid("review unavailable") from None
                    require(_digest(grant)==active[0])
                    control_grant.verify(grant,body,receipt,policy,owner,lease,bound,role)
                    if action=="check-host":
                        require(role in rows and rows[role][2]==digest
                                and (rows[role][1] is None)==(digest is None))
                        require(human.authenticate(request.headers.getlist("authorization"),"projects:write")==p)
                        return control_grant.result(body,role,*active)
                if action in ("reserve-control","run"):
                    require((action=="run")==hosted)
                    from supervoid import control_grant
                    require(version==6 and "authority_key" in policy and "origin" not in request.headers
                            and "cookie" not in request.headers and protocol.pin(digest)!="0"*64)
                    # The caller can name a digest, never supply a trust root or an approval.
                    path = Path(str(policy_path)+"."+role+".grant.json")
                    grant = _json_document(read_local(path))
                    require(_digest(grant)==digest)
                    claims = control_grant.verify(grant,body,receipt,policy,owner,lease,bound,role)
                    if role in rows or db.execute("""SELECT 1 FROM control_claim
                            WHERE (run_id=? AND role=?) OR nonce=? OR attempt=? OR grant_hash=?""",
                            (run,role,claims["nonce"],claims["attempt"],digest)).fetchone():
                        raise Conflict("control consumed")
                    if role=="editor":
                        prior = rows.get("reporter")
                        require(prior and prior[1] is not None and prior[1]<=claims["issued"])
                        require(db.execute("SELECT 1 FROM control_claim WHERE run_id=? AND role='reporter'",
                                           (run,)).fetchone())
                    require(human.authenticate(request.headers.getlist("authorization"),"projects:write")==p)
                    claimed = int(time.time())
                    require(now<=claimed and claims["issued"]<=claimed<claims["expires"])
                    db.execute("INSERT INTO control_claim VALUES (?,?,?,?,?,?,?)",
                               (run,role,claims["nonce"],claims["attempt"],digest,claimed,claims["expires"]))
                    # Recheck after the write but before commit. Any failure rolls it back.
                    require(_digest(_json_document(read_local(policy_path)))==policy_id
                            and _digest(_json_document(read_local(path)))==digest
                            and claimed<=int(time.time())<claims["expires"])
                    return control_grant.result(body,role,digest,claimed,claims["expires"])
                if action=="open-capture":
                    # BEGIN IMMEDIATE serializes this with cancellation and sync.
                    # An ambiguous start is consumed. Never infer permission to repeat it.
                    require(digest is None)
                    if role in rows or (role=="reporter" and rows):
                        raise Conflict("capture already claimed")
                    if role=="editor":
                        prior = rows.get("reporter")
                        if not prior or prior[1] is None or prior[1]>now:
                            raise Conflict("missing reporter capture")
                    db.execute("INSERT INTO observation_capture(run_id,role,opened) VALUES (?,?,?)",
                               (run,role,now))
                else:
                    require(protocol.pin(digest)!="0"*64)
                    if role not in rows:
                        raise Conflict("missing capture")
                    opened,closed,saved = rows[role]
                    require(opened<=now)
                    if closed is None:
                        require(db.execute("""UPDATE observation_capture SET closed=?,digest=?
                            WHERE run_id=? AND role=? AND closed IS NULL""",
                            (now,digest,run,role)).rowcount==1)
                    elif saved!=digest:
                        raise Conflict("capture mismatch")
                return dict(action=action,role=role,run_id=run,binding_sha256=_digest(bound),
                            digest=digest,execution_authorized=False,security_verdict=None)

            if strict and writing and set(packet)=={"action","request","registration","owner","lease"}:
                body,receipt,owner,lease = (packet[k] for k in ("request","registration","owner","lease"))
                require(packet["action"]=="bind")
                validate(body,policy,scope=scope)
                _,registered = registration(body)
                require(registered is not None and registered==receipt["registered_at"]
                        and receipt["nonce"]==nonce(body["run_id"]))
                protocol.lifecycle.verify_lease(body,receipt,policy,owner,lease,live=True)
                if db.execute("SELECT 1 FROM signed_review WHERE run_id=?",(body["run_id"],)).fetchone():
                    raise Conflict("completed review")
                bound = reserve(body,owner,lease)
                return protocol.lifecycle.sign_binding(body,receipt,owner,lease,bound,registration_key)

            if control:
                action,body,receipt = packet["action"],packet["request"],packet["registration"]
                require(action in ("status","cancel") or (strict and action=="inspect"))
                validate(body,policy,scope=scope)
                protocol.validate_receipt(body,receipt)
                _,registered = registration(body)
                require(registered is not None and registered==receipt["registered_at"])
                run = body["run_id"]
                saved = nonce(run)
                # A cancelled registration retains its unique run and request.
                # The v3 nonce column is 64 characters. An exclamation mark is
                # outside the hex alphabet of every admissible receipt.
                retired = "!"+_digest(["cancelled-v1",receipt])[:63]
                require(saved in (retired,receipt["nonce"]))
                existing = db.execute("""SELECT report_hash,packet,reporter_execution,editor_execution,
                         assessment_id,owner,policy,request_hash
                    FROM signed_review WHERE run_id=?""",(run,)).fetchone()
                report_hash = None
                if existing is not None:
                    if action=="cancel":
                        raise Conflict("completed review")
                    report_hash,raw,reporter,editor = existing[:4]
                    require(existing[4:]==(assessment,p.user_id,policy_id,_digest(body)))
                    document = _json_document(raw)
                    require(saved!=retired and canonical(document)==raw and document["request"]==body
                            and document["registration"]==receipt)
                    result = evaluate(document,policy,scope=scope)
                    require_registration(document,registered)
                    summary = result["summary"]
                    require(_digest(result)==report_hash and summary["reporter"]["execution_id"]==reporter
                            and summary["editor"]["execution_id"]==editor)
                    state = "synchronized"
                elif saved==retired:
                    state = "cancelled"
                elif action=="cancel":
                    require(db.execute("""UPDATE application_registration SET nonce=?
                        WHERE run_id=? AND nonce=?""",(retired,run,saved)).rowcount==1)
                    state = "cancelled"
                else:
                    state = "window-closed" if int(time.time())>=body["valid_until"] else "pending"
                result = protocol.review_status(body,receipt,state,report_hash)
                if action=="inspect":
                    result["reservation"] = reservation(body,receipt)
                    if "authority_key" in policy:
                        from supervoid import control_grant
                        result["claims"] = {r:control_grant.result(body,r,h,t,e) for r,h,t,e in db.execute(
                            "SELECT role,grant_hash,claimed,expires FROM control_claim WHERE run_id=?",(run,))}
                return result

            if writing and set(packet)=={"registration"}:
                body = packet["registration"]
                validate(body,policy,scope=scope)
                details,registered = registration(body)
                now = int(time.time())
                require(body["created"]<=now<body["valid_until"])
                if registered is None:
                    if strict:
                        require("planning" in policy)
                        protocol.review_plan.current_inventory(policy)
                    registered = now
                    db.execute("INSERT INTO evidence_request VALUES (?,?,?,?,?,?)",
                               (body["run_id"],*details,registered))
                    if application:
                        db.execute("INSERT INTO application_registration VALUES (?,?)",
                                   (body["run_id"],secrets.token_hex(32)))
                require(body["created"]<=registered<=now)
                if application:
                    saved = nonce(body["run_id"])
                    if saved.startswith("!"):
                        raise Conflict("cancelled registration")
                    return protocol.issue_registration(body,registered,saved,registration_key)
                return dict(project_id=project,assessment_id=assessment,run_id=body["run_id"],
                            request_sha256=details[3],registered_at=registered,execution_authorized=False)
            if writing:
                result = evaluate(packet,policy,scope=scope)
                summary = result["summary"]
                run, digest = summary["run_id"],_digest(result)
                _,registered = registration(packet["request"])
                if registered is None:
                    raise Conflict("unregistered request")
                require(packet["request"]["created"]<=registered<=packet["owner"]["statement"]["approved_at"])
                previous = db.execute("SELECT * FROM signed_review WHERE run_id=?",(run,)).fetchone()
                require_registration(packet,registered,historical=previous is not None)
                ids = (summary["reporter"]["execution_id"],summary["editor"]["execution_id"])
                values = (run,assessment,p.user_id,policy_id,summary["request_sha256"],*ids,digest,canonical(packet))
                if previous is None:
                    if version>=4 and db.execute("""SELECT 1 FROM observation_instance
                        WHERE execution IN (?,?) AND run_id<>?""",(*ids,run)).fetchone():
                        raise Conflict("execution already reserved")
                    if db.execute("""SELECT 1 FROM signed_review WHERE reporter_execution IN (?,?)
                            OR editor_execution IN (?,?) OR request_hash=?""",(*ids,*ids,values[4])).fetchone():
                        raise Conflict("submission conflict")
                    db.execute("INSERT INTO signed_review VALUES (?,?,?,?,?,?,?,?,?)",values)
                elif previous!=values:
                    raise Conflict("submission conflict")
                return dict(project_id=project,assessment_id=assessment,run_id=run,
                            report_sha256=digest,evidence_sha256=summary["evidence_sha256"])
            def verified_record(row, *, archive=False):
                run,digest,raw,plan,reporter,editor = row
                saved = _json_document(raw)
                # A restore has a new TLS key. Permit reading the retained record only.
                archived = saved["request"]["installation_sha256"]
                require(archive or archived==instance)
                result = evaluate(saved,policy,scope=scope|{"installation_sha256":archived})
                summary = result["summary"]
                _,registered = registration(saved["request"])
                require(registered is not None and saved["request"]["created"]<=registered
                        <=saved["owner"]["statement"]["approved_at"])
                require_registration(saved,registered)
                require(canonical(saved)==raw and _digest(result)==digest and summary["run_id"]==run
                        and summary["request_sha256"]==plan and summary["reporter"]["execution_id"]==reporter
                        and summary["editor"]["execution_id"]==editor)
                return saved,summary,archived

            if recover:
                # Only an authenticated CLI may retrieve an exact synchronized
                # packet. A browser session or restored installation cannot.
                require(set(packet)=={"action","run_id","report_sha256","policy_sha256"}
                        and "origin" not in request.headers and "cookie" not in request.headers)
                uuid4_text(packet["run_id"])
                protocol.pin(packet["report_sha256"])
                if policy["installation_sha256"]!=instance or packet["policy_sha256"]!=policy_id:
                    raise Missing("review unavailable")
                row = db.execute("""SELECT run_id,report_hash,packet,request_hash,reporter_execution,editor_execution
                    FROM signed_review WHERE assessment_id=? AND owner=? AND policy=?
                    AND run_id=? AND report_hash=?""",
                    (assessment,p.user_id,policy_id,packet["run_id"],packet["report_sha256"])).fetchone()
                if row is None:
                    raise Missing("review unavailable")
                saved,_,_ = verified_record(row)
                return dict(packet=saved,report_sha256=row[1])

            rows = db.execute("""SELECT run_id,report_hash,packet,request_hash,reporter_execution,editor_execution
                FROM signed_review WHERE assessment_id=? AND owner=? AND policy=?
                AND (? IS NULL OR run_id>?) ORDER BY run_id LIMIT 26""",
                (assessment,p.user_id,policy_id,after,after)).fetchall()
            items = []
            for row in rows[:25]:
                _,summary,archived = verified_record(row,archive=True)
                digest = row[1]
                items.append(dict(summary=summary,report_sha256=digest,prior_installation=archived!=instance))
            return dict(items=items,next_after=rows[24][0] if len(rows)>25 else None)

    return transact,(policy["project_id"],policy.get("assessment_id"))


def attach_reviews(app, projects, human, catalog, certificate, policy_path, *, application_pin=None,
                   registration_key=None, current_owner=None):
    """Register routes before serving. Only the private launcher can supply a policy."""
    deferred = current_owner is not None
    application = deferred or application_pin is not None
    path = PATH.replace("/evidence-reviews","/application-reviews") if application else PATH
    active = None
    if deferred:
        require(policy_path is None and application_pin is None and registration_key is not None)
    else:
        active,_ = _prepare(projects,human,catalog,certificate,policy_path,
                            application_pin=application_pin,registration_key=registration_key)

    def activate(path, pin):
        # The launcher is the only writer. Publish one fully validated handler.
        # Never replace the policy for a running session, even after expiry.
        nonlocal active
        require(deferred and active is None and pin is not None)
        handler,scope = _prepare(projects,human,catalog,certificate,path,application_pin=pin,
                                 registration_key=registration_key,current_owner=current_owner)
        active = handler
        return scope

    def transact(*args,**kwargs):
        if active is None:
            raise Missing("review unavailable")
        return active(*args,**kwargs)

    def failure(exc):
        status = (401 if isinstance(exc,Unauthenticated) else 403 if isinstance(exc,Forbidden)
                  else 404 if isinstance(exc,Missing) else 409 if isinstance(exc,Conflict)
                  else 400 if isinstance(exc,(Invalid,ValueError,TypeError,KeyError,RecursionError,OverflowError))
                  else 503)
        return JSONResponse({"detail":"review unavailable"},status_code=status)

    @app.post(path,include_in_schema=False)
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
            return JSONResponse(dict(challenge=challenges[0],receipt=receipt),
                                headers={"Cache-Control":"no-store"})
        except Exception as exc:
            return failure(exc)

    @app.get(path,include_in_schema=False)
    def history(request: Request, project_id: str, assessment_id: str):
        try:
            require(not request.query_params or (set(request.query_params)=={"after"}
                    and len(request.query_params.getlist("after"))==1))
            return transact(request,project_id,assessment_id,after=request.query_params.get("after"))
        except Exception as exc:
            return failure(exc)

    return activate if deferred else None


def attach_compatibility(app, projects, human, catalog, certificate):
    """Ephemeral advisory display only. No source, names, hints or approval records."""
    from collections import OrderedDict
    from threading import Lock
    path = PATH.replace("evidence-reviews","compatibility")
    instance = installation(certificate)
    recent = OrderedDict()
    lock = Lock()

    def transfer(request, project, assessment, packet=None):
        permission = "projects:write" if packet is not None else "projects:read"
        auth = request.headers.getlist("authorization")
        p = human.authenticate(auth,permission)
        uuid4_text(project)
        uuid4_text(assessment)
        require(not request.query_params and _digest(catalog.get("AE-OBJ-001","v1"))==CARD)
        with projects.connection() as db, lock:
            db.execute("BEGIN IMMEDIATE" if packet is not None else "BEGIN")
            scope = _current_scope(db,p,project,assessment,instance)
            key = _digest(scope)
            require(human.authenticate(auth,permission)==p)
            now = int(time.time())
            if packet is None:
                view = recent.get(key)
                if view and view["expires"]<=now:
                    del recent[key]
                    view = None
                return dict(project_id=project,assessment_id=assessment,summary=view)
            require(type(packet) is dict and set(packet)=={"scope_sha256","summary"}
                    and packet["scope_sha256"]==key)
            view = packet["summary"]
            require(type(view) is dict and set(view)=={"pattern","applicability","missing","expires",
                    "snapshot","expectation_checked","execution_authorized","security_verdict"})
            require(view["pattern"] in ("candidate","different-resource","unresolved","partial","conflicting")
                    and view["applicability"] in ("applicable","not_applicable","undetermined","conflicting")
                    and type(view["expectation_checked"]) is bool
                    and view["execution_authorized"] is False and view["security_verdict"] is None
                    and type(view["expires"]) is int and now<view["expires"]<=now+600
                    and re.fullmatch("[a-f0-9]{64}",view["snapshot"]))
            missing = view["missing"]
            require(type(missing) is list and missing==sorted(set(missing))
                    and set(missing)<={"request","review-change","review-readback","boundary-evidence"})
            if view["applicability"]=="applicable":
                require(view["expectation_checked"] and view["pattern"]=="candidate" and not missing)
            recent[key] = view
            recent.move_to_end(key)
            if len(recent)>128:
                recent.popitem(last=False)
            return dict(summary_sha256=_digest(view))

    @app.post(path,include_in_schema=False)
    async def store_summary(request: Request, project_id: str, assessment_id: str):
        try:
            nonce, = request.headers.getlist("x-supervoid-challenge")
            auth, = request.headers.getlist("authorization")
            require(request.scope["scheme"]=="https" and auth.startswith("Bearer ")
                    and re.fullmatch("[a-f0-9]{64}",nonce)
                    and request.headers.getlist("content-type")==["application/json"]
                    and not request.headers.getlist("content-encoding"))
            raw = bytearray()
            async for chunk in request.stream():
                require(len(raw)+len(chunk)<=2048)
                raw.extend(chunk)
            packet = _json_document(bytes(raw))
            require(canonical(packet)==raw)
            receipt = await run_in_threadpool(transfer,request,project_id,assessment_id,packet)
            return JSONResponse(dict(challenge=nonce,receipt=receipt),headers={"Cache-Control":"no-store"})
        except (Invalid,ValueError,TypeError,KeyError,Missing,Forbidden,Unauthenticated):
            return JSONResponse({"detail":"Compatibility unavailable"},status_code=403)

    @app.get(path,include_in_schema=False)
    def get_summary(request: Request, project_id: str, assessment_id: str):
        try:
            data = transfer(request,project_id,assessment_id)
            return JSONResponse(data,headers={"Cache-Control":"no-store"})
        except (Invalid,ValueError,TypeError,KeyError,Missing,Forbidden,Unauthenticated):
            return JSONResponse({"detail":"Compatibility unavailable"},status_code=403)
