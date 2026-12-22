"""Docker-only database boundary; no Windows host connection or credentials."""
from pathlib import Path
import re, os
import sqlalchemy as sa
DB = "supervoid_engine_local"
ADMIN = "atlas_docker_admin"
OWNER = "atlas_docker_migrator"
RUNTIME = "atlas_docker_runtime"
TABLES = {"project","project_member","project_creation_audit","human_identity_binding",
          "human_token_revocation","report_summary","report_accept_audit","alembic_version","verified_fixture_grant","verified_fixture_packet","runner_reference_report"}
WRITE = {"project","project_member","project_creation_audit","verified_fixture_grant","verified_fixture_packet","runner_reference_report"}
UPDATE = {"verified_fixture_grant"}
HEAD = "0005_runner_reference"
def need(ok, label):
    if not ok:
        raise RuntimeError(label)
def secret(name):
    need(name in ("admin","runtime"), "secret name")
    val = (Path("/run/secrets")/name).read_text(encoding="ascii")
    need(re.fullmatch("[0-9a-f]{64}", val) is not None, "secret format")
    return val
def engine(role, read_only=False):
    need(role in (ADMIN,RUNTIME), "role")
    url=sa.URL.create("postgresql+psycopg",username=role,password=secret("admin" if role==ADMIN else "runtime"),host="db",port=5432,database=DB)
    opts="-c search_path=public,pg_catalog -c statement_timeout=5000 -c lock_timeout=2000"
    if read_only: opts+=" -c default_transaction_read_only=on"
    return sa.create_engine(url,poolclass=sa.pool.NullPool,hide_parameters=True,connect_args={"connect_timeout":5,"sslmode":"disable","options":opts})
def boundary(c, role):
    row=c.exec_driver_sql("""SELECT current_database(),current_user,session_user,inet_server_port(),
    current_setting('server_version_num'),current_setting('data_checksums'),rolsuper,rolcreatedb,rolcreaterole,rolreplication,rolbypassrls
    FROM pg_roles WHERE rolname=current_user""").one()
    need(tuple(row[:6])==(DB,role,role,5432,"170012","on"),"database identity")
    if role==RUNTIME:
        need(not any(row[6:]),"privileged runtime")
        need(not c.exec_driver_sql("SELECT EXISTS(SELECT 1 FROM pg_auth_members WHERE member=(SELECT oid FROM pg_roles WHERE rolname=current_user))").scalar_one(),"role membership")
def assert_cluster(c):
    expected=os.environ.get("ATLAS_EXPECTED_CLUSTER","")
    need(re.fullmatch("[0-9]{19,20}",expected) is not None,"expected cluster identity missing")
    need(c.exec_driver_sql("SELECT system_identifier::text FROM pg_control_system()").scalar_one()==expected,"cluster identity")
def tables(c):
    return set(c.exec_driver_sql("SELECT tablename FROM pg_tables WHERE schemaname='public'").scalars())
def verify_runtime(e, allow_writes=True):
    with e.connect() as c:
        boundary(c,RUNTIME)
        need(c.exec_driver_sql("SHOW transaction_read_only").scalar_one()=="off","transaction mode")
        need(tables(c)==TABLES,"schema")
        need(not c.exec_driver_sql("SELECT has_schema_privilege(current_user,'public','CREATE') OR has_database_privilege(current_user,current_database(),'CREATE,TEMP')").scalar_one(),"schema privilege")
        for n in sorted(TABLES):
            row=c.execute(sa.text("""SELECT has_table_privilege(current_user,:n,'SELECT'),has_table_privilege(current_user,:n,'INSERT'),has_table_privilege(current_user,:n,'UPDATE'),has_table_privilege(current_user,:n,'DELETE'),has_table_privilege(current_user,:n,'TRUNCATE'),has_table_privilege(current_user,:n,'REFERENCES'),has_table_privilege(current_user,:n,'TRIGGER')"""),{"n":"public."+n}).one()
            need(tuple(row)==(True,allow_writes and n in WRITE,False,False,False,False,False),"runtime privilege matrix")
        cols=c.exec_driver_sql("""SELECT column_name,has_column_privilege(current_user,'public.verified_fixture_grant',column_name,'UPDATE') FROM information_schema.columns WHERE table_schema='public' AND table_name='verified_fixture_grant'""").all()
        need(len(cols)==10 and {n for n,v in cols if v}==({"revoked"} if allow_writes else set()),"grant update privilege")
        need(c.exec_driver_sql("SELECT version_num FROM public.alembic_version").scalar_one()==HEAD,"migration revision")
