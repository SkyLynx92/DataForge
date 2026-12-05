-- Milestone 4: Reproducible preprocessing pipeline configurations, grants, and Row Level Security.

-- ---------------------------------------------------------------------------
-- Preprocessing Configs Table
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.preprocessing_configs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    dataset_id uuid NOT NULL REFERENCES public.datasets(id) ON DELETE CASCADE,
    owner_id uuid NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    name text NOT NULL CHECK (char_length(trim(name)) BETWEEN 1 AND 120),
    version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    config_json jsonb NOT NULL,
    summary_json jsonb,
    is_default boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT timezone('utc', now()),
    updated_at timestamptz NOT NULL DEFAULT timezone('utc', now())
);

-- ---------------------------------------------------------------------------
-- Indexes
-- ---------------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS idx_preprocessing_configs_dataset_created
    ON public.preprocessing_configs (dataset_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_preprocessing_configs_owner_created
    ON public.preprocessing_configs (owner_id, created_at DESC);

-- ---------------------------------------------------------------------------
-- Least-Privilege Grants & Row Level Security
-- ---------------------------------------------------------------------------
REVOKE ALL ON public.preprocessing_configs FROM anon, authenticated;

GRANT SELECT, INSERT, DELETE ON public.preprocessing_configs TO authenticated;
GRANT UPDATE (
    name,
    config_json,
    summary_json,
    is_default,
    updated_at
) ON public.preprocessing_configs TO authenticated;

ALTER TABLE public.preprocessing_configs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.preprocessing_configs FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS preprocessing_configs_select_own ON public.preprocessing_configs;
CREATE POLICY preprocessing_configs_select_own
    ON public.preprocessing_configs
    FOR SELECT
    TO authenticated
    USING ((SELECT auth.uid()) = owner_id);

DROP POLICY IF EXISTS preprocessing_configs_insert_own ON public.preprocessing_configs;
CREATE POLICY preprocessing_configs_insert_own
    ON public.preprocessing_configs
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

DROP POLICY IF EXISTS preprocessing_configs_update_own ON public.preprocessing_configs;
CREATE POLICY preprocessing_configs_update_own
    ON public.preprocessing_configs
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

DROP POLICY IF EXISTS preprocessing_configs_delete_own ON public.preprocessing_configs;
CREATE POLICY preprocessing_configs_delete_own
    ON public.preprocessing_configs
    FOR DELETE
    TO authenticated
    USING ((SELECT auth.uid()) = owner_id);
