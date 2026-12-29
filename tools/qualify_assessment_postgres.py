"""Owned disposable PostgreSQL candidate check. Not a production migration test."""
import argparse
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
import json
import re
import secrets
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

IMAGE = "docker.io/library/postgres@sha256:d37cf83f425854e3332fe14def56d7f1562ee512fe7b7888b9754e3b62d32a85"
ROOT = Path(__file__).resolve().parent.parent
FULL_EXISTING_HEAD = "0005_runner_reference"
FULL_EXISTING_TABLES = frozenset({
    "alembic_version", "project", "project_member", "project_creation_audit",
    "human_identity_binding", "human_token_revocation", "report_summary",
    "report_accept_audit", "verified_fixture_grant", "verified_fixture_packet",
    "runner_reference_report",
})


def docker(*args, env=None, check=True):
    result = subprocess.run(["docker", *args], env=env, text=True, capture_output=True, timeout=90)
    if check and result.returncode != 0:
        raise RuntimeError("Docker operation failed: " + (args[0] if args else "unknown"))
    return result


def require(value, message):
    if not value:
        raise RuntimeError(message)


def require_existing_schema(tables, head):
    require(tables == FULL_EXISTING_TABLES and head == FULL_EXISTING_HEAD,
            "existing migration schema differs")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-disposable", action="store_true")
    parser.add_argument("--full-existing-schema", action="store_true",
                        help="test existing migrations 0001 through 0005 with a retained synthetic project")
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    require(options.confirm_disposable, "explicit disposable confirmation required")
    # Imports are delayed so refusal occurs before Docker, and no pip install is performed.
    import os
    import psycopg
    import sqlalchemy as sa
    from alembic import command
    from alembic.config import Config
    sys.path.insert(0, str(ROOT / "supervoid-backend" / "src"))
    from supervoid_engine_backend.projects import HumanPrincipal, Projects, NewProject, Conflict, Missing
    from supervoid_engine_backend.postgres import PostgresProjects
    from supervoid_engine_backend.assessments import Assessments, NewAssessment, LabAttempt
    from supervoid_engine_backend.assessment_postgres_candidate import (
        PostgresAssessmentCandidate, ObjectiveUnavailable)
    from supervoid_engine_backend.assessment_session_postgres_candidate import (
        AssessmentConnectionUnavailable, SessionBoundAssessmentCandidate)

    require(docker("info", "--format", "{{.OSType}}").stdout.strip() == "linux",
            "Docker Linux containers required")
    docker("image", "inspect", IMAGE)  # never pull an unreviewed image
    output = options.output.absolute()
    output.mkdir(parents=True, exist_ok=False)
    name = "sv-assessment-test-" + uuid4().hex
    label = uuid4().hex
    password = secrets.token_hex(32)
    child_env = os.environ.copy()
    child_env["POSTGRES_PASSWORD"] = password
    container = None
    engine = None
    complete = False
    try:
        # Only the random password environment variable is forwarded to Docker.
        print("Disposable container name:", name, flush=True)
        created = docker("run", "--detach", "--pull=never", "--name", name,
                         "--label", "supervoid.qualify=" + label,
                         "--publish", "127.0.0.1::5432",
                         "--env", "POSTGRES_PASSWORD",
                         "--env", "POSTGRES_USER=sv_qualifier",
                         "--env", "POSTGRES_DB=sv_qualification",
                         IMAGE, env=child_env).stdout.strip()
        require(re.fullmatch(r"[0-9a-f]{64}", created) is not None, "unexpected container id")
        container = created
        print("Disposable container:", name, flush=True)
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            ready = docker("exec", container, "pg_isready", "-h", "127.0.0.1", "-U", "sv_qualifier",
                           "-d", "sv_qualification", check=False)
            if ready.returncode == 0:
                break
            time.sleep(1)
        else:
            raise RuntimeError("disposable database readiness timed out")
        port_output = docker("port", container, "5432/tcp").stdout.strip()
        match = re.fullmatch(r"127\.0\.0\.1:(\d{1,5})", port_output)
        require(match is not None, "unexpected database port binding")
        port = int(match.group(1))
        require(0 < port < 65536, "invalid port")
        dsn = dict(host="127.0.0.1", port=port, dbname="sv_qualification",
                   user="sv_qualifier", password=password, connect_timeout=5)
        url = sa.URL.create("postgresql+psycopg", username=dsn["user"],
                            password=password, host=dsn["host"], port=port,
                            database=dsn["dbname"])
        engine = sa.create_engine(url, poolclass=sa.pool.NullPool, hide_parameters=True,
                                  connect_args={"connect_timeout": 5})
        # This exact new container has an empty DB. First apply project migration 0001.
        config = Config()
        config.set_main_option("script_location", str(ROOT / "supervoid-backend" / "migrations"))
        with engine.begin() as connection:
            tables = connection.exec_driver_sql(
                "SELECT tablename FROM pg_tables WHERE schemaname='public'").all()
            require(not tables, "disposable database is not empty")
            config.attributes["connection"] = connection
            command.upgrade(config, "0001_projects")
        if options.full_existing_schema:
            # Exercise the existing production-shaped migration chain with data
            # already present; no proposed assessment migration is applied.
            seed_actor = HumanPrincipal(str(uuid4()), str(uuid4()))
            seed_service = Projects(PostgresProjects(engine))
            seed_project, was_created = seed_service.create(
                seed_actor, NewProject(str(uuid4()), "Synthetic retained project"))
            require(was_created, "synthetic project was not created")
            with engine.begin() as connection:
                config.attributes["connection"] = connection
                command.upgrade(config, FULL_EXISTING_HEAD)
                existing_tables = frozenset(connection.exec_driver_sql(
                    "SELECT tablename FROM pg_tables WHERE schemaname='public'").scalars())
                existing_head = connection.exec_driver_sql(
                    "SELECT version_num FROM public.alembic_version").scalar_one()
                require_existing_schema(existing_tables, existing_head)
            require(seed_service.get(seed_actor, seed_project.project_id) == seed_project,
                    "existing project not preserved by migration")
        schema = (ROOT / "packages/experimental/postgres_assessments/schema.sql").read_text(encoding="utf-8")
        with psycopg.connect(**dsn) as connection:
            connection.execute(schema)
            connection.execute("INSERT INTO sv_candidate_objective VALUES (%s,%s,%s)",
                               ("OBJ-TEST", "v1", True))
            connection.execute("INSERT INTO sv_candidate_objective VALUES (%s,%s,%s)",
                               ("OBJ-TEST", "disabled", False))

        uid = lambda: str(uuid4())
        principal = HumanPrincipal(uid(), uid())
        foreign = HumanPrincipal(uid(), uid())
        projects = Projects(PostgresProjects(engine))
        project = projects.create(principal, NewProject(uid(), "Disposable project"))[0]
        second = projects.create(principal, NewProject(uid(), "Disposable project"))[0]
        service = Assessments(PostgresAssessmentCandidate(lambda: psycopg.connect(**dsn), acknowledge_disposable_identity_risk=True))
        request = NewAssessment(uid(), "Test assessment", "OBJ-TEST", "v1")

        def attempt(_):
            return service.create(principal, project.project_id, request)
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(attempt, range(6)))
        require(len({record.assessment_id for record, _ in results}) == 1, "idempotency mismatch")
        require(sum(created for _, created in results) == 1, "incorrect create count")
        record = results[0][0]
        require(service.get(principal, project.project_id, record.assessment_id) == record,
                "readback mismatch")
        try:
            service.create(principal, project.project_id,
                           NewAssessment(request.request_id, "Different", "OBJ-TEST", "v1"))
        except Conflict:
            pass
        else:
            raise RuntimeError("conflicting request was accepted")
        for actor, project_id in ((foreign, project.project_id), (principal, second.project_id)):
            try:
                service.get(actor, project_id, record.assessment_id)
            except Missing:
                pass
            else:
                raise RuntimeError("cross-scope read accepted")
        viewer = HumanPrincipal(principal.organization_id, uid())
        with psycopg.connect(**dsn) as connection:
            connection.execute("INSERT INTO project_member VALUES (%s,%s,%s,%s)",
                               (viewer.organization_id, project.project_id, viewer.user_id, "viewer"))
        require(service.get(viewer, project.project_id, record.assessment_id) == record,
                "viewer read failed")
        try:
            service.create(viewer, project.project_id,
                           NewAssessment(uid(), "Denied", "OBJ-TEST", "v1"))
        except Missing:
            pass
        else:
            raise RuntimeError("viewer write accepted")
        try:
            service.create(principal, project.project_id,
                           NewAssessment(uid(), "Disabled", "OBJ-TEST", "disabled"))
        except ObjectiveUnavailable:
            pass
        else:
            raise RuntimeError("disabled objective accepted")

        # Test a distinct least-privilege login in this disposable cluster.
        # This is a deliberately negative control, not a production grant design.
        from psycopg import sql
        restricted_name = "sv_restricted_" + uuid4().hex
        restricted_password = secrets.token_hex(32)
        ident = sql.Identifier(restricted_name)
        with psycopg.connect(**dsn) as connection:
            connection.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                ident, sql.Literal(restricted_password)))
            connection.execute(sql.SQL("GRANT CONNECT ON DATABASE sv_qualification TO {}").format(ident))
            connection.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(ident))
            connection.execute(sql.SQL("""GRANT SELECT ON project_member,
                sv_candidate_objective, sv_candidate_assessment TO {}""").format(ident))
            connection.execute(sql.SQL("GRANT INSERT ON sv_candidate_assessment TO {}").format(ident))
        restricted_dsn = dict(dsn, user=restricted_name, password=restricted_password)
        with psycopg.connect(**restricted_dsn) as connection:
            current, read_ok, insert_ok, member_update, objective_update = connection.execute(
                """SELECT current_user,
                has_table_privilege(current_user, 'public.project_member', 'SELECT'),
                has_table_privilege(current_user, 'public.sv_candidate_assessment', 'INSERT'),
                has_any_column_privilege(current_user, 'public.project_member', 'UPDATE'),
                has_any_column_privilege(current_user, 'public.sv_candidate_objective', 'UPDATE')"""
            ).fetchone()
            require(current == restricted_name and read_ok and insert_ok
                    and not member_update and not objective_update,
                    "restricted role has unexpected grants")
            require(connection.execute("SELECT count(*) FROM project_member").fetchone()[0] > 0,
                    "restricted role cannot read membership")
            require(connection.execute("SELECT count(*) FROM sv_candidate_objective").fetchone()[0] > 0,
                    "restricted role cannot read objective catalog")
        limited_service = Assessments(PostgresAssessmentCandidate(lambda: psycopg.connect(**restricted_dsn), acknowledge_disposable_identity_risk=True))
        try:
            limited_service.create(principal, project.project_id,
                                   NewAssessment(uid(), "Restricted", "OBJ-TEST", "v1"))
        except psycopg.errors.InsufficientPrivilege:
            pass
        else:
            raise RuntimeError("restricted role unexpectedly passed row-lock check")
        # Test-only SECURITY DEFINER candidate. The caller is a trusted app role:
        # it supplies actor identity; PostgreSQL does not authenticate that actor.
        owner_name = "sv_definer_" + uuid4().hex
        outsider_name = "sv_outsider_" + uuid4().hex
        owner_ident = sql.Identifier(owner_name)
        outsider_ident = sql.Identifier(outsider_name)
        function_sig = ("public.sv_candidate_create_assessment"
                        "(uuid,uuid,uuid,uuid,uuid,text,text,text,timestamptz)")
        function_sql = (ROOT / "packages/experimental/postgres_assessments/"
                        "create_assessment_function.sql").read_text(encoding="utf-8")
        with psycopg.connect(**dsn) as connection:
            connection.execute(sql.SQL("CREATE ROLE {} NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT").format(owner_ident))
            connection.execute(sql.SQL("CREATE ROLE {} NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT").format(outsider_ident))
            connection.execute(sql.SQL("GRANT USAGE,CREATE ON SCHEMA public TO {}").format(owner_ident))
            connection.execute(sql.SQL("GRANT SELECT ON project_member, sv_candidate_objective, sv_candidate_assessment TO {}").format(owner_ident))
            connection.execute(sql.SQL("GRANT UPDATE(role) ON project_member TO {}").format(owner_ident))
            connection.execute(sql.SQL("GRANT UPDATE(selectable) ON sv_candidate_objective TO {}").format(owner_ident))
            connection.execute(sql.SQL("GRANT INSERT ON sv_candidate_assessment TO {}").format(owner_ident))
            connection.execute(function_sql)
            connection.execute(sql.SQL("ALTER FUNCTION " + function_sig + " OWNER TO {}").format(owner_ident))
            connection.execute(sql.SQL("REVOKE CREATE ON SCHEMA public FROM {}").format(owner_ident))
            connection.execute(sql.SQL("REVOKE INSERT ON sv_candidate_assessment FROM {}").format(ident))
            connection.execute(sql.SQL("""REVOKE SELECT ON project_member,
                sv_candidate_objective, sv_candidate_assessment FROM {}""").format(ident))
            connection.execute(sql.SQL("GRANT EXECUTE ON FUNCTION " + function_sig + " TO {}").format(ident))
            require(not connection.execute("SELECT has_function_privilege(%s,%s,'EXECUTE')",
                    (outsider_name,function_sig)).fetchone()[0], "PUBLIC function execution allowed")
        with psycopg.connect(**restricted_dsn) as connection:
            flags = connection.execute("""SELECT
                has_table_privilege(current_user,'public.sv_candidate_assessment','INSERT'),
                has_any_column_privilege(current_user,'public.project_member','UPDATE'),
                has_any_column_privilege(current_user,'public.sv_candidate_objective','UPDATE'),
                has_table_privilege(current_user,'public.project_member','SELECT'),
                has_table_privilege(current_user,'public.sv_candidate_objective','SELECT'),
                has_table_privilege(current_user,'public.sv_candidate_assessment','SELECT'),
                has_function_privilege(current_user,%s,'EXECUTE')""", (function_sig,)).fetchone()
            require(flags == (False,False,False,False,False,False,True), "unexpected function caller grants")

        request_id = uid()
        def call_function(_, *, name="Function test", actor=principal, appname=None):
            details = dict(restricted_dsn)
            if appname:
                details["application_name"] = appname
            with psycopg.connect(**details) as connection:
                return connection.execute(
                    "SELECT * FROM public.sv_candidate_create_assessment(%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (actor.organization_id,project.project_id,actor.user_id,request_id,uid(),
                     name,"OBJ-TEST","v1",datetime.now(timezone.utc))).fetchone()

        with ThreadPoolExecutor(max_workers=6) as pool:
            function_results = list(pool.map(call_function,range(6)))
        require(sum(row[0] == "created" for row in function_results) == 1,
                "function created count")
        require(sum(row[0] == "replayed" for row in function_results) == 5,
                "function replay count")
        require(len({row[1] for row in function_results}) == 1, "function identity mismatch")
        require(call_function(0,name="Different")[0] == "conflict", "function conflict missing")
        require(call_function(0,actor=viewer)[0] == "not_found", "function viewer write allowed")
        # Deliberate negative finding: a shared DB login cannot prove which
        # end-user supplied the actor UUID. This MUST block production use.
        other_owner = HumanPrincipal(principal.organization_id, uid())
        with psycopg.connect(**dsn) as connection:
            connection.execute("INSERT INTO project_member VALUES (%s,%s,%s,%s)",
                               (other_owner.organization_id,project.project_id,other_owner.user_id,"owner"))
        require(call_function(0,actor=other_owner)[0] == "created",
                "actor trust boundary behavior changed; review required")
        with psycopg.connect(**restricted_dsn) as connection:
            try:
                connection.execute("UPDATE project_member SET role='owner'")
            except psycopg.errors.InsufficientPrivilege:
                connection.rollback()
            else:
                raise RuntimeError("restricted role can modify membership")
            try:
                connection.execute("UPDATE sv_candidate_objective SET selectable=true")
            except psycopg.errors.InsufficientPrivilege:
                connection.rollback()
            else:
                raise RuntimeError("restricted role can modify objective catalog")
            try:
                connection.execute("INSERT INTO sv_candidate_assessment DEFAULT VALUES")
            except psycopg.errors.InsufficientPrivilege:
                connection.rollback()
            else:
                raise RuntimeError("restricted role can insert directly")

        # The owner-update transaction takes the membership lock first. Verify
        # creation waits for it, then sees the demotion after it commits.
        racer_id = uid()
        appname = "svrace_" + uuid4().hex
        def race_create():
            with psycopg.connect(**dict(restricted_dsn,application_name=appname)) as connection:
                return connection.execute(
                    "SELECT * FROM public.sv_candidate_create_assessment(%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (principal.organization_id,project.project_id,principal.user_id,racer_id,uid(),
                     "Race","OBJ-TEST","v1",datetime.now(timezone.utc))).fetchone()
        admin_lock = psycopg.connect(**dsn)
        try:
            admin_lock.execute("UPDATE project_member SET role='viewer' WHERE organization_id=%s AND project_id=%s AND user_id=%s",
                               (principal.organization_id,project.project_id,principal.user_id))
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(race_create)
                try:
                    deadline = time.monotonic() + 10
                    observed_wait = False
                    while time.monotonic() < deadline:
                        with psycopg.connect(**dsn) as probe:
                            observed_wait = probe.execute(
                                "SELECT EXISTS(SELECT 1 FROM pg_stat_activity WHERE application_name=%s AND wait_event_type='Lock')",
                                (appname,)).fetchone()[0]
                        if observed_wait:
                            break
                        if future.done():
                            break
                        time.sleep(0.1)
                    require(observed_wait, "concurrent revocation lock wait not observed")
                finally:
                    admin_lock.commit()
                require(future.result(timeout=10)[0] == "not_found", "demoted actor created draft")
        finally:
            admin_lock.close()
        with psycopg.connect(**dsn) as connection:
            connection.execute("UPDATE project_member SET role='owner' WHERE organization_id=%s AND project_id=%s AND user_id=%s",
                               (principal.organization_id,project.project_id,principal.user_id))

        with psycopg.connect(**dsn) as connection:
            connection.execute("DELETE FROM project_member WHERE organization_id=%s AND project_id=%s AND user_id=%s",
                               (principal.organization_id,project.project_id,principal.user_id))
        try:
            service.create(principal, project.project_id, request)
        except Missing:
            pass
        else:
            raise RuntimeError("revoked member retry accepted")
        with psycopg.connect(**dsn) as connection:
            count = connection.execute("SELECT count(*) FROM sv_candidate_assessment").fetchone()[0]
            require(count == 3, "unexpected assessment count")

        # Experimental separate-login identity binding. This checks a narrow
        # database boundary only; no browser-to-database credential broker is
        # implemented or qualified. Never reuse these credentials elsewhere.
        session_sql = (ROOT / "packages/experimental/postgres_assessments/"
                       "session_binding.sql").read_text(encoding="utf-8")
        print("SESSION EXPERIMENT: installing disposable functions and roles", flush=True)
        session_sig = ("public.sv_candidate_create_for_session"
                       "(uuid,uuid,uuid,text,text,text,timestamptz)")
        identity_sig = "public.sv_candidate_session_identity()"
        get_sig = "public.sv_candidate_get_for_session(uuid,uuid)"
        list_sig = "public.sv_candidate_list_for_session(uuid,uuid,integer)"
        review_signatures = ("public.sv_candidate_eligible(uuid,text,text)",
            "public.sv_candidate_submit_lab(uuid,uuid,uuid,text,text,text,text,text)",
            "public.sv_candidate_step_lab(uuid,uuid,uuid,text,text,bigint,text,text)",
            "public.sv_candidate_lab_history(uuid,uuid,uuid,integer)")
        users = {}
        for label_name in ("owner", "other_owner", "viewer", "unmapped"):
            users[label_name] = ("sv_login_" + uuid4().hex, secrets.token_hex(32))
        with psycopg.connect(**dsn) as connection:
            connection.execute(session_sql)
            connection.execute("INSERT INTO sv_candidate_objective VALUES ('AE-OBJ-001','v1',true)")
            connection.execute(sql.SQL("GRANT SELECT, INSERT ON public.sv_candidate_lab_reference TO {}")
                               .format(owner_ident))
            connection.execute(sql.SQL("GRANT SELECT,INSERT,UPDATE(stage,receipt) ON public.sv_candidate_lab_attempt TO {}")
                               .format(owner_ident))
            for signature in review_signatures:
                connection.execute(sql.SQL("ALTER FUNCTION " + signature + " OWNER TO {}").format(owner_ident))
                require(not connection.execute("SELECT has_function_privilege(%s,%s,'EXECUTE')",
                        (outsider_name,signature)).fetchone()[0],"PUBLIC review function execution allowed")
            connection.execute(sql.SQL("GRANT SELECT, UPDATE(active) ON public.sv_candidate_db_identity TO {}")
                               .format(owner_ident))
            connection.execute(sql.SQL("ALTER FUNCTION " + session_sig + " OWNER TO {}")
                               .format(owner_ident))
            connection.execute(sql.SQL("ALTER FUNCTION " + identity_sig + " OWNER TO {}")
                               .format(owner_ident))
            connection.execute(sql.SQL("ALTER FUNCTION " + get_sig + " OWNER TO {}")
                               .format(owner_ident))
            connection.execute(sql.SQL("ALTER FUNCTION " + list_sig + " OWNER TO {}")
                               .format(owner_ident))
            for label_name, (login_name, login_password) in users.items():
                login_ident = sql.Identifier(login_name)
                connection.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER "
                    "NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS").format(
                        login_ident, sql.Literal(login_password)))
                connection.execute(sql.SQL("GRANT CONNECT ON DATABASE sv_qualification TO {}")
                                   .format(login_ident))
                connection.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}")
                                   .format(login_ident))
                for signature in review_signatures:
                    connection.execute(sql.SQL("GRANT EXECUTE ON FUNCTION " + signature + " TO {}")
                                       .format(login_ident))
                connection.execute(sql.SQL("GRANT EXECUTE ON FUNCTION " + session_sig + " TO {}")
                                   .format(login_ident))
                connection.execute(sql.SQL("GRANT EXECUTE ON FUNCTION " + identity_sig + " TO {}")
                                   .format(login_ident))
                connection.execute(sql.SQL("GRANT EXECUTE ON FUNCTION " + get_sig + " TO {}")
                                   .format(login_ident))
                connection.execute(sql.SQL("GRANT EXECUTE ON FUNCTION " + list_sig + " TO {}")
                                   .format(login_ident))
            for label_name, actor in (("owner", principal), ("other_owner", other_owner),
                                      ("viewer", viewer)):
                connection.execute("""INSERT INTO public.sv_candidate_db_identity
                    (login_role_oid,organization_id,user_id,active)
                    SELECT oid,%s,%s,true FROM pg_catalog.pg_roles WHERE rolname=%s""",
                    (actor.organization_id,actor.user_id,users[label_name][0]))
            require(connection.execute("SELECT count(*) FROM public.sv_candidate_db_identity")
                    .fetchone()[0] == 3, "identity mappings incomplete")
            require(not connection.execute("SELECT has_function_privilege(%s,%s,'EXECUTE')",
                    (outsider_name,session_sig)).fetchone()[0], "PUBLIC session function execution allowed")
            for sig in (identity_sig,get_sig,list_sig):
                require(not connection.execute("SELECT has_function_privilege(%s,%s,'EXECUTE')",
                        (outsider_name,sig)).fetchone()[0], "PUBLIC session helper execution allowed")

        def login_details(label_name, appname=None):
            login_name, login_password = users[label_name]
            details = dict(dsn, user=login_name, password=login_password)
            if appname:
                details["application_name"] = appname
            return details

        def session_call(label_name, request_value, *, project_id=None, appname=None, name="Session test"):
            with psycopg.connect(**login_details(label_name,appname)) as connection:
                return connection.execute(
                    "SELECT * FROM public.sv_candidate_create_for_session(%s,%s,%s,%s,%s,%s,%s)",
                    (project_id or project.project_id,request_value,uid(),name,
                     "OBJ-TEST","v1",datetime.now(timezone.utc))).fetchone()

        # The prior check deliberately revoked the main owner. Restore membership
        # in this disposable DB solely for the session-identity experiment.
        with psycopg.connect(**dsn) as connection:
            connection.execute("INSERT INTO project_member VALUES (%s,%s,%s,%s)",
                               (principal.organization_id,project.project_id,principal.user_id,"owner"))

        session_request = uid()
        print("SESSION EXPERIMENT: checking login and database permissions", flush=True)
        with ThreadPoolExecutor(max_workers=4) as pool:
            session_results = list(pool.map(lambda _: session_call("owner",session_request),range(4)))
        require(sum(row[0] == "created" for row in session_results) == 1
                and sum(row[0] == "replayed" for row in session_results) == 3
                and len({row[1] for row in session_results}) == 1, "session identity retry mismatch")
        require(session_call("owner",session_request,name="Different")[0] == "conflict",
                "session identity conflict missing")
        require(session_call("other_owner",session_request)[0] == "created",
                "distinct authenticated owner not isolated")
        require(session_call("viewer",uid())[0] == "not_found", "viewer session created draft")
        require(session_call("unmapped",uid())[0] == "not_found", "unmapped session created draft")
        require(session_call("owner",uid(),project_id=uid())[0] == "not_found",
                "session identity accepted foreign project")
        try:
            with psycopg.connect(**dict(login_details("owner"),password=secrets.token_hex(32))):
                raise RuntimeError("session login accepted incorrect credential")
        except psycopg.OperationalError:
            pass
        with psycopg.connect(**login_details("owner")) as connection:
            login_user, current = connection.execute("SELECT session_user,current_user").fetchone()
            require(login_user == users["owner"][0] and current == login_user,
                    "unexpected authenticated session")
            flags = connection.execute("""SELECT
                has_table_privilege(current_user,'public.sv_candidate_db_identity','SELECT'),
                has_table_privilege(current_user,'public.sv_candidate_assessment','INSERT'),
                has_schema_privilege(current_user,'public','CREATE'),
                has_function_privilege(current_user,%s,'EXECUTE'),
                has_function_privilege(current_user,%s,'EXECUTE')""",
                (function_sig,session_sig)).fetchone()
            require(flags == (False,False,False,False,True), "session login grants exceed experiment")
            try:
                connection.execute(sql.SQL("SET ROLE {}").format(sql.Identifier(users["other_owner"][0])))
            except psycopg.errors.InsufficientPrivilege:
                connection.rollback()
            else:
                raise RuntimeError("session login can assume other login role")
            try:
                connection.execute(sql.SQL("SET SESSION AUTHORIZATION {}")
                                   .format(sql.Identifier(users["other_owner"][0])))
            except psycopg.errors.InsufficientPrivilege:
                connection.rollback()
            else:
                raise RuntimeError("session login can change session authorization")
            try:
                connection.execute("UPDATE public.sv_candidate_db_identity SET active=true")
            except psycopg.errors.InsufficientPrivilege:
                connection.rollback()
            else:
                raise RuntimeError("session login can modify identity mapping")
            try:
                connection.execute("SELECT * FROM public.sv_candidate_create_assessment(%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (principal.organization_id,project.project_id,other_owner.user_id,uid(),uid(),
                     "Impersonation","OBJ-TEST","v1",datetime.now(timezone.utc)))
            except psycopg.errors.InsufficientPrivilege:
                connection.rollback()
            else:
                raise RuntimeError("session login can invoke actor-supplied function")
        with psycopg.connect(**dsn) as connection:
            rows = connection.execute("""SELECT creator_id FROM public.sv_candidate_assessment
                WHERE project_id=%s AND request_id=%s""", (project.project_id,session_request)).fetchall()
            require({str(row[0]) for row in rows} == {principal.user_id,other_owner.user_id},
                    "session identity attribution mismatch")

        # In-process HTTP candidate with real isolated PostgreSQL sessions and
        # synthetic test identities. The factory is deliberately local fixture
        # plumbing; it is not a production credential broker.
        import jwt
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from fastapi.testclient import TestClient
        from supervoid_engine_backend.auth import Binding, HumanAccess, TokenPolicy
        from supervoid_engine_backend.assessment_api_candidate import build_assessment_candidate_app

        class TrialDirectory:
            def resolve(self, issuer, subject, token_id):
                if issuer != "https://trial.example":
                    return None
                actor = {"owner":principal, "viewer":viewer, "foreign":foreign}.get(subject)
                return None if actor is None else Binding(actor,"developer")

        def connection_for_actor(actor):
            # The foreign actor deliberately receives the owner's connection;
            # repository identity checks must reject the mismatch before write.
            label_name = "viewer" if actor == viewer else "owner"
            return psycopg.connect(**login_details(label_name))

        trial_key = rsa.generate_private_key(public_exponent=65537,key_size=2048)
        trial_public = trial_key.public_key().public_bytes(
            serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo)
        access = HumanAccess(TokenPolicy("https://trial.example","portal","test-client",
                                        {"trial":trial_public}),TrialDirectory())
        session_service = Assessments(SessionBoundAssessmentCandidate(
            connection_for_actor,acknowledge_disposable_identity_risk=True))
        listing = session_service.list(principal,project.project_id,limit=1)
        require(len(listing["items"]) == 1 and listing["next_after"] is not None,
                "session list first page missing")
        following = session_service.list(principal,project.project_id,after=listing["next_after"],limit=1)
        require(len(following["items"]) == 1 and
                following["items"][0]["assessment_id"] > listing["items"][0]["assessment_id"],
                "session list ordering failed")
        try:
            session_service.list(foreign,project.project_id)
        except Missing:
            pass
        else:
            raise RuntimeError("foreign session listed assessments")
        def headers_for(subject):
            now = int(time.time())
            token = jwt.encode({"iss":"https://trial.example","aud":"portal","sub":subject,
                "client_id":"test-client","iat":now-1,"nbf":now-1,"exp":now+90,
                "jti":uid(),"scope":"projects:read projects:write"},trial_key,
                algorithm="RS256",headers={"typ":"at+jwt","kid":"trial"})
            return {"Authorization":"Bearer " + token}

        trial_path = "/api/v1/projects/" + project.project_id + "/assessments"
        trial_body = {"request_id":uid(),"name":"HTTP trial","objective_id":"OBJ-TEST",
                      "objective_revision":"v1"}
        print("SESSION EXPERIMENT: checking authenticated API and database session", flush=True)
        with TestClient(build_assessment_candidate_app(human=access,service=session_service)) as client:
            created = client.post(trial_path,json=trial_body,headers=headers_for("owner"))
            require(created.status_code == 201, "session API create refused")
            record = created.json()
            require(record.get("project_id") == project.project_id
                    and record.get("execution_authorized") is False, "session API record mismatch")
            replay = client.post(trial_path,json=trial_body,headers=headers_for("owner"))
            require(replay.status_code == 200 and replay.json() == record, "session API retry mismatch")
            detail_path = trial_path + "/" + record["assessment_id"]
            require(client.get(detail_path,headers=headers_for("viewer")).json() == record,
                    "session API viewer read failed")
            viewer_request = uid()
            foreign_request = uid()
            require(client.post(trial_path,json=trial_body | {"request_id":viewer_request},
                                headers=headers_for("viewer")).status_code == 404,
                    "session API viewer write accepted")
            require(client.post(trial_path,json=trial_body | {"request_id":foreign_request},
                                headers=headers_for("foreign")).status_code == 404,
                    "session API accepted mismatched database identity")
            require(client.get(detail_path,headers=headers_for("foreign")).status_code == 404,
                    "session API exposed record to mismatched identity")
            require(client.post(trial_path,json=trial_body | {"actor_id":principal.user_id},
                                headers=headers_for("foreign")).status_code == 422,
                    "session API accepted supplied actor")
            with psycopg.connect(**dsn) as connection:
                created_by = connection.execute("""SELECT creator_id FROM sv_candidate_assessment
                    WHERE assessment_id=%s""",(record["assessment_id"],)).fetchone()
                require(created_by is not None and str(created_by[0]) == principal.user_id,
                        "session API attribution mismatch")
                denied_count = connection.execute("""SELECT count(*) FROM sv_candidate_assessment
                    WHERE request_id IN (%s,%s)""",(viewer_request,foreign_request)).fetchone()[0]
                require(denied_count == 0, "session API denied request wrote a record")

        review_repo = session_service.repository
        require(review_repo.eligible(principal,project.project_id,"AE-OBJ-001","v1")
                and not review_repo.eligible(principal,project.project_id,"AE-OBJ-001","v2"),
                "exact eligibility failed")
        draft, fresh = session_service.create(principal,project.project_id,
            NewAssessment(uid(),"Synthetic review","AE-OBJ-001","v1"))
        require(fresh, "review creation refused")
        from hashlib import sha256
        source_hash = sha256(json.dumps(draft.public(),sort_keys=True,separators=(",",":")).encode()).hexdigest()
        item = dict(schema_version=1,mode="synthetic-review-reference",project_id=draft.project_id,
            assessment_id=draft.assessment_id,run_id=uid(),objective_id="AE-OBJ-001",revision="v1",
            draft_sha256=source_hash,plan_sha256="1"*64,report_sha256="2"*64,reported_control="INCONCLUSIVE",
            provenance="owner-submitted-unverified-reference",execution_authorized=False,security_verdict=None)
        attempt, created = uid(), int(time.time())
        def step(action):
            digest = sha256(json.dumps(item,sort_keys=True,separators=(",",":")).encode()).hexdigest()
            cmd = LabAttempt(attempt,item["plan_sha256"],source_hash,created,action,
                             digest if action=="complete" else None)
            try:
                return review_repo.lab_attempt(principal,draft,cmd)
            except Conflict:
                return "conflict"
        require(step("register")=="registered" and step("editor")=="conflict","lab ordering")
        with ThreadPoolExecutor(max_workers=4) as pool:
            attempts = list(pool.map(lambda _:step("claim"),range(4)))
        require(attempts.count("claimed")==1 and attempts.count("conflict")==3, "claim replay")
        for stage in ("baseline","reporter","editor","complete","complete"):
            require(step(stage)==stage,"attempt accounting")
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _:review_repo.submit_lab(principal,draft,item),range(4)))
        require(results == [item]*4 and review_repo.lab_history(principal,draft,None,26)==[item],
                "reference retry or history failed")
        for actor, payload, error in ((viewer,item,Missing),(foreign,item,Missing),
                                      (principal,item | {"report_sha256":"3"*64},Conflict)):
            try:
                review_repo.submit_lab(actor,draft,payload)
            except error:
                pass
            else:
                raise RuntimeError("unauthorized or conflicting reference accepted")
        legacy = item
        summary = dict(case_id="AE-CASE-001",expectation_id="AE-EXP-001",unit="AE-SAU-001",
            execution_id=uid(),editor_execution_id=uid(),execution="COMPLETE",recovery="verified",
            coverage="inconclusive",decision="denied",before="DRAFT",after="REVIEWED",committed=True,
            observation_complete=True,evidence_count=9,evidence_sha256="c"*64,
            editor_decision="allowed",editor_after="REVIEWED")
        item = legacy | dict(schema_version=2,run_id=uid(),plan_sha256="4"*64,
                             report_sha256="5"*64,summary=summary)
        attempt,created = uid(),int(time.time())
        for stage,expected in (("register","registered"),("claim","claimed"),("baseline","baseline"),
                               ("reporter","reporter"),("editor","editor"),("complete","complete")):
            require(step(stage)==expected,"detailed reference stage")
        require(review_repo.submit_lab(principal,draft,item)==item,"detailed reference refused")
        require(review_repo.lab_history(principal,draft,None,26)==sorted([legacy,item],key=lambda r:r["run_id"]),
                "mixed reference history drift")
        try:
            review_repo.submit_lab(principal,draft,item | {"summary":summary | {"committed":False}})
        except Conflict:
            pass
        else:
            raise RuntimeError("altered reference accepted")
        with psycopg.connect(**login_details("owner")) as connection:
            for relation in ("public.sv_candidate_lab_reference","public.sv_candidate_lab_attempt"):
                require(not connection.execute("""SELECT has_table_privilege(current_user,
                    %s,'SELECT,INSERT,UPDATE,DELETE')""",(relation,)).fetchone()[0],
                    "direct reference table privilege")

        # Exercise the repository's connection precondition with actual psycopg
        # connections; these credentials and the database are disposable.
        print("SESSION EXPERIMENT: checking unsuitable connections", flush=True)
        for mode in ("autocommit", "active"):
            for operation in ("create", "get"):
                connection = psycopg.connect(**login_details("owner"), autocommit=(mode == "autocommit"))
                if mode == "active":
                    connection.execute("SELECT 1")
                rejected_request = uid()
                candidate_service = Assessments(SessionBoundAssessmentCandidate(
                    lambda actor: connection, acknowledge_disposable_identity_risk=True))
                try:
                    if operation == "create":
                        candidate_service.create(principal, project.project_id,
                            NewAssessment(rejected_request, "Rejected connection", "OBJ-TEST", "v1"))
                    else:
                        candidate_service.get(principal, project.project_id, record["assessment_id"])
                except AssessmentConnectionUnavailable:
                    pass
                else:
                    raise RuntimeError("unsuitable connection accepted")
                require(connection.closed, "rejected connection not closed")
                with psycopg.connect(**dsn) as probe:
                    require(probe.execute("SELECT count(*) FROM sv_candidate_assessment WHERE request_id=%s",
                                         (rejected_request,)).fetchone()[0] == 0,
                            "unsuitable connection wrote a record")

        # Mapping revocation wins when its transaction holds the row first.
        session_appname = "svmap_" + uuid4().hex
        print("SESSION EXPERIMENT: checking mapping revocation", flush=True)
        map_lock = psycopg.connect(**dsn)
        try:
            map_lock.execute("""UPDATE public.sv_candidate_db_identity SET active=false
                WHERE login_role_oid=(SELECT oid FROM pg_catalog.pg_roles WHERE rolname=%s)""",
                (users["owner"][0],))
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(session_call,"owner",uid(),appname=session_appname)
                try:
                    deadline = time.monotonic() + 10
                    observed_wait = False
                    while time.monotonic() < deadline:
                        with psycopg.connect(**dsn) as probe:
                            observed_wait = probe.execute(
                                "SELECT EXISTS(SELECT 1 FROM pg_stat_activity WHERE application_name=%s AND wait_event_type='Lock')",
                                (session_appname,)).fetchone()[0]
                        if observed_wait or future.done():
                            break
                        time.sleep(0.1)
                    require(observed_wait, "mapping revocation lock wait not observed")
                finally:
                    map_lock.commit()
                require(future.result(timeout=10)[0] == "not_found", "revoked mapping created draft")
        finally:
            map_lock.close()

        if options.full_existing_schema:
            require(seed_service.get(seed_actor, seed_project.project_id) == seed_project,
                    "existing project changed during assessment trial")
        engine.dispose()
        engine = None
        # Delete only the exact container created above and its anonymous volume.
        actual_label = docker("inspect", "--format",
                              '{{index .Config.Labels "supervoid.qualify"}}', container).stdout.strip()
        require(actual_label == label, "container ownership label mismatch; preserve")
        docker("rm", "--force", "--volumes", container)
        container = None
        report = {"mode": "disposable-postgres-candidate",
                  "status": "pass", "project_migration": FULL_EXISTING_HEAD if options.full_existing_schema else "0001_projects",
                  "checks": ["parallel idempotency", "collision", "cross-scope",
                             "viewer", "disabled objective", "restricted role lock refusal",
                             "definer caller privileges", "function idempotency", "function conflict",
                             "concurrent demotion", "revoked member", "session-bound login experiment",
                             "authenticated session API candidate", "unsuitable connection refusal",
                             "mapping revocation race", "scoped lab references", "cleanup"],
                  "principal_binding_qualified": False,
                  "session_login_experiment": "pass",
                  "session_api_experiment": "pass",
                  "known_limitation": "Shared database caller can claim another project owner identity; browser-to-database binding remains unqualified",
                  "actual_agent_assessed": False, "production_migration_qualified": False}
        if options.full_existing_schema:
            report["existing_project_preserved"] = True
            report["existing_schema_scope"] = "synthetic 0001-to-0005 upgrade; candidate assessment schema is experimental"
        (output / "summary.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        complete = True
        print("DISPOSABLE POSTGRES CANDIDATE: PASS")
        print("Summary:", output / "summary.json")
    finally:
        if engine is not None:
            engine.dispose()
        if not complete and container is not None:
            print("Test failed; preserve disposable container:", name, flush=True)
        # Do not print credentials, Docker stderr, URL or container logs.


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as exc:
        print("QUALIFICATION REFUSED:", str(exc), flush=True)
        sys.exit(1)
    except Exception as exc:
        # Exception text can contain connection details; report type only.
        print("QUALIFICATION REFUSED:", type(exc).__name__, flush=True)
        sys.exit(1)
