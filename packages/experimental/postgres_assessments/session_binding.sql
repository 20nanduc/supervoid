-- DISPOSABLE DATABASE EXPERIMENT ONLY. Not a platform migration.
-- Requires schema.sql and create_assessment_function.sql in the same empty
-- disposable database. Mapping administration and grants are harness-owned.
-- This does not prove that a browser identity maps to a database login.
CREATE TABLE public.sv_candidate_db_identity (
    login_role_oid oid PRIMARY KEY,
    organization_id uuid NOT NULL,
    user_id uuid NOT NULL,
    active boolean NOT NULL DEFAULT false
);
REVOKE ALL ON TABLE public.sv_candidate_db_identity FROM PUBLIC;

CREATE FUNCTION public.sv_candidate_create_for_session(
    p_project uuid, p_request uuid, p_assessment uuid, p_name text,
    p_objective text, p_revision text, p_created_at timestamptz
) RETURNS TABLE (
    outcome text, assessment_id uuid, project_id uuid, name text,
    objective_id text, revision text, created_at timestamptz
)
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog
AS $function$
DECLARE
    v_org uuid;
    v_user uuid;
BEGIN
    -- This row lock also makes mapping revocation serialize with creation.
    -- Only an authenticated, active, non-superuser login can have a mapping.
    SELECT i.organization_id, i.user_id INTO v_org, v_user
    FROM public.sv_candidate_db_identity AS i
    JOIN pg_catalog.pg_roles AS r ON r.oid = i.login_role_oid
    WHERE r.rolname = session_user AND r.rolcanlogin
      AND NOT r.rolsuper AND NOT r.rolcreaterole AND NOT r.rolbypassrls
      AND i.active
    FOR SHARE OF i;
    IF NOT FOUND THEN
        RETURN QUERY SELECT 'not_found'::text, NULL::uuid, NULL::uuid, NULL::text,
                            NULL::text, NULL::text, NULL::timestamptz;
        RETURN;
    END IF;

    -- The nested candidate retains current membership, objective, idempotency
    -- and project checks. No caller-provided organization or actor is accepted.
    RETURN QUERY SELECT * FROM public.sv_candidate_create_assessment(
        v_org, p_project, v_user, p_request, p_assessment, p_name,
        p_objective, p_revision, p_created_at);
END;
$function$;
REVOKE ALL ON FUNCTION public.sv_candidate_create_for_session(
    uuid,uuid,uuid,text,text,text,timestamptz
) FROM PUBLIC;

-- Read-only, self-scoped identity: the row lock is held until transaction end,
-- preventing mapping reassignment between the check and an assessment operation.
CREATE FUNCTION public.sv_candidate_session_identity()
RETURNS TABLE (organization_id uuid, user_id uuid)
LANGUAGE sql SECURITY DEFINER
SET search_path = pg_catalog
AS $function$
    SELECT i.organization_id, i.user_id
    FROM public.sv_candidate_db_identity AS i
    JOIN pg_catalog.pg_roles AS r ON r.oid = i.login_role_oid
    WHERE r.rolname = session_user AND r.rolcanlogin
      AND NOT r.rolsuper AND NOT r.rolcreaterole AND NOT r.rolbypassrls
      AND i.active
    FOR SHARE OF i
$function$;
REVOKE ALL ON FUNCTION public.sv_candidate_session_identity() FROM PUBLIC;

-- A read checks current project membership inside the same transaction and
-- does not reveal whether an inaccessible assessment exists.
CREATE FUNCTION public.sv_candidate_get_for_session(p_project uuid, p_assessment uuid)
RETURNS TABLE (assessment_id uuid, project_id uuid, name text,
               objective_id text, revision text, created_at timestamptz)
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog
AS $function$
DECLARE
    v_org uuid;
    v_user uuid;
    v_role text;
BEGIN
    SELECT s.organization_id, s.user_id INTO v_org, v_user
    FROM public.sv_candidate_session_identity() AS s;
    IF NOT FOUND THEN RETURN; END IF;
    SELECT m.role INTO v_role FROM public.project_member AS m
    WHERE m.organization_id=v_org AND m.project_id=p_project AND m.user_id=v_user
    FOR SHARE;
    IF NOT FOUND THEN RETURN; END IF;
    RETURN QUERY SELECT a.assessment_id, a.project_id, a.name::text,
                        a.objective_id::text, a.revision::text, a.created_at
    FROM public.sv_candidate_assessment AS a
    WHERE a.organization_id=v_org AND a.project_id=p_project
      AND a.assessment_id=p_assessment;
END;
$function$;
REVOKE ALL ON FUNCTION public.sv_candidate_get_for_session(uuid,uuid) FROM PUBLIC;
