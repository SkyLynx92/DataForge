"""Static verification tests for Milestone 6 reports SQL migration."""

import re
from pathlib import Path

MIGRATION_PATH = (
    Path(__file__).resolve().parents[3]
    / "supabase"
    / "migrations"
    / "20261204000006_create_reports.sql"
)


def _read_migration() -> str:
    assert MIGRATION_PATH.exists(), f"Missing migration file: {MIGRATION_PATH}"
    return MIGRATION_PATH.read_text(encoding="utf-8")


def test_migration_defines_reports_table_and_indexes() -> None:
    """Verify reports columns, constraints, foreign keys, and indexes."""
    sql = _read_migration()
    assert re.search(r"CREATE TABLE IF NOT EXISTS public\.reports\b", sql)
    assert "project_id uuid NOT NULL REFERENCES public.projects(id) ON DELETE CASCADE" in sql
    assert "dataset_id uuid NOT NULL REFERENCES public.datasets(id) ON DELETE CASCADE" in sql
    assert "experiment_id uuid REFERENCES public.experiments(id) ON DELETE SET NULL" in sql
    assert "owner_id uuid NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE" in sql
    assert (
        "report_type text NOT NULL CHECK (report_type IN ('full', 'profile_eda', 'experiment'))"
        in sql
    )
    assert "file_size_bytes bigint NOT NULL CHECK (file_size_bytes > 0)" in sql
    assert "idx_reports_project_created" in sql
    assert "idx_reports_dataset_created" in sql
    assert "idx_reports_owner_created" in sql


def test_migration_hardens_reports_rls() -> None:
    """Verify RLS grants and owner-scoped policies on public.reports."""
    sql = _read_migration()
    assert "REVOKE ALL ON public.reports FROM anon, authenticated;" in sql
    assert "GRANT SELECT, INSERT, DELETE ON public.reports TO authenticated;" in sql
    assert "ALTER TABLE public.reports ENABLE ROW LEVEL SECURITY;" in sql
    assert "ALTER TABLE public.reports FORCE ROW LEVEL SECURITY;" in sql

    assert "CREATE POLICY reports_select_own" in sql
    assert "CREATE POLICY reports_insert_own" in sql
    assert "CREATE POLICY reports_delete_own" in sql
    assert "split_part(storage_path, '/', 1) = (SELECT auth.uid())::text" in sql
    assert "d.project_id = project_id" in sql
    assert "e.dataset_id = dataset_id" in sql
