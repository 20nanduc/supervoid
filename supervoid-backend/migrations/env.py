"""Only a caller-supplied, already guarded connection may execute migrations."""
from alembic import context

connection = context.config.attributes.get("connection")
if connection is None or connection.dialect.name != "postgresql" or context.is_offline_mode():
    raise RuntimeError("explicit PostgreSQL connection required")
context.configure(connection=connection, transactional_ddl=True)
with context.begin_transaction():
    context.run_migrations()
