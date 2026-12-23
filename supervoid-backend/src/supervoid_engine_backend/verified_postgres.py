"""PostgreSQL adapter for the verified fixture repository.

All operations use a SERIALIZABLE transaction. Serialization conflicts fail
closed and require explicit retry. No runtime DDL or automatic migration.
"""
from contextlib import contextmanager
from uuid import UUID
from .verified_sync import SQLiteVerifiedSync

class _Result:
    def __init__(self,r):self.r=r
    @staticmethod
    def row(r):
        return tuple(str(v) if isinstance(v,UUID) else bytes(v) if isinstance(v,memoryview) else v for v in r)
    def fetchone(self):
        r=self.r.fetchone()
        return None if r is None else self.row(r)
    def fetchall(self):return [self.row(r) for r in self.r.fetchall()]
    @property
    def rowcount(self):return self.r.rowcount

class _Connection:
    def __init__(self,c):self.c=c
    def execute(self,sql,params=()):
        if sql in ("BEGIN","BEGIN IMMEDIATE"):return None
        return _Result(self.c.exec_driver_sql(sql.replace("?","%s"),params))

class _RepositoryConnection:
    def __init__(self,engine):
        if engine.dialect.name!="postgresql":raise ValueError("PostgreSQL required")
        self.engine=engine
    @contextmanager
    def connection(self):
        with self.engine.connect().execution_options(isolation_level="SERIALIZABLE") as c:
            with c.begin():yield _Connection(c)

class PostgresVerifiedSync(SQLiteVerifiedSync):
    def __init__(self,engine):
        super().__init__(_RepositoryConnection(engine))
