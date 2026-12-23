"""Verified synthetic packets; no native verdict, no destructive downgrade."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
revision="0004_verified_fixture"
down_revision="0003_report_summary"
branch_labels=None
depends_on=None
def upgrade():
    u=UUID(as_uuid=False)
    op.create_table("verified_fixture_grant",
        sa.Column("id",u,primary_key=True),sa.Column("secret_hash",sa.String(64),nullable=False),
        sa.Column("org",u,nullable=False),sa.Column("project",u,nullable=False),sa.Column("owner",u,nullable=False),
        sa.Column("local_project",u,nullable=False),sa.Column("run",u,nullable=False),
        sa.Column("packet_hash",sa.String(64),nullable=False),sa.Column("expires",sa.BigInteger(),nullable=False),
        sa.Column("revoked",sa.Integer(),nullable=False),
        sa.CheckConstraint("revoked IN (0,1)"),sa.ForeignKeyConstraint(["org","project"],["project.organization_id","project.project_id"]))
    op.create_table("verified_fixture_packet",
        sa.Column("org",u,primary_key=True),sa.Column("project",u,primary_key=True),sa.Column("run",u,primary_key=True),
        sa.Column("raw",sa.LargeBinary(),nullable=False),sa.Column("packet_hash",sa.String(64),nullable=False),
        sa.Column("grant_id",u,nullable=False),sa.Column("accepted_at",sa.BigInteger(),nullable=False),
        sa.CheckConstraint("octet_length(raw) BETWEEN 1 AND 1048576"),
        sa.ForeignKeyConstraint(["org","project"],["project.organization_id","project.project_id"]),
        sa.ForeignKeyConstraint(["grant_id"],["verified_fixture_grant.id"]))
def downgrade():
    raise RuntimeError("downgrade requires separately approved recovery")
