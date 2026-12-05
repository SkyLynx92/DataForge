"""Static verification tests for Milestone 3 analysis_jobs SQL migration and RLS."""

import re
from pathlib import Path

MIGRATION_PATH = (
    Path(__file__).resolve().parents[3]
    / "supabase"
    / "migrations"
    / "20261204000003_create_analysis_jobs_and_profiles.sql"
)


def _read_migration() -> str:
    assert MIGRATION_PATH.exists(), f"Missing migration file: {MIGRATION_PATH}"
    return MIGRATION_PATH.read_text(encoding="utf-8")


def test_migration_defines_analysis_jobs_table_and_indexes() -> None:
    """Verify analysis_jobs columns, constraints, foreign keys, and indexes."""
    sql = _read_migration()
    assert re.search(r"CREATE TABLE IF NOT EXISTS public\.analysis_jobs\b", sql)
    assert "dataset_id uuid NOT NULL REFERENCES public.datasets(id) ON DELETE CASCADE" in sql
    assert "owner_id uuid NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE" in sql
    assert "job_type text NOT NULL CHECK (job_type IN ('profile', 'eda', 'train', 'report'))" in sql
    assert "CHECK (status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled'))" in sql
    assert "progress integer NOT NULL DEFAULT 0 CHECK (progress BETWEEN 0 AND 100)" in sql
    assert "idx_analysis_jobs_dataset_type_created" in sql
    assert "idx_analysis_jobs_owner_status" in sql


def test_migration_hardens_analysis_jobs_grants_and_rls() -> None:
    """Verify least-privilege grants and owner + dataset-scoped RLS on public.analysis_jobs."""
    sql = _read_migration()
    assert "REVOKE ALL ON public.analysis_jobs FROM anon, authenticated;" in sql
    assert "GRANT SELECT, INSERT, DELETE ON public.analysis_jobs TO authenticated;" in sql
    assert "GRANT UPDATE (" in sql
    assert "result_json" in sql
    assert "ALTER TABLE public.analysis_jobs ENABLE ROW LEVEL SECURITY;" in sql
    assert "ALTER TABLE public.analysis_jobs FORCE ROW LEVEL SECURITY;" in sql

    assert "CREATE POLICY analysis_jobs_select_own" in sql
    assert "CREATE POLICY analysis_jobs_insert_own" in sql
    assert "CREATE POLICY analysis_jobs_update_own" in sql
    assert "CREATE POLICY analysis_jobs_delete_own" in sql
    assert "FROM public.datasets d" in sql
    assert "d.owner_id = (SELECT auth.uid())" in sql
