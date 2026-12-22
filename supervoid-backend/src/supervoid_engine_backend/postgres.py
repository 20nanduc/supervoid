"""PostgreSQL repository candidate. Never connected by L3.1 default app.
SQLAlchemy/Alembic/psycopg and real PostgreSQL qualification remain gated.
"""
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID, insert
from .projects import Project, Conflict, Missing

metadata = sa.MetaData()
uid = UUID(as_uuid=False)
projects = sa.Table(
    "project", metadata,
    sa.Column("project_id", uid, primary_key=True),
    sa.Column("organization_id", uid, nullable=False),
    sa.Column("creator_id", uid, nullable=False),
    sa.Column("request_id", uid, nullable=False),
    sa.Column("name", sa.String(120), nullable=False),
    sa.Column("description", sa.String(2000), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.UniqueConstraint("organization_id", "project_id", name="uq_project_org_id"),
    sa.UniqueConstraint("organization_id", "creator_id", "request_id", name="uq_project_request"),
    sa.CheckConstraint("char_length(trim(name)) > 0", name="ck_project_name"),
)
members = sa.Table(
    "project_member", metadata,
    sa.Column("organization_id", uid, primary_key=True),
    sa.Column("project_id", uid, primary_key=True),
    sa.Column("user_id", uid, primary_key=True),
    sa.Column("role", sa.String(12), nullable=False),
    sa.ForeignKeyConstraint(["organization_id", "project_id"],
                            ["project.organization_id", "project.project_id"], name="fk_member_project"),
    sa.CheckConstraint("role IN ('owner', 'viewer')", name="ck_member_role"),
    sa.Index("ix_member_scope", "organization_id", "user_id", "project_id"),
)
audit = sa.Table(
    "project_creation_audit", metadata,
    sa.Column("project_id", uid, primary_key=True),
    sa.Column("organization_id", uid, nullable=False),
    sa.Column("actor_id", uid, nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(["organization_id", "project_id"],
                            ["project.organization_id", "project.project_id"], name="fk_audit_project"),
)

class PostgresProjects:
    """Explicit engine injection only; never creates schema or selects an environment."""
    def __init__(self, engine):
        if engine.dialect.name != "postgresql":
            raise ValueError("PostgreSQL required")
        self.engine = engine

    @staticmethod
    def _select(p):
        return sa.select(projects.c.project_id, projects.c.name, projects.c.description,
                         projects.c.created_at, members.c.role).select_from(
            projects.join(members, sa.and_(projects.c.organization_id == members.c.organization_id,
                                           projects.c.project_id == members.c.project_id))
        ).where(projects.c.organization_id == p.organization_id,
                members.c.user_id == p.user_id)

    @staticmethod
    def _project(row):
        from datetime import timezone
        return Project(str(row.project_id), row.name, row.description,
                       row.created_at.astimezone(timezone.utc).isoformat(timespec="milliseconds"), row.role)

    def create(self, p, command, record):
        from datetime import datetime
        timestamp = datetime.fromisoformat(record.created_at)
        with self.engine.begin() as conn:
            # ON CONFLICT arbitrates concurrent requests on the explicit request key.
            candidate = insert(projects).values(project_id=record.project_id,
                organization_id=p.organization_id, creator_id=p.user_id, request_id=command.request_id,
                name=record.name, description=record.description, created_at=timestamp)
            inserted = conn.execute(candidate.on_conflict_do_nothing(
                constraint="uq_project_request").returning(projects.c.project_id)).scalar_one_or_none()
            if inserted is not None:
                conn.execute(members.insert().values(organization_id=p.organization_id,
                    project_id=record.project_id, user_id=p.user_id, role="owner"))
                conn.execute(audit.insert().values(organization_id=p.organization_id,
                    project_id=record.project_id, actor_id=p.user_id, created_at=timestamp))
                return record, True
            existing = conn.execute(self._select(p).where(projects.c.creator_id == p.user_id,
                projects.c.request_id == command.request_id)).one_or_none()
            if existing is None:
                raise Missing("project not found")
            result = self._project(existing)
            if (result.name, result.description) != (command.name, command.description):
                raise Conflict("request conflict")
            return result, False

    def get(self, p, project_id):
        with self.engine.connect() as conn:
            row = conn.execute(self._select(p).where(projects.c.project_id == project_id)).one_or_none()
            return self._project(row) if row is not None else None

    def list(self, p, after, limit):
        stmt = self._select(p)
        if after is not None:
            stmt = stmt.where(projects.c.project_id > after)
        with self.engine.connect() as conn:
            return [self._project(row) for row in conn.execute(
                stmt.order_by(projects.c.project_id).limit(limit))]
