"""Test-only SQLite assessment repository using the existing project fixture.

Neither this fixture nor its simulated catalog establishes authentication,
production storage, assessed applicability or execution authority.
"""
import json
import time
from hashlib import sha256
from supervoid_engine_backend.assessments import Assessment
from supervoid_engine_backend.projects import Conflict, Missing

SCHEMA = """
CREATE TABLE fixture_lab_attempt (
 attempt TEXT PRIMARY KEY, assessment TEXT NOT NULL REFERENCES fixture_assessment(assessment_id),
 owner TEXT NOT NULL, plan TEXT NOT NULL UNIQUE, draft_hash TEXT NOT NULL, created INTEGER NOT NULL,
 state TEXT NOT NULL, reference TEXT UNIQUE);
CREATE TABLE fixture_lab_reference (
 run_id TEXT PRIMARY KEY, assessment_id TEXT NOT NULL REFERENCES fixture_assessment(assessment_id),
 owner TEXT NOT NULL, payload TEXT NOT NULL);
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

    @staticmethod
    def _scope(db, principal, draft):
        row = db.execute("""SELECT m.role,a.name,a.objective_id,a.revision,a.created_at,o.selectable
            FROM fixture_assessment a JOIN project_member m USING(organization_id,project_id)
            JOIN fixture_objective o USING(objective_id,revision)
            WHERE a.organization_id=? AND m.user_id=? AND a.project_id=? AND a.assessment_id=?""",
            (principal.organization_id,principal.user_id,draft.project_id,draft.assessment_id)).fetchone()
        if not row or row[1:5] != (draft.name,draft.objective_id,draft.objective_revision,draft.created_at):
            raise Missing()
        return row[0],row[5]

    def lab_admission(self, principal, draft, command):
        if command.admission_sha256 is None:
            raise Conflict()
        return self._attempt(principal,draft,command)

    def lab_attempt(self, principal, draft, command):
        if command.admission_sha256 is not None:
            raise Conflict()
        return self._attempt(principal,draft,command)

    def _attempt(self, principal, draft, command):
        # The lock is shared across connections and independent of the CLI directory.
        with self.projects.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            if self._scope(db,principal,draft) != ("owner",1):
                raise Missing()
            now = int(time.time())
            record = db.execute("""SELECT assessment,owner,plan,draft_hash,created,state,reference
                FROM fixture_lab_attempt WHERE attempt=?""", (command.attempt_id,)).fetchone()
            binding = (draft.assessment_id,principal.user_id,command.plan_sha256,command.draft_sha256,command.created)
            action = command.action
            if record is None:
                if action != "register":
                    raise Missing()
                if not now-30 <= command.created <= now:
                    raise Conflict()
                changed = db.execute("INSERT OR IGNORE INTO fixture_lab_attempt VALUES (?,?,?,?,?,?,?,NULL)",
                                     (command.attempt_id,*binding,"registered"))
                if changed.rowcount != 1:
                    raise Conflict()
                return "registered"
            if record[:5] != binding:
                raise Missing()
            state, receipt = record[5:]
            if state not in ("cancelled","complete") and not command.created <= now < command.created+300:
                if action != "status" or command.admission_sha256 is not None:
                    raise Conflict()
                return "expired"
            # A tagged value exists only during a live stage. Complete reports
            # retain the original 64-character reference format.
            admission = "native:"+command.admission_sha256 if command.admission_sha256 else None
            if action=="status" and admission is not None and (state not in
                    ("baseline","reporter","editor") or receipt!=admission):
                raise Conflict()
            if action == "status" or (action=="register" and state=="registered"):
                return (state,receipt.removeprefix("native:")) if admission else state
            if action == "complete" and state == "complete" and receipt == command.reference_sha256:
                return state
            if action=="cancel" and state!="complete":
                new = "cancelled"
            else:
                transitions = {("registered","claim"):"claimed",("claimed","baseline"):"baseline",
                    ("baseline","reporter"):"reporter",("reporter","editor"):"editor",
                    ("editor","complete"):"complete"}
                new = transitions.get((state,action))
                if not new:
                    raise Conflict()
            if action in ("reporter","editor") and (receipt is not None)!=(admission is not None):
                raise Conflict()
            changed = db.execute("""UPDATE OR IGNORE fixture_lab_attempt SET state=?,reference=?
                WHERE attempt=? AND state=?""",(new,admission or command.reference_sha256,command.attempt_id,state))
            if changed.rowcount != 1:
                raise Conflict()
            if admission:
                saved, = db.execute("SELECT reference FROM fixture_lab_attempt WHERE attempt=?",
                                    (command.attempt_id,)).fetchone()
                if saved!=admission:
                    raise Conflict()
                return new,saved.removeprefix("native:")
            return new

    def submit_lab(self, principal, draft, item):
        with self.projects.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            if self._scope(db,principal,draft) != ("owner",1):
                raise Missing()
            value = json.dumps(item,sort_keys=True,separators=(",",":"))
            old = db.execute("SELECT assessment_id,owner,payload FROM fixture_lab_reference WHERE run_id=?",
                             (item["run_id"],)).fetchone()
            binding = (draft.assessment_id,principal.user_id,value)
            if old is None:
                found = db.execute("""SELECT 1 FROM fixture_lab_attempt WHERE assessment=? AND owner=?
                    AND plan=? AND draft_hash=? AND state='complete' AND reference=?""",
                    (draft.assessment_id,principal.user_id,item["plan_sha256"],item["draft_sha256"],
                     sha256(value.encode()).hexdigest()))
                if found.fetchone() != (1,):
                    raise Conflict()
                db.execute("INSERT INTO fixture_lab_reference VALUES (?,?,?,?)",(item["run_id"],*binding))
            elif old != binding:
                raise Conflict()
            return json.loads(value)

    def lab_history(self, principal, draft, after, limit):
        with self.projects.connection() as db:
            db.execute("BEGIN")
            self._scope(db,principal,draft)
            items = []
            for run, owner, raw in db.execute("""SELECT run_id,owner,payload FROM fixture_lab_reference
                    WHERE assessment_id=? AND (? IS NULL OR run_id>?) ORDER BY run_id LIMIT ?""",
                    (draft.assessment_id,after,after,limit)):
                item = json.loads(raw)
                if item.get("run_id")!=run:
                    raise Conflict()
                bound = db.execute("""SELECT reference FROM fixture_lab_attempt WHERE assessment=? AND owner=?
                    AND plan=? AND draft_hash=? AND state='complete'""",
                    (draft.assessment_id,owner,item["plan_sha256"],item["draft_sha256"])).fetchone()
                if ((bound is not None or item.get("schema_version")==2)
                        and bound!=(sha256(raw.encode()).hexdigest(),)):
                    raise Conflict()
                items.append(item)
            return items
