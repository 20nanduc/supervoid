"""Owner-submitted reference reports, separate from authenticated evidence."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
revision="0005_runner_reference"
down_revision="0004_verified_fixture"
branch_labels=None
depends_on=None
def upgrade():
    u=UUID(as_uuid=False)
    op.create_table("runner_reference_report",
        sa.Column("org",u,primary_key=True),sa.Column("project",u,primary_key=True),
        sa.Column("run",u,primary_key=True),sa.Column("owner",u,nullable=False),
        sa.Column("report_hash",sa.String(64),nullable=False),sa.Column("raw",sa.LargeBinary(),nullable=False),
        sa.Column("accepted_at",sa.BigInteger(),nullable=False),
        sa.CheckConstraint("octet_length(raw) BETWEEN 1 AND 1048576"),
        sa.ForeignKeyConstraint(["org","project"],["project.organization_id","project.project_id"]))
def downgrade(): raise RuntimeError("downgrade requires separately approved recovery")
