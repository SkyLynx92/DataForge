-- Milestone 5: Experiments history table, model comparison support, RLS, and private artifacts storage.

-- ---------------------------------------------------------------------------
-- Experiments Table
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.experiments (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id uuid NOT NULL REFERENCES public.projects(id) ON DELETE CASCADE,
    dataset_id uuid NOT NULL REFERENCES public.datasets(id) ON DELETE CASCADE,
    preprocessing_config_id uuid REFERENCES public.preprocessing_configs(id) ON DELETE SET NULL,
    job_id uuid REFERENCES public.analysis_jobs(id) ON DELETE SET NULL,
    owner_id uuid NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    name text NOT NULL CHECK (char_length(trim(name)) BETWEEN 1 AND 120),
    task_type text NOT NULL CHECK (task_type IN ('classification', 'regression')),
    target_column text NOT NULL CHECK (char_length(trim(target_column)) BETWEEN 1 AND 255),
    status text NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')),
    config_json jsonb NOT NULL,
    metrics_json jsonb,
    best_model_name text,
    artifact_path text,
    error_code text,
    error_message_safe text,
    created_at timestamptz NOT NULL DEFAULT timezone('utc', now()),
    started_at timestamptz,
    finished_at timestamptz
);

-- ---------------------------------------------------------------------------
-- Indexes
-- ---------------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS idx_experiments_dataset_created
    ON public.experiments (dataset_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_experiments_project_created
    ON public.experiments (project_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_experiments_owner_status_created
    ON public.experiments (owner_id, status, created_at DESC);

-- ---------------------------------------------------------------------------
-- Least-Privilege Grants & Row Level Security
-- ---------------------------------------------------------------------------
REVOKE ALL ON public.experiments FROM anon, authenticated;

GRANT SELECT, INSERT, DELETE ON public.experiments TO authenticated;
GRANT UPDATE (
    status,
    metrics_json,
    best_model_name,
    artifact_path,
    error_code,
    error_message_safe,
    started_at,
    finished_at
) ON public.experiments TO authenticated;

ALTER TABLE public.experiments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.experiments FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS experiments_select_own ON public.experiments;
CREATE POLICY experiments_select_own
    ON public.experiments
    FOR SELECT
    TO authenticated
    USING ((SELECT auth.uid()) = owner_id);

DROP POLICY IF EXISTS experiments_insert_own ON public.experiments;
CREATE POLICY experiments_insert_own
    ON public.experiments
    FOR INSERT
    TO authenticated
    WITH CHECK (
        (SELECT auth.uid()) = owner_id
        AND (artifact_path IS NULL OR split_part(artifact_path, '/', 1) = (SELECT auth.uid())::text)
        AND EXISTS (
            SELECT 1
            FROM public.projects p
            WHERE p.id = project_id
              AND p.owner_id = (SELECT auth.uid())
        )
        AND EXISTS (
            SELECT 1
            FROM public.datasets d
            WHERE d.id = dataset_id
              AND d.owner_id = (SELECT auth.uid())
        )
        AND (
            preprocessing_config_id IS NULL
            OR EXISTS (
                SELECT 1
                FROM public.preprocessing_configs c
                WHERE c.id = preprocessing_config_id
                  AND c.owner_id = (SELECT auth.uid())
            )
        )
    );

DROP POLICY IF EXISTS experiments_update_own ON public.experiments;
CREATE POLICY experiments_update_own
    ON public.experiments
    FOR UPDATE
    TO authenticated
    USING ((SELECT auth.uid()) = owner_id)
    WITH CHECK (
        (SELECT auth.uid()) = owner_id
        AND (artifact_path IS NULL OR split_part(artifact_path, '/', 1) = (SELECT auth.uid())::text)
        AND EXISTS (
            SELECT 1
            FROM public.projects p
            WHERE p.id = project_id
              AND p.owner_id = (SELECT auth.uid())
        )
        AND EXISTS (
            SELECT 1
            FROM public.datasets d
            WHERE d.id = dataset_id
              AND d.owner_id = (SELECT auth.uid())
        )
        AND (
            preprocessing_config_id IS NULL
            OR EXISTS (
                SELECT 1
                FROM public.preprocessing_configs c
                WHERE c.id = preprocessing_config_id
                  AND c.owner_id = (SELECT auth.uid())
            )
        )
    );

DROP POLICY IF EXISTS experiments_delete_own ON public.experiments;
CREATE POLICY experiments_delete_own
    ON public.experiments
    FOR DELETE
    TO authenticated
    USING ((SELECT auth.uid()) = owner_id);

-- ---------------------------------------------------------------------------
-- Private Storage Bucket & Owner-Scoped Storage RLS for Model Artifacts
-- ---------------------------------------------------------------------------
INSERT INTO storage.buckets (id, name, public, file_size_limit)
VALUES ('dataforge-artifacts', 'dataforge-artifacts', false, 104857600)
ON CONFLICT (id) DO UPDATE
SET public = false,
    file_size_limit = EXCLUDED.file_size_limit;

DROP POLICY IF EXISTS artifacts_objects_select_own ON storage.objects;
CREATE POLICY artifacts_objects_select_own
    ON storage.objects
    FOR SELECT
    TO authenticated
    USING (
        bucket_id = 'dataforge-artifacts'
        AND (storage.foldername(name))[1] = (SELECT auth.uid())::text
    );

DROP POLICY IF EXISTS artifacts_objects_insert_own ON storage.objects;
CREATE POLICY artifacts_objects_insert_own
    ON storage.objects
    FOR INSERT
    TO authenticated
    WITH CHECK (
        bucket_id = 'dataforge-artifacts'
        AND (storage.foldername(name))[1] = (SELECT auth.uid())::text
    );

DROP POLICY IF EXISTS artifacts_objects_delete_own ON storage.objects;
CREATE POLICY artifacts_objects_delete_own
    ON storage.objects
    FOR DELETE
    TO authenticated
    USING (
        bucket_id = 'dataforge-artifacts'
        AND (storage.foldername(name))[1] = (SELECT auth.uid())::text
    );
