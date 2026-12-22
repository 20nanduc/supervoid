"""Inert test-only relational repository. Not importable by the runtime package."""
from contextlib import closing, contextmanager
import sqlite3
from supervoid_engine_backend.projects import Project, Conflict, Missing

SCHEMA = """
CREATE TABLE project (
 project_id TEXT PRIMARY KEY, organization_id TEXT NOT NULL, creator_id TEXT NOT NULL,
 request_id TEXT NOT NULL, name TEXT NOT NULL CHECK(length(trim(name)) > 0 AND length(name) <= 120),
 description TEXT NOT NULL CHECK(length(description) <= 2000), created_at TEXT NOT NULL,
 UNIQUE(organization_id,project_id), UNIQUE(organization_id,creator_id,request_id));
CREATE TABLE project_member (
 organization_id TEXT NOT NULL, project_id TEXT NOT NULL, user_id TEXT NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('owner','viewer')),
 PRIMARY KEY(organization_id,project_id,user_id),
 FOREIGN KEY(organization_id,project_id) REFERENCES project(organization_id,project_id));
CREATE TABLE project_creation_audit (
 project_id TEXT PRIMARY KEY, organization_id TEXT NOT NULL, actor_id TEXT NOT NULL,
 created_at TEXT NOT NULL,
 FOREIGN KEY(organization_id,project_id) REFERENCES project(organization_id,project_id));
"""
QUERY = """SELECT p.project_id,p.name,p.description,p.created_at,m.role
 FROM project AS p JOIN project_member AS m
 ON p.organization_id=m.organization_id AND p.project_id=m.project_id
 WHERE p.organization_id=? AND m.user_id=?"""

class FixtureProjects:
    def __init__(self, path, *, create=False):
        self.path = path
        if create:
            with self.path.open("xb"): pass
            with self.connection() as conn:
                conn.executescript(SCHEMA)

    @contextmanager
    def connection(self):
        with closing(sqlite3.connect(self.path, timeout=3)) as conn:
            conn.execute("PRAGMA foreign_keys=ON")
            with conn:
                yield conn

    def create(self, p, command, record):
        with self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(QUERY + " AND p.creator_id=? AND p.request_id=?",
                               (p.organization_id,p.user_id,p.user_id,command.request_id)).fetchone()
            if row is not None:
                res = Project(*row)
                if (res.name,res.description) != (command.name,command.description):
                    raise Conflict("request conflict")
                return res,False
            # Distinguish revoked membership from a new request in the fixture.
            if conn.execute("SELECT 1 FROM project WHERE organization_id=? AND creator_id=? AND request_id=?",
                            (p.organization_id,p.user_id,command.request_id)).fetchone():
                raise Missing("project not found")
            conn.execute("INSERT INTO project VALUES (?,?,?,?,?,?,?)", (record.project_id,p.organization_id,
                         p.user_id,command.request_id,record.name,record.description,record.created_at))
            conn.execute("INSERT INTO project_member VALUES (?,?,?,?)",
                         (p.organization_id,record.project_id,p.user_id,"owner"))
            conn.execute("INSERT INTO project_creation_audit VALUES (?,?,?,?)",
                         (record.project_id,p.organization_id,p.user_id,record.created_at))
            return record,True

    def get(self,p,project_id):
        with self.connection() as conn:
            row=conn.execute(QUERY+" AND p.project_id=?",(p.organization_id,p.user_id,project_id)).fetchone()
            return Project(*row) if row else None

    def list(self,p,after,limit):
        params=(p.organization_id,p.user_id)
        q=QUERY
        if after is not None:
            q+=" AND p.project_id > ?";params+=(after,)
        with self.connection() as conn:
            return [Project(*r) for r in conn.execute(q+" ORDER BY p.project_id LIMIT ?",params+(limit,))]
