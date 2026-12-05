-- Milestone 6: Grounded AI reports metadata, RLS, and private PDF artifact storage.

-- ---------------------------------------------------------------------------
-- Reports Table
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.reports (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id uuid NOT NULL REFERENCES public.projects(id) ON DELETE CASCADE,
    dataset_id uuid NOT NULL REFERENCES public.datasets(id) ON DELETE CASCADE,
    experiment_id uuid REFERENCES public.experiments(id) ON DELETE SET NULL,
    owner_id uuid NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    title text NOT NULL CHECK (char_length(trim(title)) BETWEEN 1 AND 160),
    report_type text NOT NULL CHECK (report_type IN ('full', 'profile_eda', 'experiment')),
    sections_json jsonb NOT NULL DEFAULT '{}'::jsonb,
    storage_path text NOT NULL CHECK (char_length(trim(storage_path)) >= 1),
    content_type text NOT NULL DEFAULT 'application/pdf',
    file_size_bytes bigint NOT NULL CHECK (file_size_bytes > 0),
    include_ai_summary boolean NOT NULL DEFAULT false,
    ai_model text,
    prompt_version text,
    created_at timestamptz NOT NULL DEFAULT timezone('utc', now())
);

-- ---------------------------------------------------------------------------
-- Indexes
-- ---------------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS idx_reports_project_created
    ON public.reports (project_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_reports_dataset_created
    ON public.reports (dataset_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_reports_owner_created
    ON public.reports (owner_id, created_at DESC);

-- ---------------------------------------------------------------------------
-- Least-Privilege Grants & Row Level Security
-- ---------------------------------------------------------------------------
REVOKE ALL ON public.reports FROM anon, authenticated;

GRANT SELECT, INSERT, DELETE ON public.reports TO authenticated;

ALTER TABLE public.reports ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.reports FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS reports_select_own ON public.reports;
CREATE POLICY reports_select_own
    ON public.reports
    FOR SELECT
    TO authenticated
    USING ((SELECT auth.uid()) = owner_id);

DROP POLICY IF EXISTS reports_insert_own ON public.reports;
CREATE POLICY reports_insert_own
    ON public.reports
    FOR INSERT
    TO authenticated
    WITH CHECK (
        (SELECT auth.uid()) = owner_id
        AND split_part(storage_path, '/', 1) = (SELECT auth.uid())::text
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
            experiment_id IS NULL
            OR EXISTS (
                SELECT 1
                FROM public.experiments e
                WHERE e.id = experiment_id
                  AND e.dataset_id = dataset_id
                  AND e.owner_id = (SELECT auth.uid())
            )
        )
    );

DROP POLICY IF EXISTS reports_delete_own ON public.reports;
CREATE POLICY reports_delete_own
    ON public.reports
    FOR DELETE
    TO authenticated
    USING ((SELECT auth.uid()) = owner_id);
