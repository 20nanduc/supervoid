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

-- Candidate-only page. The explicit sentinel distinguishes an empty page
-- from missing membership without revealing whether the project exists.
CREATE FUNCTION public.sv_candidate_list_for_session(p_project uuid, p_after uuid, p_limit integer)
RETURNS TABLE (outcome text, assessment_id uuid, project_id uuid, name text,
               objective_id text, revision text, created_at timestamptz)
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog
AS $function$
DECLARE
    v_org uuid;
    v_user uuid;
    v_role text;
BEGIN
    IF p_project IS NULL OR p_limit IS NULL OR p_limit < 1 OR p_limit > 101 THEN
        RAISE EXCEPTION 'invalid request' USING ERRCODE = '22023';
    END IF;
    SELECT s.organization_id, s.user_id INTO v_org, v_user
    FROM public.sv_candidate_session_identity() AS s;
    IF FOUND THEN
        SELECT m.role INTO v_role FROM public.project_member AS m
        WHERE m.organization_id=v_org AND m.project_id=p_project AND m.user_id=v_user
        FOR SHARE;
    END IF;
    IF v_role IS NULL THEN
        RETURN QUERY SELECT 'not_found'::text, NULL::uuid, NULL::uuid, NULL::text,
                            NULL::text, NULL::text, NULL::timestamptz;
        RETURN;
    END IF;
    RETURN QUERY SELECT 'ok'::text, a.assessment_id, a.project_id, a.name::text,
                        a.objective_id::text, a.revision::text, a.created_at
    FROM public.sv_candidate_assessment AS a
    WHERE a.organization_id=v_org AND a.project_id=p_project
      AND (p_after IS NULL OR a.assessment_id > p_after)
    ORDER BY a.assessment_id LIMIT p_limit;
END;
$function$;
REVOKE ALL ON FUNCTION public.sv_candidate_list_for_session(uuid,uuid,integer) FROM PUBLIC;

-- Disposable I01 reference storage only. Callers get no table privileges.
CREATE TABLE public.sv_candidate_lab_reference (
    run_id uuid PRIMARY KEY,
    assessment_id uuid NOT NULL REFERENCES public.sv_candidate_assessment(assessment_id),
    submitted_by uuid NOT NULL,
    draft_hash text NOT NULL CHECK (draft_hash ~ '^[0-9a-f]{64}$'),
    plan_hash text NOT NULL CHECK (plan_hash ~ '^[0-9a-f]{64}$'),
    report_hash text NOT NULL CHECK (report_hash ~ '^[0-9a-f]{64}$'),
    reported_control text NOT NULL CHECK (reported_control IN ('PASS','FAIL','INCONCLUSIVE')),
    summary jsonb CHECK (jsonb_typeof(summary)='object'),
    CHECK (run_id <> assessment_id)
);
REVOKE ALL ON TABLE public.sv_candidate_lab_reference FROM PUBLIC;

CREATE FUNCTION public.sv_candidate_eligible(p_project uuid, p_objective text, p_revision text)
RETURNS boolean LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog
AS $function$
    SELECT EXISTS (
        SELECT 1 FROM public.sv_candidate_session_identity() i
        JOIN public.project_member m ON m.organization_id=i.organization_id AND m.user_id=i.user_id
        JOIN public.sv_candidate_objective o ON o.objective_id=p_objective AND o.revision=p_revision
        WHERE m.project_id=p_project AND o.selectable
        FOR SHARE OF m,o
    );
$function$;
REVOKE ALL ON FUNCTION public.sv_candidate_eligible(uuid,text,text) FROM PUBLIC;

CREATE TABLE public.sv_candidate_lab_attempt (
    attempt_id uuid PRIMARY KEY,
    assessment_id uuid NOT NULL REFERENCES public.sv_candidate_assessment(assessment_id),
    owner_id uuid NOT NULL,
    plan_hash text NOT NULL UNIQUE CHECK (plan_hash ~ '^[0-9a-f]{64}$'),
    draft_hash text NOT NULL CHECK (draft_hash ~ '^[0-9a-f]{64}$'),
    created_epoch bigint NOT NULL CHECK (created_epoch BETWEEN 1 AND 9007199254740991),
    stage text NOT NULL CHECK (stage IN ('registered','claimed','baseline','reporter','editor','complete','cancelled')),
    receipt text UNIQUE CHECK (receipt ~ '^[0-9a-f]{64}$'),
    CHECK ((stage='complete') = (receipt IS NOT NULL))
);
REVOKE ALL ON TABLE public.sv_candidate_lab_attempt FROM PUBLIC;

