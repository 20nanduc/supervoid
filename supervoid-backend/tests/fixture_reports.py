"""Test-only SQLite repository, same project database and atomic report/audit transaction."""
from supervoid_engine_backend.reports import Accepted
from supervoid_engine_backend.projects import Missing,Conflict
SCHEMA="""
CREATE TABLE report_summary (
 organization_id TEXT NOT NULL,project_id TEXT NOT NULL,run_id TEXT NOT NULL,
 raw BLOB NOT NULL,digest TEXT NOT NULL,
 PRIMARY KEY(organization_id,project_id,run_id),
 FOREIGN KEY(organization_id,project_id) REFERENCES project(organization_id,project_id));
CREATE TABLE report_accept_audit (
 organization_id TEXT NOT NULL,project_id TEXT NOT NULL,run_id TEXT NOT NULL,
 enrollment_id TEXT NOT NULL,credential_id TEXT NOT NULL,generation INTEGER NOT NULL,
 PRIMARY KEY(organization_id,project_id,run_id),
 FOREIGN KEY(organization_id,project_id,run_id) REFERENCES report_summary(organization_id,project_id,run_id));
"""
class FixtureReports:
    def __init__(self,projects,*,create=False):
        self.projects=projects
        if create:
            with projects.connection() as c:c.executescript(SCHEMA)
    def accept(self,g,record):
        d=record.summary();key=(g.organization_id,g.project_id,d["run_id"])
        with self.projects.connection() as c:
            c.execute("BEGIN IMMEDIATE")
            if not c.execute("SELECT 1 FROM project WHERE organization_id=? AND project_id=?",key[:2]).fetchone():
                raise Missing("report not found")
            prev=c.execute("SELECT raw,digest FROM report_summary WHERE organization_id=? AND project_id=? AND run_id=?",key).fetchone()
            if prev:
                old=Accepted(*prev);old.summary()
                if old!=record:raise Conflict("report conflict")
                if not c.execute("SELECT 1 FROM report_accept_audit WHERE organization_id=? AND project_id=? AND run_id=?",key).fetchone():
                    raise RuntimeError("audit missing")
                return old,False
            c.execute("INSERT INTO report_summary VALUES (?,?,?,?,?)",key+(record.raw,record.sha256))
            c.execute("INSERT INTO report_accept_audit VALUES (?,?,?,?,?,?)",key+(g.enrollment_id,g.credential_id,g.generation))
            return record,True
    def get(self,p,project,run):
        with self.projects.connection() as c:
            row=c.execute("""SELECT r.raw,r.digest FROM report_summary r JOIN project_member m
                ON r.organization_id=m.organization_id AND r.project_id=m.project_id
                JOIN report_accept_audit a ON a.organization_id=r.organization_id AND a.project_id=r.project_id AND a.run_id=r.run_id
                WHERE r.organization_id=? AND r.project_id=? AND r.run_id=? AND m.user_id=?""",
                (p.organization_id,project,run,p.user_id)).fetchone()
            return Accepted(*row) if row else None
