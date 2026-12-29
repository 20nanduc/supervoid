"""Test-only SQLite assessment repository using the existing project fixture.

Neither this fixture nor its simulated catalog establishes authentication,
production storage, assessed applicability or execution authority.
"""
from supervoid_engine_backend.assessments import Assessment
from supervoid_engine_backend.projects import Conflict, Missing

SCHEMA = """
CREATE TABLE fixture_objective (
 objective_id TEXT NOT NULL, revision TEXT NOT NULL,
 selectable INTEGER NOT NULL CHECK(selectable IN (0,1)),
 PRIMARY KEY(objective_id,revision));
CREATE TABLE fixture_assessment (
 assessment_id TEXT PRIMARY KEY, organization_id TEXT NOT NULL,
 project_id TEXT NOT NULL, creator_id TEXT NOT NULL, request_id TEXT NOT NULL,
 name TEXT NOT NULL, objective_id TEXT NOT NULL, revision TEXT NOT NULL,
 created_at TEXT NOT NULL,
 UNIQUE(organization_id,project_id,creator_id,request_id),
 FOREIGN KEY(organization_id,project_id) REFERENCES project(organization_id,project_id),
 FOREIGN KEY(objective_id,revision) REFERENCES fixture_objective(objective_id,revision));
"""


class FixtureAssessments:
    def __init__(self, projects):
        self.projects = projects

    def install_fixture_schema(self):
        # Only on an owned, disposable test DB; never import in application runtime.
        with self.projects.connection() as db:
            db.executescript(SCHEMA)

    def eligible(self, principal, project_id, objective_id, revision):
        with self.projects.connection() as db:
            return db.execute("""SELECT 1 FROM project_member m CROSS JOIN fixture_objective o
                WHERE m.organization_id=? AND m.user_id=? AND m.project_id=?
                AND o.objective_id=? AND o.revision=? AND o.selectable=1""",
                (principal.organization_id, principal.user_id, project_id, objective_id, revision)).fetchone() == (1,)

    def create(self, principal, command, candidate):
        with self.projects.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            member = db.execute("""SELECT role FROM project_member
                WHERE organization_id=? AND project_id=? AND user_id=?""",
                (principal.organization_id, candidate.project_id, principal.user_id)).fetchone()
            if member is None:
                raise Missing("assessment not found")
            if member != ("owner",):
                raise PermissionError("access denied")
            eligible = db.execute("""SELECT selectable FROM fixture_objective
                WHERE objective_id=? AND revision=?""",
                (command.objective_id,command.objective_revision)).fetchone()
            if eligible != (1,):
                raise ValueError("objective unavailable")
            existing = db.execute("""SELECT assessment_id,project_id,name,objective_id,revision,created_at
                FROM fixture_assessment WHERE organization_id=? AND project_id=?
                AND creator_id=? AND request_id=?""",
                (principal.organization_id,candidate.project_id,principal.user_id,command.request_id)).fetchone()
            if existing:
                record = Assessment(*existing)
                if (record.name, record.objective_id, record.objective_revision) != (
                    command.name,command.objective_id,command.objective_revision):
                    raise Conflict("request conflict")
                return record, False
            db.execute("""INSERT INTO fixture_assessment VALUES (?,?,?,?,?,?,?,?,?)""",
                (candidate.assessment_id,principal.organization_id,candidate.project_id,principal.user_id,
                 command.request_id,candidate.name,candidate.objective_id,candidate.objective_revision,
                 candidate.created_at))
            return candidate, True

    def get(self, principal, project_id, assessment_id):
        with self.projects.connection() as db:
            row = db.execute("""SELECT a.assessment_id,a.project_id,a.name,a.objective_id,a.revision,a.created_at
                FROM fixture_assessment a JOIN project_member m
                ON a.organization_id=m.organization_id AND a.project_id=m.project_id
                WHERE a.organization_id=? AND a.project_id=? AND a.assessment_id=? AND m.user_id=?""",
                (principal.organization_id,project_id,assessment_id,principal.user_id)).fetchone()
            return Assessment(*row) if row else None

    def list(self, principal, project_id, after, limit):
        with self.projects.connection() as db:
            db.execute("BEGIN")
            member = db.execute("""SELECT 1 FROM project_member
                WHERE organization_id=? AND project_id=? AND user_id=?""",
                (principal.organization_id, project_id, principal.user_id)).fetchone()
            if member is None:
                raise Missing("assessment not found")
            rows = db.execute("""SELECT assessment_id,project_id,name,objective_id,revision,created_at
                FROM fixture_assessment WHERE organization_id=? AND project_id=?
                AND (? IS NULL OR assessment_id>?) ORDER BY assessment_id LIMIT ?""",
                (principal.organization_id,project_id,after,after,limit)).fetchall()
            return [Assessment(*row) for row in rows]
