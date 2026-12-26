-- Research candidate only; not a platform migration.
-- Caller supplies the identity, so the calling service must authenticate and
-- bind it. Do not expose this function to untrusted database clients.
CREATE FUNCTION public.sv_candidate_create_assessment(
    p_org uuid, p_project uuid, p_actor uuid, p_request uuid,
    p_assessment uuid, p_name text, p_objective text, p_revision text,
    p_created_at timestamptz
) RETURNS TABLE (
    outcome text, assessment_id uuid, project_id uuid, name text,
    objective_id text, revision text, created_at timestamptz
)
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog
AS $function$
DECLARE
    member_role text;
    enabled boolean;
    existing public.sv_candidate_assessment%ROWTYPE;
BEGIN
    IF p_org IS NULL OR p_project IS NULL OR p_actor IS NULL OR p_request IS NULL
       OR p_assessment IS NULL OR p_project = p_assessment
       OR p_name IS NULL OR length(p_name) < 1 OR length(p_name) > 120
       OR p_name <> btrim(p_name) OR p_name ~ '[[:cntrl:]]'
       OR p_objective IS NULL OR p_objective !~ '^[A-Za-z][A-Za-z0-9_.:-]{0,127}$'
       OR p_revision IS NULL OR p_revision !~ '^[A-Za-z][A-Za-z0-9_.:-]{0,127}$'
       OR p_created_at IS NULL OR NOT isfinite(p_created_at) THEN
        RAISE EXCEPTION 'invalid request' USING ERRCODE = '22023';
    END IF;

    SELECT m.role INTO member_role FROM public.project_member AS m
      WHERE m.organization_id=p_org AND m.project_id=p_project AND m.user_id=p_actor
      FOR SHARE;
    IF NOT FOUND OR member_role <> 'owner' THEN
        RETURN QUERY SELECT 'not_found'::text, NULL::uuid, NULL::uuid, NULL::text,
                            NULL::text, NULL::text, NULL::timestamptz;
        RETURN;
    END IF;
    SELECT o.selectable INTO enabled FROM public.sv_candidate_objective AS o
      WHERE o.objective_id=p_objective AND o.revision=p_revision FOR SHARE;
    IF NOT FOUND OR NOT enabled THEN
        RETURN QUERY SELECT 'unavailable'::text, NULL::uuid, NULL::uuid, NULL::text,
                            NULL::text, NULL::text, NULL::timestamptz;
        RETURN;
    END IF;

    INSERT INTO public.sv_candidate_assessment AS a
      (assessment_id,organization_id,project_id,creator_id,request_id,name,objective_id,revision,created_at)
      VALUES (p_assessment,p_org,p_project,p_actor,p_request,p_name,p_objective,p_revision,p_created_at)
      ON CONFLICT ON CONSTRAINT sv_candidate_request_unique DO NOTHING
      RETURNING a.* INTO existing;
    IF FOUND THEN
        RETURN QUERY SELECT 'created'::text, existing.assessment_id, existing.project_id,
                            existing.name::text, existing.objective_id::text,
                            existing.revision::text, existing.created_at;
        RETURN;
    END IF;
    SELECT a.* INTO existing FROM public.sv_candidate_assessment AS a
      WHERE a.organization_id=p_org AND a.project_id=p_project
        AND a.creator_id=p_actor AND a.request_id=p_request;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'idempotency record unavailable' USING ERRCODE = '40001';
    END IF;
    IF existing.name <> p_name OR existing.objective_id <> p_objective OR existing.revision <> p_revision THEN
        RETURN QUERY SELECT 'conflict'::text, NULL::uuid, NULL::uuid, NULL::text,
                            NULL::text, NULL::text, NULL::timestamptz;
        RETURN;
    END IF;
    RETURN QUERY SELECT 'replayed'::text, existing.assessment_id, existing.project_id,
                        existing.name::text, existing.objective_id::text,
                        existing.revision::text, existing.created_at;
END;
$function$;
-- This statement must execute in the SAME transaction as CREATE.
REVOKE ALL ON FUNCTION public.sv_candidate_create_assessment(
    uuid,uuid,uuid,uuid,uuid,text,text,text,timestamptz
) FROM PUBLIC;
