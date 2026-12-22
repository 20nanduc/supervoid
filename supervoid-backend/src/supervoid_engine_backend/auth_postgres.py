"""Unexecuted PostgreSQL source. No provisioning, credentials or engine creation."""
import sqlalchemy as sa
from .auth import Binding
from .projects import HumanPrincipal
from .postgres import metadata,uid

identities=sa.Table("human_identity_binding",metadata,
    sa.Column("issuer",sa.String(512),primary_key=True),
    sa.Column("subject",sa.String(128),primary_key=True),
    sa.Column("organization_id",uid,nullable=False),
    sa.Column("user_id",uid,nullable=False),
    sa.Column("role",sa.String(12),nullable=False),
    sa.Column("active",sa.Boolean,nullable=False),
    sa.CheckConstraint("role IN ('developer','reader')",name="ck_human_role"))
revocations=sa.Table("human_token_revocation",metadata,
    sa.Column("issuer",sa.String(512),primary_key=True),
    sa.Column("token_id",sa.String(128),primary_key=True))

class PostgresIdentityDirectory:
    def __init__(self,engine):
        if engine.dialect.name!="postgresql":raise ValueError("PostgreSQL required")
        self.engine=engine
    def resolve(self,issuer,subject,token_id):
        revoked=sa.exists(sa.select(1).select_from(revocations).where(
            revocations.c.issuer==issuer,revocations.c.token_id==token_id))
        stmt=sa.select(identities.c.organization_id,identities.c.user_id,identities.c.role).where(
            identities.c.issuer==issuer,identities.c.subject==subject,identities.c.active.is_(True),~revoked)
        with self.engine.connect() as conn:
            row=conn.execute(stmt).one_or_none()
            return None if row is None else Binding(HumanPrincipal(str(row.organization_id),str(row.user_id)),row.role)
