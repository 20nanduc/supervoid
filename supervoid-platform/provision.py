"""Create roles and apply the versioned migrations only to an empty local volume."""
from alembic.config import Config
from alembic import command
from database import *
def main():
    e=engine(ADMIN)
    try:
        with e.begin() as c:
            boundary(c,ADMIN)
            assert_cluster(c)
            need(not tables(c),"database not empty; preserve")
            need(not c.execute(sa.text("SELECT EXISTS(SELECT 1 FROM pg_roles WHERE rolname IN (:a,:b))"),{"a":OWNER,"b":RUNTIME}).scalar_one(),"roles exist; preserve")
            c.exec_driver_sql(f"CREATE ROLE {OWNER} NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT")
            # Do not persist credential-bearing statements in database error logs.
            c.exec_driver_sql("SET LOCAL log_statement='none'")
            c.exec_driver_sql("SET LOCAL log_min_error_statement='panic'")
            pw=secret("runtime")
            c.exec_driver_sql(f"CREATE ROLE {RUNTIME} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT PASSWORD '{pw}'")
            c.exec_driver_sql(f"ALTER DATABASE {DB} OWNER TO {OWNER}")
            c.exec_driver_sql(f"REVOKE ALL ON DATABASE {DB} FROM PUBLIC")
            c.exec_driver_sql(f"GRANT CONNECT ON DATABASE {DB} TO {RUNTIME}")
            c.exec_driver_sql(f"SET LOCAL ROLE {OWNER}")
            cfg=Config()
            cfg.set_main_option("script_location","/app/backend/migrations")
            cfg.attributes["connection"]=c
            command.upgrade(cfg,"head")
            need(tables(c)==TABLES,"migration table count")
            need(c.exec_driver_sql("SELECT version_num FROM public.alembic_version").scalar_one()==HEAD,"migration head")
            c.exec_driver_sql("REVOKE ALL ON SCHEMA public FROM PUBLIC")
            c.exec_driver_sql(f"GRANT USAGE ON SCHEMA public TO {RUNTIME}")
            for n in sorted(TABLES):
                c.exec_driver_sql(f"GRANT SELECT ON public.{n} TO {RUNTIME}")
        r=engine(RUNTIME)
        try: verify_runtime(r,allow_writes=False)
        finally: r.dispose()
        print("MIGRATIONS 5/5; TABLES 11/11; RUNTIME SELECT ONLY; AUTH LOCKED",flush=True)
    finally: e.dispose()
if __name__=="__main__":
    try:main()
    except Exception as e:
        print("PROVISION REFUSED:",type(e).__name__,flush=True)
        raise SystemExit(2) from None
