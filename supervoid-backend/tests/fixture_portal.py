"""Test-only same-database snapshot; no runtime SQL adapter."""
from supervoid_engine_backend.portal import ProjectSnapshot
from supervoid_engine_backend.projects import Project
from supervoid_engine_backend.reports import Accepted,Unavailable
from fixture_repository import QUERY
class FixturePortal:
    def __init__(self,projects):self.projects=projects
    def snapshot(self,p,project,limit):
        with self.projects.connection() as c:
            c.execute("BEGIN")
            row=c.execute(QUERY+" AND p.project_id=?",(p.organization_id,p.user_id,project)).fetchone()
            if row is None:return None
            rows=c.execute("""SELECT r.run_id,r.raw,r.digest,a.run_id FROM report_summary r
                LEFT JOIN report_accept_audit a ON r.organization_id=a.organization_id
                 AND r.project_id=a.project_id AND r.run_id=a.run_id
                WHERE r.organization_id=? AND r.project_id=? ORDER BY r.run_id LIMIT ?""",
                (p.organization_id,project,limit)).fetchall()
            if any(rid!=aid for rid,_,_,aid in rows):raise Unavailable()
            return ProjectSnapshot(Project(*row),tuple((rid,Accepted(raw,pin)) for rid,raw,pin,_ in rows))
