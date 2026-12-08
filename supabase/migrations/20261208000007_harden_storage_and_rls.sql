-- Milestone 8: Harden Storage bucket MIME/size limits, function search_path, and experiment RLS.
--
-- Transaction note:
--   Consistent with migrations 1-6, this file omits top-level BEGIN/COMMIT because
--   `supabase db push` wraps each migration in a transaction automatically.
--
-- Pre-apply read-only verification query (run before applying to detect legacy rows
-- that would violate the hardened experiments RLS predicates; modifies nothing):
--   SELECT e.id, e.project_id, e.dataset_id, e.preprocessing_config_id, e.job_id
--   FROM public.experiments e
--   LEFT JOIN public.datasets d ON d.id = e.dataset_id
--   LEFT JOIN public.preprocessing_configs c ON c.id = e.preprocessing_config_id
--   LEFT JOIN public.analysis_jobs j ON j.id = e.job_id
--   WHERE d.id IS NULL
--      OR d.project_id IS DISTINCT FROM e.project_id
--      OR d.owner_id IS DISTINCT FROM e.owner_id
--      OR (
--          e.preprocessing_config_id IS NOT NULL
--          AND (
--              c.id IS NULL
--              OR c.dataset_id IS DISTINCT FROM e.dataset_id
--              OR c.owner_id IS DISTINCT FROM e.owner_id
--          )
--      )
--      OR (
--          e.job_id IS NOT NULL
--          AND (
--              j.id IS NULL
--              OR j.dataset_id IS DISTINCT FROM e.dataset_id
--              OR j.owner_id IS DISTINCT FROM e.owner_id
--          )
--      );

-- ---------------------------------------------------------------------------
-- 1. Lock search_path on trigger functions & add preprocessing_configs trigger
-- ---------------------------------------------------------------------------
ALTER FUNCTION public.set_projects_updated_at()
    SET search_path = '';

CREATE OR REPLACE FUNCTION public.set_preprocessing_configs_updated_at()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
    NEW.updated_at = timezone('utc', now());
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_preprocessing_configs_updated_at ON public.preprocessing_configs;
CREATE TRIGGER trg_preprocessing_configs_updated_at
    BEFORE UPDATE ON public.preprocessing_configs
    FOR EACH ROW
    EXECUTE FUNCTION public.set_preprocessing_configs_updated_at();

-- ---------------------------------------------------------------------------
-- 2. Enforce project-dataset and dataset-preprocessing consistency in experiments RLS
-- ---------------------------------------------------------------------------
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
              AND d.project_id = project_id
              AND d.owner_id = (SELECT auth.uid())
        )
        AND (
            preprocessing_config_id IS NULL
            OR EXISTS (
                SELECT 1
                FROM public.preprocessing_configs c
                WHERE c.id = preprocessing_config_id
                  AND c.dataset_id = dataset_id
                  AND c.owner_id = (SELECT auth.uid())
            )
        )
        AND (
            job_id IS NULL
            OR EXISTS (
                SELECT 1
                FROM public.analysis_jobs j
                WHERE j.id = job_id
                  AND j.dataset_id = dataset_id
                  AND j.owner_id = (SELECT auth.uid())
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
              AND d.project_id = project_id
              AND d.owner_id = (SELECT auth.uid())
        )
        AND (
            preprocessing_config_id IS NULL
            OR EXISTS (
                SELECT 1
                FROM public.preprocessing_configs c
                WHERE c.id = preprocessing_config_id
                  AND c.dataset_id = dataset_id
                  AND c.owner_id = (SELECT auth.uid())
            )
        )
        AND (
            job_id IS NULL
            OR EXISTS (
                SELECT 1
                FROM public.analysis_jobs j
                WHERE j.id = job_id
                  AND j.dataset_id = dataset_id
                  AND j.owner_id = (SELECT auth.uid())
            )
        )
    );

-- ---------------------------------------------------------------------------
-- 3. Restrict private Storage bucket MIME types and align file size limits
-- ---------------------------------------------------------------------------
UPDATE storage.buckets
SET public = false,
    file_size_limit = 10485760,
    allowed_mime_types = ARRAY[
        'text/csv',
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    ]
WHERE id = 'datasets';

UPDATE storage.buckets
SET public = false,
    file_size_limit = 52428800,
    allowed_mime_types = ARRAY[
        'application/pdf',
        'application/octet-stream'
    ]
WHERE id = 'dataforge-artifacts';
