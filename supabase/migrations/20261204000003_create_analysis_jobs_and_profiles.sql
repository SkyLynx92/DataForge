-- Milestone 3: Asynchronous analysis jobs table, indexes, grants, and Row Level Security.

-- ---------------------------------------------------------------------------
-- Analysis Jobs Table
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.analysis_jobs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    dataset_id uuid NOT NULL REFERENCES public.datasets(id) ON DELETE CASCADE,
    owner_id uuid NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    job_type text NOT NULL CHECK (job_type IN ('profile', 'eda', 'train', 'report')),
    status text NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')),
    progress integer NOT NULL DEFAULT 0 CHECK (progress BETWEEN 0 AND 100),
    error_code text,
    error_message_safe text,
    result_json jsonb,
    created_at timestamptz NOT NULL DEFAULT timezone('utc', now()),
    started_at timestamptz,
    finished_at timestamptz
);

-- ---------------------------------------------------------------------------
-- Indexes
-- ---------------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS idx_analysis_jobs_dataset_type_created
    ON public.analysis_jobs (dataset_id, job_type, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_analysis_jobs_owner_status
    ON public.analysis_jobs (owner_id, status, created_at DESC);

-- ---------------------------------------------------------------------------
-- Least-Privilege Grants & Row Level Security
-- ---------------------------------------------------------------------------
REVOKE ALL ON public.analysis_jobs FROM anon, authenticated;

GRANT SELECT, INSERT, DELETE ON public.analysis_jobs TO authenticated;
GRANT UPDATE (
    status,
    progress,
    error_code,
    error_message_safe,
    result_json,
    started_at,
    finished_at
) ON public.analysis_jobs TO authenticated;

ALTER TABLE public.analysis_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.analysis_jobs FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS analysis_jobs_select_own ON public.analysis_jobs;
CREATE POLICY analysis_jobs_select_own
    ON public.analysis_jobs
    FOR SELECT
    TO authenticated
    USING ((SELECT auth.uid()) = owner_id);

DROP POLICY IF EXISTS analysis_jobs_insert_own ON public.analysis_jobs;
CREATE POLICY analysis_jobs_insert_own
    ON public.analysis_jobs
    FOR INSERT
    TO authenticated
    WITH CHECK (
        (SELECT auth.uid()) = owner_id
        AND EXISTS (
            SELECT 1
            FROM public.datasets d
            WHERE d.id = dataset_id
              AND d.owner_id = (SELECT auth.uid())
        )
    );

DROP POLICY IF EXISTS analysis_jobs_update_own ON public.analysis_jobs;
CREATE POLICY analysis_jobs_update_own
    ON public.analysis_jobs
    FOR UPDATE
    TO authenticated
    USING ((SELECT auth.uid()) = owner_id)
    WITH CHECK (
        (SELECT auth.uid()) = owner_id
        AND EXISTS (
            SELECT 1
            FROM public.datasets d
            WHERE d.id = dataset_id
              AND d.owner_id = (SELECT auth.uid())
        )
    );

DROP POLICY IF EXISTS analysis_jobs_delete_own ON public.analysis_jobs;
CREATE POLICY analysis_jobs_delete_own
    ON public.analysis_jobs
    FOR DELETE
    TO authenticated
    USING ((SELECT auth.uid()) = owner_id);
