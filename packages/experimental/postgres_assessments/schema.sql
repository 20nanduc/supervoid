-- TEST CANDIDATE ONLY. Run exclusively in an explicitly created disposable
-- PostgreSQL database already containing the candidate's project tables.
-- Not an Alembic migration and never run by the local platform.
CREATE TABLE sv_candidate_objective (
    objective_id varchar(128) NOT NULL,
    revision varchar(128) NOT NULL,
    selectable boolean NOT NULL DEFAULT false,
    PRIMARY KEY (objective_id, revision)
);
CREATE TABLE sv_candidate_assessment (
    assessment_id uuid PRIMARY KEY,
    organization_id uuid NOT NULL,
    project_id uuid NOT NULL,
    creator_id uuid NOT NULL,
    request_id uuid NOT NULL,
    name varchar(120) NOT NULL,
    objective_id varchar(128) NOT NULL,
    revision varchar(128) NOT NULL,
    created_at timestamptz NOT NULL,
    CONSTRAINT sv_candidate_name_nonempty CHECK (char_length(trim(name)) > 0),
    CONSTRAINT sv_candidate_project_fk FOREIGN KEY (organization_id, project_id)
        REFERENCES project (organization_id, project_id),
    CONSTRAINT sv_candidate_objective_fk FOREIGN KEY (objective_id, revision)
        REFERENCES sv_candidate_objective (objective_id, revision),
    CONSTRAINT sv_candidate_request_unique
        UNIQUE (organization_id, project_id, creator_id, request_id)
);
