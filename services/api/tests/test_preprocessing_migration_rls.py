"""Static verification tests for Milestone 4 preprocessing_configs SQL migration and RLS."""

import re
from pathlib import Path

MIGRATION_PATH = (
    Path(__file__).resolve().parents[3]
    / "supabase"
    / "migrations"
    / "20261204000004_create_preprocessing_configs.sql"
)


def _read_migration() -> str:
    assert MIGRATION_PATH.exists(), f"Missing migration file: {MIGRATION_PATH}"
    return MIGRATION_PATH.read_text(encoding="utf-8")


def test_migration_defines_preprocessing_configs_table_and_indexes() -> None:
    """Verify preprocessing_configs columns, constraints, foreign keys, and indexes."""
    sql = _read_migration()
    assert re.search(r"CREATE TABLE IF NOT EXISTS public\.preprocessing_configs\b", sql)
    assert "dataset_id uuid NOT NULL REFERENCES public.datasets(id) ON DELETE CASCADE" in sql
    assert "owner_id uuid NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE" in sql
    assert "version integer NOT NULL DEFAULT 1 CHECK (version >= 1)" in sql
    assert "config_json jsonb NOT NULL" in sql
    assert "summary_json jsonb" in sql
    assert "is_default boolean NOT NULL DEFAULT false" in sql
    assert "idx_preprocessing_configs_dataset_created" in sql
    assert "idx_preprocessing_configs_owner_created" in sql


def test_migration_hardens_preprocessing_configs_grants_and_rls() -> None:
    """Verify least-privilege grants and owner + dataset-scoped RLS on preprocessing_configs."""
    sql = _read_migration()
    assert "REVOKE ALL ON public.preprocessing_configs FROM anon, authenticated;" in sql
    assert "GRANT SELECT, INSERT, DELETE ON public.preprocessing_configs TO authenticated;" in sql
    assert "GRANT UPDATE (" in sql
    assert "config_json" in sql
    assert "ALTER TABLE public.preprocessing_configs ENABLE ROW LEVEL SECURITY;" in sql
    assert "ALTER TABLE public.preprocessing_configs FORCE ROW LEVEL SECURITY;" in sql

    assert "CREATE POLICY preprocessing_configs_select_own" in sql
    assert "CREATE POLICY preprocessing_configs_insert_own" in sql
    assert "CREATE POLICY preprocessing_configs_update_own" in sql
    assert "CREATE POLICY preprocessing_configs_delete_own" in sql
    assert "FROM public.datasets d" in sql
    assert "d.owner_id = (SELECT auth.uid())" in sql
