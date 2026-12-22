"""Add explicitly provisioned human identity mapping and revocation ledger."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
revision="0002_human_identity"
down_revision="0001_projects"
branch_labels=None
depends_on=None
def upgrade():
    op.create_table("human_identity_binding",
        sa.Column("issuer",sa.String(512),primary_key=True),
        sa.Column("subject",sa.String(128),primary_key=True),
        sa.Column("organization_id",UUID(as_uuid=False),nullable=False),
        sa.Column("user_id",UUID(as_uuid=False),nullable=False),
        sa.Column("role",sa.String(12),nullable=False),
        sa.Column("active",sa.Boolean,nullable=False),
        sa.CheckConstraint("role IN ('developer','reader')",name="ck_human_role"))
    op.create_table("human_token_revocation",
        sa.Column("issuer",sa.String(512),primary_key=True),
        sa.Column("token_id",sa.String(128),primary_key=True))
def downgrade():
    raise RuntimeError("downgrade requires separately approved recovery plan")
