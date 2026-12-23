"""PostgreSQL human portal reads. No machine intake or execution authority."""
import sqlalchemy as sa
from .postgres import projects, members, uid, PostgresProjects
from .portal import ProjectSnapshot, MAX_RECORDS
from .projects import HumanPrincipal, Invalid, uuid4_text
from .reports import Accepted, Unavailable

summaries = sa.table("report_summary",
    sa.column("organization_id", uid), sa.column("project_id", uid),
    sa.column("run_id", uid), sa.column("raw", sa.LargeBinary()),
    sa.column("digest", sa.String(64)))
audits = sa.table("report_accept_audit",
    sa.column("organization_id", uid), sa.column("project_id", uid),
    sa.column("run_id", uid))

def _scoped(p, project):
    if type(p) is not HumanPrincipal:
        raise Invalid("invalid principal")
    uuid4_text(project)
    joined = projects.join(members, sa.and_(
        projects.c.organization_id == members.c.organization_id,
        projects.c.project_id == members.c.project_id))
    joined = joined.outerjoin(summaries, sa.and_(
        projects.c.organization_id == summaries.c.organization_id,
        projects.c.project_id == summaries.c.project_id))
    joined = joined.outerjoin(audits, sa.and_(
        summaries.c.organization_id == audits.c.organization_id,
        summaries.c.project_id == audits.c.project_id,
        summaries.c.run_id == audits.c.run_id))
    return sa.select(projects.c.project_id, projects.c.name, projects.c.description,
        projects.c.created_at, members.c.role, summaries.c.run_id,
        summaries.c.raw, summaries.c.digest, audits.c.run_id.label("audit_run_id")
    ).select_from(joined).where(projects.c.organization_id == p.organization_id,
        projects.c.project_id == project, members.c.user_id == p.user_id)

def _record(row):
    if row.run_id is None or row.audit_run_id != row.run_id:
        raise Unavailable()
    if type(row.raw) is not bytes:
        raise Unavailable()
    record = Accepted(row.raw, row.digest)
    d = record.summary()
    if d["project_id"] != str(row.project_id) or d["run_id"] != str(row.run_id):
        raise Unavailable()
    return record

class PostgresPortalReads:
    """One scoped SQL statement per read; bounded and fail-closed."""
    def __init__(self, engine):
        if engine.dialect.name != "postgresql":
            raise ValueError("PostgreSQL required")
        self.engine = engine

    def snapshot(self, p, project, limit):
        if type(limit) is not int or not 1 <= limit <= MAX_RECORDS + 1:
            raise Invalid("invalid limit")
        stmt = _scoped(p, project).order_by(summaries.c.run_id).limit(limit)
        with self.engine.connect() as c:
            rows = c.execute(stmt).all()
            if not rows:
                return None
            result = PostgresProjects._project(rows[0])
            if rows[0].run_id is None:
                if len(rows) != 1:
                    raise Unavailable()
                return ProjectSnapshot(result, ())
            return ProjectSnapshot(result, tuple((str(r.run_id), _record(r)) for r in rows))

    def get(self, p, project, run):
        uuid4_text(run)
        stmt = _scoped(p, project).where(summaries.c.run_id == run)
        with self.engine.connect() as c:
            row = c.execute(stmt).one_or_none()
            return None if row is None else _record(row)

    def accept(self, grant, record):
        raise Unavailable()
