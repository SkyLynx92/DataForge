-- Milestone 2: Datasets metadata table, indexes, RLS policies, and private Storage bucket.

-- ---------------------------------------------------------------------------
-- Datasets Table
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.datasets (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id uuid NOT NULL REFERENCES public.projects(id) ON DELETE CASCADE,
    owner_id uuid NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    name text NOT NULL CHECK (char_length(btrim(name)) BETWEEN 1 AND 200),
    storage_path text NOT NULL UNIQUE,
    file_type text NOT NULL CHECK (file_type IN ('csv', 'xlsx')),
    file_size_bytes bigint NOT NULL CHECK (file_size_bytes > 0),
    row_count bigint CHECK (row_count IS NULL OR row_count >= 0),
    column_count integer CHECK (column_count IS NULL OR column_count >= 0),
    schema_json jsonb,
    status text NOT NULL DEFAULT 'ready' CHECK (status IN ('uploading', 'ready', 'failed')),
    created_at timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------------
-- Indexes
-- ---------------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS idx_datasets_project_created_at
    ON public.datasets (project_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_datasets_owner_created_at
    ON public.datasets (owner_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_datasets_status
    ON public.datasets (status);

-- ---------------------------------------------------------------------------
-- Least-Privilege Grants & Row Level Security
-- ---------------------------------------------------------------------------
REVOKE ALL ON public.datasets FROM anon, authenticated;

GRANT SELECT, INSERT, DELETE ON public.datasets TO authenticated;
GRANT UPDATE (name, schema_json, status) ON public.datasets TO authenticated;

ALTER TABLE public.datasets ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.datasets FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS datasets_select_own ON public.datasets;
CREATE POLICY datasets_select_own
    ON public.datasets
    FOR SELECT
    TO authenticated
    USING ((SELECT auth.uid()) = owner_id);

DROP POLICY IF EXISTS datasets_insert_own ON public.datasets;
CREATE POLICY datasets_insert_own
    ON public.datasets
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
    );

DROP POLICY IF EXISTS datasets_update_own ON public.datasets;
CREATE POLICY datasets_update_own
    ON public.datasets
    FOR UPDATE
    TO authenticated
    USING ((SELECT auth.uid()) = owner_id)
    WITH CHECK (
        (SELECT auth.uid()) = owner_id
        AND split_part(storage_path, '/', 1) = (SELECT auth.uid())::text
        AND EXISTS (
            SELECT 1
            FROM public.projects p
            WHERE p.id = project_id
              AND p.owner_id = (SELECT auth.uid())
        )
    );

DROP POLICY IF EXISTS datasets_delete_own ON public.datasets;
CREATE POLICY datasets_delete_own
    ON public.datasets
    FOR DELETE
    TO authenticated
    USING ((SELECT auth.uid()) = owner_id);

-- ---------------------------------------------------------------------------
-- Private Storage Bucket & Owner-Scoped Storage RLS
-- ---------------------------------------------------------------------------
INSERT INTO storage.buckets (id, name, public, file_size_limit)
VALUES ('datasets', 'datasets', false, 52428800)
ON CONFLICT (id) DO UPDATE
SET public = false,
    file_size_limit = EXCLUDED.file_size_limit;

DROP POLICY IF EXISTS datasets_objects_select_own ON storage.objects;
CREATE POLICY datasets_objects_select_own
    ON storage.objects
    FOR SELECT
    TO authenticated
    USING (
        bucket_id = 'datasets'
        AND (storage.foldername(name))[1] = (SELECT auth.uid())::text
    );

DROP POLICY IF EXISTS datasets_objects_insert_own ON storage.objects;
CREATE POLICY datasets_objects_insert_own
    ON storage.objects
    FOR INSERT
    TO authenticated
    WITH CHECK (
        bucket_id = 'datasets'
        AND (storage.foldername(name))[1] = (SELECT auth.uid())::text
    );

DROP POLICY IF EXISTS datasets_objects_delete_own ON storage.objects;
CREATE POLICY datasets_objects_delete_own
    ON storage.objects
    FOR DELETE
    TO authenticated
    USING (
        bucket_id = 'datasets'
        AND (storage.foldername(name))[1] = (SELECT auth.uid())::text
    );