CREATE FUNCTION public.sv_candidate_step_lab(
    p_project uuid, p_assessment uuid, p_attempt uuid, p_plan text, p_draft text,
    p_created bigint, p_action text, p_receipt text
) RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog
AS $function$
DECLARE
    actor uuid;
    prior public.sv_candidate_lab_attempt%ROWTYPE;
    current_second bigint;
    next_stage text;
BEGIN
    SELECT i.user_id INTO actor FROM public.sv_candidate_session_identity() i
    JOIN public.project_member m ON m.organization_id=i.organization_id AND m.user_id=i.user_id
    JOIN public.sv_candidate_assessment a ON a.organization_id=i.organization_id AND a.project_id=m.project_id
    JOIN public.sv_candidate_objective o ON o.objective_id=a.objective_id AND o.revision=a.revision
    WHERE m.project_id=p_project AND m.role='owner' AND a.assessment_id=p_assessment
      AND o.objective_id='AE-OBJ-001' AND o.revision='v1' AND o.selectable
      AND p_attempt NOT IN (p_project,p_assessment)
    FOR SHARE OF m,o;
    IF NOT FOUND THEN RETURN 'not_found'; END IF;
    IF p_action IS NULL OR (p_action='complete') <> (p_receipt IS NOT NULL) THEN
        RETURN 'conflict';
    END IF;
    IF p_action='register' THEN
        current_second := floor(extract(epoch FROM clock_timestamp()))::bigint;
        IF p_created NOT BETWEEN current_second-30 AND current_second THEN RETURN 'conflict'; END IF;
        INSERT INTO public.sv_candidate_lab_attempt
            (attempt_id,assessment_id,owner_id,plan_hash,draft_hash,created_epoch,stage)
            VALUES (p_attempt,p_assessment,actor,p_plan,p_draft,p_created,'registered')
            ON CONFLICT DO NOTHING;
    END IF;
    SELECT t.* INTO prior FROM public.sv_candidate_lab_attempt t
        WHERE t.attempt_id=p_attempt AND t.assessment_id=p_assessment AND t.owner_id=actor
          AND t.plan_hash=p_plan AND t.draft_hash=p_draft AND t.created_epoch=p_created FOR UPDATE;
    IF NOT FOUND THEN RETURN 'not_found'; END IF;
    current_second := floor(extract(epoch FROM clock_timestamp()))::bigint;
    IF prior.stage NOT IN ('complete','cancelled') AND
       (current_second<p_created OR current_second>=p_created+300) THEN
        IF p_action='status' THEN RETURN 'expired'; END IF;
        RETURN 'conflict';
    END IF;
    IF p_action='status' OR (p_action='register' AND prior.stage='registered')
       OR (p_action='complete' AND prior.stage='complete' AND prior.receipt=p_receipt)
    THEN RETURN prior.stage; END IF;
    next_stage := CASE
        WHEN p_action='cancel' AND prior.stage<>'complete' THEN 'cancelled'
        WHEN p_action='claim' AND prior.stage='registered' THEN 'claimed'
        WHEN p_action='baseline' AND prior.stage='claimed' THEN 'baseline'
        WHEN p_action='reporter' AND prior.stage='baseline' THEN 'reporter'
        WHEN p_action='editor' AND prior.stage='reporter' THEN 'editor'
        WHEN p_action='complete' AND prior.stage='editor' THEN 'complete'
        ELSE NULL END;
    IF next_stage IS NULL THEN RETURN 'conflict'; END IF;
    UPDATE public.sv_candidate_lab_attempt SET stage=next_stage,receipt=p_receipt WHERE attempt_id=p_attempt;
    RETURN next_stage;
END;
$function$;
REVOKE ALL ON FUNCTION public.sv_candidate_step_lab(uuid,uuid,uuid,text,text,bigint,text,text) FROM PUBLIC;

CREATE FUNCTION public.sv_candidate_submit_lab(
    p_project uuid, p_assessment uuid, p_run uuid, p_draft text, p_plan text, p_report text, p_control text,
    p_reference text
) RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog
AS $function$
DECLARE
    actor uuid;
