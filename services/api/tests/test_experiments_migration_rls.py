"""Static verification tests for Milestone 5 experiments & artifacts SQL migration."""

import re
from pathlib import Path

MIGRATION_PATH = (
    Path(__file__).resolve().parents[3]
    / "supabase"
    / "migrations"
    / "20261204000005_create_experiments_and_artifacts.sql"
)


def _read_migration() -> str:
    assert MIGRATION_PATH.exists(), f"Missing migration file: {MIGRATION_PATH}"
    return MIGRATION_PATH.read_text(encoding="utf-8")


def test_migration_defines_experiments_table_and_indexes() -> None:
    """Verify experiments columns, constraints, foreign keys, and indexes."""
    sql = _read_migration()
    assert re.search(r"CREATE TABLE IF NOT EXISTS public\.experiments\b", sql)
    assert "project_id uuid NOT NULL REFERENCES public.projects(id) ON DELETE CASCADE" in sql
    assert "dataset_id uuid NOT NULL REFERENCES public.datasets(id) ON DELETE CASCADE" in sql
    assert "owner_id uuid NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE" in sql
    assert "task_type text NOT NULL CHECK (task_type IN ('classification', 'regression'))" in sql
    assert "CHECK (status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled'))" in sql
    assert "idx_experiments_dataset_created" in sql
    assert "idx_experiments_project_created" in sql
    assert "idx_experiments_owner_status_created" in sql


def test_migration_hardens_experiments_rls_and_private_artifacts_bucket() -> None:
    """Verify RLS grants/policies on public.experiments and private dataforge-artifacts bucket."""
    sql = _read_migration()
    assert "REVOKE ALL ON public.experiments FROM anon, authenticated;" in sql
    assert "GRANT SELECT, INSERT, DELETE ON public.experiments TO authenticated;" in sql
    assert "GRANT UPDATE (" in sql
    assert "metrics_json" in sql
    assert "ALTER TABLE public.experiments ENABLE ROW LEVEL SECURITY;" in sql
    assert "ALTER TABLE public.experiments FORCE ROW LEVEL SECURITY;" in sql

    assert "CREATE POLICY experiments_select_own" in sql
    assert "CREATE POLICY experiments_insert_own" in sql
    assert "CREATE POLICY experiments_update_own" in sql
    assert "CREATE POLICY experiments_delete_own" in sql
    assert "VALUES ('dataforge-artifacts', 'dataforge-artifacts', false, 104857600)" in sql
    assert "CREATE POLICY artifacts_objects_select_own" in sql
    assert "CREATE POLICY artifacts_objects_insert_own" in sql
    assert "CREATE POLICY artifacts_objects_delete_own" in sql
