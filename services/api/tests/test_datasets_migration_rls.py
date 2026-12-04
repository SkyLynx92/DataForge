"""Static verification tests for Milestone 2 datasets SQL migration and Storage RLS."""

import re
from pathlib import Path

MIGRATION_PATH = (
    Path(__file__).resolve().parents[3]
    / "supabase"
    / "migrations"
    / "20261204000002_create_datasets_and_storage.sql"
)


def _read_migration() -> str:
    assert MIGRATION_PATH.exists(), f"Missing migration file: {MIGRATION_PATH}"
    return MIGRATION_PATH.read_text(encoding="utf-8")


def test_migration_defines_datasets_table_and_indexes() -> None:
    """Verify datasets table schema, foreign keys, checks, and indexes."""
    sql = _read_migration()
    assert re.search(r"CREATE TABLE IF NOT EXISTS public\.datasets\b", sql)
    assert "project_id uuid NOT NULL REFERENCES public.projects(id) ON DELETE CASCADE" in sql
    assert "owner_id uuid NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE" in sql
    assert "storage_path text NOT NULL UNIQUE" in sql
    assert "file_type text NOT NULL CHECK (file_type IN ('csv', 'xlsx'))" in sql
    assert "idx_datasets_project_created_at" in sql
    assert "idx_datasets_owner_created_at" in sql
    assert "idx_datasets_status" in sql


def test_migration_hardens_datasets_grants_and_rls() -> None:
    """Verify least-privilege grants and owner + project-scoped RLS on public.datasets."""
    sql = _read_migration()
    assert "REVOKE ALL ON public.datasets FROM anon, authenticated;" in sql
    assert "GRANT SELECT, INSERT, DELETE ON public.datasets TO authenticated;" in sql
    assert "GRANT UPDATE (name, schema_json, status) ON public.datasets TO authenticated;" in sql
    assert "ALTER TABLE public.datasets ENABLE ROW LEVEL SECURITY;" in sql
    assert "ALTER TABLE public.datasets FORCE ROW LEVEL SECURITY;" in sql

    assert "CREATE POLICY datasets_select_own" in sql
    assert "CREATE POLICY datasets_insert_own" in sql
    assert "CREATE POLICY datasets_update_own" in sql
    assert "CREATE POLICY datasets_delete_own" in sql
    assert "FROM public.projects p" in sql
    assert "p.owner_id = (SELECT auth.uid())" in sql


def test_migration_configures_private_storage_bucket_and_immutable_policies() -> None:
    """Verify private datasets bucket and owner-folder RLS without UPDATE policy."""
    sql = _read_migration()
    assert "INSERT INTO storage.buckets (id, name, public, file_size_limit)" in sql
    assert "VALUES ('datasets', 'datasets', false, 52428800)" in sql
    assert "CREATE POLICY datasets_objects_select_own" in sql
    assert "CREATE POLICY datasets_objects_insert_own" in sql
    assert "CREATE POLICY datasets_objects_delete_own" in sql
    assert "(storage.foldername(name))[1] = (SELECT auth.uid())::text" in sql
    assert "datasets_objects_update" not in sql
