"""Static verification tests for Milestone 8 security, Storage, and RLS hardening SQL."""

import re
from pathlib import Path

MIGRATION_PATH = (
    Path(__file__).resolve().parents[3]
    / "supabase"
    / "migrations"
    / "20261208000007_harden_storage_and_rls.sql"
)


def _read_migration() -> str:
    assert MIGRATION_PATH.exists(), f"Missing migration file: {MIGRATION_PATH}"
    return MIGRATION_PATH.read_text(encoding="utf-8")


def test_migration_locks_trigger_search_paths_and_adds_preprocessing_trigger() -> None:
    """Verify set_projects_updated_at search_path lock and preprocessing_configs trigger."""
    sql = _read_migration()
    assert re.search(
        r"ALTER FUNCTION public\.set_projects_updated_at\(\)\s+SET search_path = '';",
        sql,
    )
    assert "CREATE OR REPLACE FUNCTION public.set_preprocessing_configs_updated_at()" in sql
    assert "SET search_path = ''" in sql
    assert "DROP TRIGGER IF EXISTS trg_preprocessing_configs_updated_at" in sql
    assert (
        "CREATE TRIGGER trg_preprocessing_configs_updated_at\n"
        "    BEFORE UPDATE ON public.preprocessing_configs" in sql
    )


def test_migration_enforces_project_dataset_consistency_in_experiments_rls() -> None:
    """Verify experiments INSERT/UPDATE policies require dataset, config, and job consistency."""
    sql = _read_migration()
    assert "DROP POLICY IF EXISTS experiments_insert_own ON public.experiments;" in sql
    assert "CREATE POLICY experiments_insert_own" in sql
    assert "DROP POLICY IF EXISTS experiments_update_own ON public.experiments;" in sql
    assert "CREATE POLICY experiments_update_own" in sql
    assert sql.count("AND d.project_id = project_id") == 2
    assert sql.count("AND c.dataset_id = dataset_id") == 2
    assert sql.count("job_id IS NULL") == 2
    assert sql.count("FROM public.analysis_jobs j") == 2
    assert sql.count("WHERE j.id = job_id") == 2
    assert sql.count("AND j.dataset_id = dataset_id") == 2
    assert sql.count("AND j.owner_id = (SELECT auth.uid())") == 2
    assert "TO anon" not in sql
    assert "GRANT " not in sql
    assert not re.search(r"(?m)^\s*BEGIN\s*;", sql)
    assert not re.search(r"(?m)^\s*COMMIT\s*;", sql)
    assert "Pre-apply read-only verification query" in sql


def test_migration_restricts_storage_buckets_without_widening_policies() -> None:
    """Verify Storage buckets enforce private access, tight size limits, and MIME allowlists."""
    sql = _read_migration()
    assert re.search(
        r"UPDATE storage\.buckets\s+SET public = false,\s+file_size_limit = 10485760,\s+"
        r"allowed_mime_types = ARRAY\[\s+'text/csv',\s+"
        r"'application/vnd\.openxmlformats-officedocument\.spreadsheetml\.sheet'\s+\]\s+"
        r"WHERE id = 'datasets';",
        sql,
    )
    assert re.search(
        r"UPDATE storage\.buckets\s+SET public = false,\s+file_size_limit = 52428800,\s+"
        r"allowed_mime_types = ARRAY\[\s+'application/pdf',\s+'application/octet-stream'\s+\]\s+"
        r"WHERE id = 'dataforge-artifacts';",
        sql,
    )
    assert "ON storage.objects" not in sql
