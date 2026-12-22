"""Initial project schema. Requires authorized migration execution; no auto-upgrade."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "0001_projects"
down_revision = None
branch_labels = None
depends_on = None

def upgrade():
    uid = UUID(as_uuid=False)
    op.create_table("project",
        sa.Column("project_id", uid, primary_key=True),
        sa.Column("organization_id", uid, nullable=False),
        sa.Column("creator_id", uid, nullable=False),
        sa.Column("request_id", uid, nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("description", sa.String(2000), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("organization_id", "project_id", name="uq_project_org_id"),
        sa.UniqueConstraint("organization_id", "creator_id", "request_id", name="uq_project_request"),
        sa.CheckConstraint("char_length(trim(name)) > 0", name="ck_project_name"))
    op.create_table("project_member",
        sa.Column("organization_id", uid, primary_key=True),
        sa.Column("project_id", uid, primary_key=True),
        sa.Column("user_id", uid, primary_key=True),
        sa.Column("role", sa.String(12), nullable=False),
        sa.ForeignKeyConstraint(["organization_id", "project_id"],
                                ["project.organization_id", "project.project_id"], name="fk_member_project"),
        sa.CheckConstraint("role IN ('owner', 'viewer')", name="ck_member_role"))
    op.create_index("ix_member_scope", "project_member", ["organization_id", "user_id", "project_id"])
    op.create_table("project_creation_audit",
        sa.Column("project_id", uid, primary_key=True),
        sa.Column("organization_id", uid, nullable=False),
        sa.Column("actor_id", uid, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id", "project_id"],
                                ["project.organization_id", "project.project_id"], name="fk_audit_project"))

def downgrade():
    # Preserve projects and audit data. No destructive automatic downgrade.
    raise RuntimeError("downgrade requires separately approved recovery plan")
