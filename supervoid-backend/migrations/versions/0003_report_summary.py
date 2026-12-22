"""Proposed PostgreSQL schema only; do not apply before owner DB qualification."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
revision="0003_report_summary"
down_revision="0002_human_identity"
branch_labels=None
depends_on=None
def upgrade():
    op.create_table("report_summary",
        sa.Column("organization_id",UUID(as_uuid=False),primary_key=True),
        sa.Column("project_id",UUID(as_uuid=False),primary_key=True),
        sa.Column("run_id",UUID(as_uuid=False),primary_key=True),
        sa.Column("raw",sa.LargeBinary(),nullable=False),
        sa.Column("digest",sa.String(64),nullable=False),
        sa.CheckConstraint("octet_length(raw) BETWEEN 1 AND 8192",name="ck_report_summary_size"),
        sa.ForeignKeyConstraint(["organization_id","project_id"],["project.organization_id","project.project_id"],name="fk_report_project"))
    op.create_table("report_accept_audit",
        sa.Column("organization_id",UUID(as_uuid=False),primary_key=True),
        sa.Column("project_id",UUID(as_uuid=False),primary_key=True),
        sa.Column("run_id",UUID(as_uuid=False),primary_key=True),
        sa.Column("enrollment_id",UUID(as_uuid=False),nullable=False),
        sa.Column("credential_id",UUID(as_uuid=False),nullable=False),
        sa.Column("generation",sa.BigInteger(),nullable=False),
        sa.CheckConstraint("generation > 0",name="ck_report_generation"),
        sa.ForeignKeyConstraint(["organization_id","project_id","run_id"],
            ["report_summary.organization_id","report_summary.project_id","report_summary.run_id"],name="fk_report_audit"))
def downgrade():
    raise RuntimeError("downgrade requires separate approved recovery plan")
