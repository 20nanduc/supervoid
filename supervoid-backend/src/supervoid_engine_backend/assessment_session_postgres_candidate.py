"""Disposable session-bound assessment repository experiment.

The injected trusted connection factory receives an already authenticated
HumanPrincipal and must return a new idle PostgreSQL connection. This module
checks the database session's independently mapped identity on that *same*
transaction before each operation. It is not a credential broker, a production
migration, or a guarantee against compromise of the application or factory.
"""
import json
from contextlib import closing
from datetime import datetime, timezone
from enum import IntEnum
from hashlib import sha256
from uuid import UUID

from .assessment_postgres_candidate import ObjectiveUnavailable
from .assessments import Assessment, NewAssessment, LabAttempt
from .projects import Conflict, HumanPrincipal, Invalid, Missing, uuid4_text


class AssessmentConnectionUnavailable(RuntimeError):
    """The candidate connection cannot safely start an assessment transaction."""


class SessionBoundAssessmentCandidate:
    def __init__(self, connect, *, acknowledge_disposable_identity_risk=False):
        if acknowledge_disposable_identity_risk is not True:
            raise ValueError("session identity experiment: disposable tests only")
        if not callable(connect):
            raise ValueError("connection factory required")
        self._connect = connect

    @staticmethod
    def _require_idle_connection(conn):
        """Reject unsuitable psycopg-style connections before issuing SQL.

        The factory must still provide exclusive ownership of a new connection;
        inspecting connection properties cannot prove that promise or prevent
        a malicious factory from changing state after this check.
        """
        try:
            mode = conn.autocommit
            closed = conn.closed
            broken = conn.broken
            status = conn.info.transaction_status
        except Exception:
            raise AssessmentConnectionUnavailable("unsuitable database connection") from None
        if (mode is not False or closed is not False or broken is not False or
                not (type(status) is int or isinstance(status, IntEnum)) or int(status) != 0):
            raise AssessmentConnectionUnavailable("unsuitable database connection")

    @staticmethod
    def _identity(cur, principal):
        cur.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED", ())
        cur.execute("SELECT organization_id,user_id FROM public.sv_candidate_session_identity()", ())
        row = cur.fetchone()
        if row is None:
            raise Missing("assessment not found")
        if not isinstance(row, tuple) or len(row) != 2:
            raise Invalid("invalid database identity")
        try:
            actual = tuple(UUID(str(value)) for value in row)
        except (ValueError, TypeError, AttributeError):
            raise Invalid("invalid database identity") from None
        if actual != (UUID(principal.organization_id), UUID(principal.user_id)):
            raise Missing("assessment not found")

    @staticmethod
    def _principal(principal):
        if type(principal) is not HumanPrincipal:
            raise Invalid("human principal required")

    @staticmethod
    def _record(row):
        if not isinstance(row, tuple) or len(row) != 6:
            raise Invalid("invalid database record")
        timestamp = row[5]
        if not isinstance(timestamp, datetime) or timestamp.tzinfo is None or timestamp.utcoffset() is None:
            raise Invalid("invalid database record")
        return Assessment(str(row[0]), str(row[1]), row[2], row[3], row[4],
                          timestamp.astimezone(timezone.utc).isoformat(timespec="milliseconds"))

    def create(self, principal, command, candidate):
        self._principal(principal)
        if type(command) is not NewAssessment or type(candidate) is not Assessment:
            raise Invalid("invalid assessment")
        if (candidate.name, candidate.objective_id, candidate.objective_revision) != (
                command.name, command.objective_id, command.objective_revision):
            raise Invalid("invalid assessment")
        with closing(self._connect(principal)) as conn:
            self._require_idle_connection(conn)
            try:
                with conn.cursor() as cur:
                    self._identity(cur, principal)
                    cur.execute("SELECT * FROM public.sv_candidate_create_for_session(%s,%s,%s,%s,%s,%s,%s)",
                        (UUID(candidate.project_id), UUID(command.request_id), UUID(candidate.assessment_id),
                         candidate.name, candidate.objective_id, candidate.objective_revision,
                         datetime.fromisoformat(candidate.created_at)))
                    row = cur.fetchone()
                    if not isinstance(row, tuple) or len(row) != 7:
                        raise Invalid("invalid database result")
                    if row[0] == "not_found":
                        raise Missing("assessment not found")
                    if row[0] == "unavailable":
                        raise ObjectiveUnavailable("objective unavailable")
                    if row[0] == "conflict":
                        raise Conflict("request conflict")
                    if row[0] not in ("created", "replayed"):
                        raise Invalid("invalid database result")
                    record = self._record(row[1:])
                    if (record.project_id != candidate.project_id or
                        (record.name, record.objective_id, record.objective_revision) !=
                            (candidate.name, candidate.objective_id, candidate.objective_revision) or
                        (row[0] == "created" and record.assessment_id != candidate.assessment_id)):
                        raise Invalid("invalid database result")
                    result = (record, row[0] == "created")
                conn.commit()
                return result
            except BaseException:
                conn.rollback()
                raise

    def get(self, principal, project_id, assessment_id):
        self._principal(principal)
        uuid4_text(project_id)
        uuid4_text(assessment_id)
        with closing(self._connect(principal)) as conn:
            self._require_idle_connection(conn)
            try:
                with conn.cursor() as cur:
                    self._identity(cur, principal)
                    cur.execute("SELECT * FROM public.sv_candidate_get_for_session(%s,%s)",
                                (UUID(project_id), UUID(assessment_id)))
                    row = cur.fetchone()
                    result = None if row is None else self._record(row)
                    if result is not None and (result.project_id != project_id or
                                               result.assessment_id != assessment_id):
                        raise Invalid("invalid database result")
                conn.commit()
                return result
            except BaseException:
                conn.rollback()
                raise

    def list(self, principal, project_id, after, limit):
        self._principal(principal)
        uuid4_text(project_id)
        if after is not None:
            uuid4_text(after)
        if type(limit) is not int or not 1 <= limit <= 101:
            raise Invalid("invalid page size")
        with closing(self._connect(principal)) as conn:
            self._require_idle_connection(conn)
            try:
                with conn.cursor() as cur:
                    self._identity(cur, principal)
                    cur.execute("SELECT * FROM public.sv_candidate_list_for_session(%s,%s,%s)",
                                (UUID(project_id), UUID(after) if after else None, limit))
                    rows = cur.fetchall()
                    if type(rows) is not list or len(rows) > limit:
                        raise Invalid("invalid database page")
                    if len(rows) == 1 and isinstance(rows[0], tuple) and rows[0] == ("not_found", None, None, None, None, None, None):
                        raise Missing("assessment not found")
                    records = []
                    previous = after
                    for row in rows:
                        if not isinstance(row, tuple) or len(row) != 7 or row[0] != "ok":
                            raise Invalid("invalid database page")
                        record = self._record(row[1:])
                        if record.project_id != project_id or (previous is not None and record.assessment_id <= previous):
                            raise Invalid("invalid database page")
                        records.append(record)
                        previous = record.assessment_id
                conn.commit()
                return records
            except BaseException:
                conn.rollback()
                raise

    def _review_query(self, principal, query, parameters, decode):
        self._principal(principal)
        with closing(self._connect(principal)) as conn:
            self._require_idle_connection(conn)
            try:
                with conn.cursor() as cur:
                    self._identity(cur, principal)
                    cur.execute(query, parameters)
                    result = decode(cur)
                conn.commit()
                return result
            except BaseException:
                conn.rollback()
                raise

    def eligible(self, principal, project_id, objective_id, revision):
        uuid4_text(project_id)
        def decode(cur):
            row = cur.fetchone()
            if type(row) is not tuple or len(row)!=1 or type(row[0]) is not bool:
                raise Invalid("invalid eligibility response")
            return row[0]
        return self._review_query(principal, "SELECT public.sv_candidate_eligible(%s,%s,%s)",
                                  (UUID(project_id),objective_id,revision), decode)

    def lab_attempt(self, principal, draft, command):
        if (type(draft) is not Assessment or type(command) is not LabAttempt
                or draft.objective_id!="AE-OBJ-001" or draft.objective_revision!="v1"):
            raise Invalid("invalid attempt")
        def decode(cur):
            row = cur.fetchone()
            if row == ("not_found",):
                raise Missing("assessment unavailable")
            if row == ("conflict",):
                raise Conflict("attempt conflict")
            if type(row) is not tuple or len(row)!=1:
                raise Invalid("invalid attempt receipt")
            return command.receipt(row[0])["state"]
        return self._review_query(principal,
            "SELECT public.sv_candidate_step_lab(%s,%s,%s,%s,%s,%s,%s,%s)",
            (UUID(draft.project_id), UUID(draft.assessment_id), UUID(command.attempt_id),
             command.plan_sha256, command.draft_sha256, command.created, command.action,
             command.reference_sha256), decode)

    def submit_lab(self, principal, draft, item):
        if (type(draft) is not Assessment or type(item) is not dict
                or item.get("project_id") != draft.project_id or item.get("assessment_id") != draft.assessment_id
                or draft.objective_id != "AE-OBJ-001" or draft.objective_revision != "v1"):
            raise Invalid("invalid reference")
        def decode(cur):
            row = cur.fetchone()
            if row == ("conflict",):
                raise Conflict("run conflict")
            if row == ("not_found",):
                raise Missing("assessment unavailable")
            if row != ("accepted",):
                raise Invalid("invalid receipt")
            return dict(item)
        return self._review_query(principal,
            "SELECT public.sv_candidate_submit_lab(%s,%s,%s,%s,%s,%s,%s,%s)",
            (UUID(draft.project_id),UUID(draft.assessment_id),UUID(uuid4_text(item["run_id"])),
             item["draft_sha256"],item["plan_sha256"],item["report_sha256"],item["reported_control"],
             json.dumps(item,sort_keys=True,separators=(",",":"),allow_nan=False)),decode)

    def lab_history(self, principal, draft, after, limit):
        if (type(draft) is not Assessment or draft.objective_id != "AE-OBJ-001"
                or draft.objective_revision != "v1" or type(limit) is not int or not 1 <= limit <= 26):
            raise Invalid("invalid assessment history")
        def decode(cur):
            rows = cur.fetchall()
            if rows in ([(None,)*5],[(None,)*7]):
                raise Missing("assessment unavailable")
            if type(rows) is not list or len(rows)>limit:
                raise Invalid("invalid database page")
            items = []
            for row in rows:
                if type(row) is not tuple or len(row) not in (5,7):
                    raise Invalid("invalid reference row")
                run,source,plan,report,control = row[:5]
                item = dict(schema_version=1,mode="synthetic-review-reference",project_id=draft.project_id,
                    assessment_id=draft.assessment_id,run_id=uuid4_text(str(run)),objective_id=draft.objective_id,
                    revision=draft.objective_revision,draft_sha256=source,plan_sha256=plan,report_sha256=report,
                    reported_control=control,provenance="owner-submitted-unverified-reference",
                    execution_authorized=False,security_verdict=None)
                if len(row)==7:
                    summary,receipt = row[5:]
                    if summary is not None:
                        if type(summary) is not dict:
                            raise Invalid("invalid summary")
                        item.update(schema_version=2,summary=summary)
                    raw = json.dumps(item,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
                    if (summary is not None or receipt is not None) and sha256(raw).hexdigest()!=receipt:
                        raise Invalid("unbound reference")
                items.append(item)
            return items
        return self._review_query(principal, "SELECT * FROM public.sv_candidate_lab_history(%s,%s,%s,%s)",
            (UUID(draft.project_id),UUID(draft.assessment_id),UUID(uuid4_text(after)) if after is not None else None,
             limit),decode)