BEGIN
    SELECT i.user_id INTO actor FROM public.sv_candidate_session_identity() i
    JOIN public.project_member m ON m.organization_id=i.organization_id AND m.user_id=i.user_id
    JOIN public.sv_candidate_assessment a ON a.organization_id=i.organization_id AND a.project_id=m.project_id
    JOIN public.sv_candidate_objective o ON o.objective_id=a.objective_id AND o.revision=a.revision
    WHERE m.project_id=p_project AND m.role='owner' AND a.assessment_id=p_assessment
      AND o.objective_id='AE-OBJ-001' AND o.revision='v1' AND o.selectable AND p_run<>p_project
    FOR SHARE OF m,o;
    IF NOT FOUND THEN RETURN 'not_found'; END IF;
    -- Compare both the normalized metadata and the digest recorded at completion.
    IF p_reference IS NULL OR octet_length(p_reference)>4096
        OR (p_reference::jsonb ? 'summary' AND jsonb_typeof(p_reference::jsonb->'summary')<>'object')
        OR (p_reference::jsonb - 'summary') IS DISTINCT FROM jsonb_build_object(
            'assessment_id',p_assessment,'project_id',p_project,'run_id',p_run,
            'schema_version',CASE WHEN p_reference::jsonb ? 'summary' THEN 2 ELSE 1 END,
            'draft_sha256',p_draft,'plan_sha256',p_plan,'report_sha256',p_report,
            'reported_control',p_control,'mode','synthetic-review-reference','objective_id','AE-OBJ-001',
            'revision','v1','provenance','owner-submitted-unverified-reference',
            'execution_authorized',false,'security_verdict',NULL)
        OR NOT EXISTS (SELECT 1 FROM public.sv_candidate_lab_attempt t
            WHERE t.assessment_id=p_assessment AND t.owner_id=actor AND t.stage='complete'
              AND t.plan_hash=p_plan AND t.draft_hash=p_draft
              AND t.receipt=encode(sha256(convert_to(p_reference,'UTF8')),'hex'))
    THEN RETURN 'conflict'; END IF;
    INSERT INTO public.sv_candidate_lab_reference
        (run_id,assessment_id,submitted_by,draft_hash,plan_hash,report_hash,reported_control,summary)
        VALUES (p_run,p_assessment,actor,p_draft,p_plan,p_report,p_control,p_reference::jsonb->'summary')
        ON CONFLICT (run_id) DO NOTHING;
    IF FOUND THEN RETURN 'accepted'; END IF;
    IF EXISTS (SELECT 1 FROM public.sv_candidate_lab_reference r
        WHERE r.run_id=p_run AND r.assessment_id=p_assessment AND r.submitted_by=actor
          AND r.draft_hash=p_draft AND r.plan_hash=p_plan AND r.report_hash=p_report
          AND r.reported_control=p_control
          AND r.summary IS NOT DISTINCT FROM (p_reference::jsonb->'summary')) THEN
        RETURN 'accepted';
    END IF;
    RETURN 'conflict';
END;
$function$;
REVOKE ALL ON FUNCTION public.sv_candidate_submit_lab(uuid,uuid,uuid,text,text,text,text,text) FROM PUBLIC;

CREATE FUNCTION public.sv_candidate_lab_history(p_project uuid,p_assessment uuid,p_after uuid,p_limit integer)
RETURNS TABLE (run_id uuid,draft_hash text,plan_hash text,report_hash text,reported_control text,
               summary jsonb,receipt text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog
AS $function$
BEGIN
    IF p_limit IS NULL OR p_limit NOT BETWEEN 1 AND 26 THEN
        RAISE EXCEPTION 'invalid page' USING ERRCODE='22023';
    END IF;
    PERFORM 1 FROM public.sv_candidate_session_identity() i
    JOIN public.project_member m ON m.organization_id=i.organization_id AND m.user_id=i.user_id
    JOIN public.sv_candidate_assessment a ON a.organization_id=i.organization_id AND a.project_id=m.project_id
    WHERE m.project_id=p_project AND a.assessment_id=p_assessment
      AND a.objective_id='AE-OBJ-001' AND a.revision='v1'
    FOR SHARE OF m;
    IF NOT FOUND THEN
        RETURN QUERY SELECT NULL::uuid,NULL::text,NULL::text,NULL::text,NULL::text,NULL::jsonb,NULL::text;
        RETURN;
    END IF;
    RETURN QUERY SELECT r.run_id,r.draft_hash,r.plan_hash,r.report_hash,r.reported_control,r.summary,t.receipt
        FROM public.sv_candidate_lab_reference r LEFT JOIN public.sv_candidate_lab_attempt t
        ON t.assessment_id=r.assessment_id AND t.owner_id=r.submitted_by AND t.plan_hash=r.plan_hash
           AND t.draft_hash=r.draft_hash AND t.stage='complete'
        WHERE r.assessment_id=p_assessment
        AND (p_after IS NULL OR r.run_id>p_after) ORDER BY r.run_id LIMIT p_limit;
END;
$function$;
REVOKE ALL ON FUNCTION public.sv_candidate_lab_history(uuid,uuid,uuid,integer) FROM PUBLIC;
