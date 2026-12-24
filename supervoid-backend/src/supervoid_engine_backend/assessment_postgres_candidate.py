"""Unwired PostgreSQL repository candidate for disposable qualification only.

Not connected to the platform, not a migration and not a grant of authority.
An injected connection factory must return a new idle psycopg connection.
Authenticate upstream. The two sv_candidate_* tables must exist beforehand.
"""
from contextlib import closing
from datetime import datetime, timezone
from uuid import UUID

from .assessments import Assessment, NewAssessment
from .projects import HumanPrincipal, Conflict, Invalid, Missing, uuid4_text


class ObjectiveUnavailable(ValueError):
    pass


class PostgresAssessmentCandidate:
    def __init__(self, connect, *, acknowledge_disposable_identity_risk=False):
        # The caller can assert an arbitrary actor. Require an explicit opt-in
        # even in a disposable test; this is not a security or production grant.
        if acknowledge_disposable_identity_risk is not True:
            raise ValueError("unbound actor identity: disposable tests only")
        if not callable(connect):
            raise ValueError("connection factory required")
        self._connect = connect

    @staticmethod
    def _principal(principal):
        if type(principal) is not HumanPrincipal:
            raise Invalid("human principal required")

    @staticmethod
    def _record(row):
        if row is None:
            return None
        timestamp = row[5]
        if not isinstance(timestamp, datetime) or timestamp.tzinfo is None:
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
        org, project, user = map(UUID, (principal.organization_id, candidate.project_id, principal.user_id))
        request, assessment = map(UUID, (command.request_id, candidate.assessment_id))
        # READ COMMITTED: row locks serialize role/catalog updates with creation.
        # No connection is accepted from the target application.
        with closing(self._connect()) as conn:
            try:
                with conn.cursor() as cur:
                    cur.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED", ())
                    cur.execute("""SELECT role FROM project_member
                        WHERE organization_id=%s AND project_id=%s AND user_id=%s FOR SHARE""",
                        (org, project, user))
                    if cur.fetchone() != ("owner",):
                        raise Missing("assessment not found")
                    cur.execute("""SELECT selectable FROM sv_candidate_objective
                        WHERE objective_id=%s AND revision=%s FOR SHARE""",
                        (command.objective_id, command.objective_revision))
                    if cur.fetchone() != (True,):
                        raise ObjectiveUnavailable("objective unavailable")
                    cur.execute("""INSERT INTO sv_candidate_assessment
                        (assessment_id,organization_id,project_id,creator_id,request_id,
                         name,objective_id,revision,created_at)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                        ON CONFLICT (organization_id,project_id,creator_id,request_id)
                        DO NOTHING RETURNING assessment_id,project_id,name,objective_id,revision,created_at""",
                        (assessment,org,project,user,request,candidate.name,candidate.objective_id,
                         candidate.objective_revision,datetime.fromisoformat(candidate.created_at)))
                    row = cur.fetchone()
                    if row is not None:
                        result = self._record(row), True
                    else:
                        cur.execute("""SELECT assessment_id,project_id,name,objective_id,revision,created_at
                            FROM sv_candidate_assessment WHERE organization_id=%s AND project_id=%s
                            AND creator_id=%s AND request_id=%s""", (org,project,user,request))
                        previous = self._record(cur.fetchone())
                        if previous is None:
                            raise Invalid("idempotency record unavailable")
                        if (previous.name,previous.objective_id,previous.objective_revision) != (
                                command.name,command.objective_id,command.objective_revision):
                            raise Conflict("request conflict")
                        result = previous, False
                conn.commit()
                return result
            except BaseException:
                conn.rollback()
                raise

    def get(self, principal, project_id, assessment_id):
        self._principal(principal)
        uuid4_text(project_id)
        uuid4_text(assessment_id)
        org, project, user, assessment = map(UUID, (
            principal.organization_id,project_id,principal.user_id,assessment_id))
        with closing(self._connect()) as conn:
            try:
                with conn.cursor() as cur:
                    cur.execute("""SELECT a.assessment_id,a.project_id,a.name,a.objective_id,a.revision,a.created_at
                        FROM sv_candidate_assessment a JOIN project_member m
                        ON a.organization_id=m.organization_id AND a.project_id=m.project_id
                        WHERE a.organization_id=%s AND a.project_id=%s
                          AND m.user_id=%s AND a.assessment_id=%s""",
                        (org,project,user,assessment))
                    result = self._record(cur.fetchone())
                conn.commit()
                return result
            except BaseException:
                conn.rollback()
                raise
