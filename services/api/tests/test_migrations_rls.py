"""Static verification tests for Milestone 1 SQL migrations and RLS policies."""

import re
from pathlib import Path

MIGRATION_PATH = (
    Path(__file__).resolve().parents[3]
    / "supabase"
    / "migrations"
    / "20261204000001_create_profiles_and_projects.sql"
)


def _read_migration() -> str:
    assert MIGRATION_PATH.exists(), f"Missing migration file: {MIGRATION_PATH}"
    return MIGRATION_PATH.read_text(encoding="utf-8")


def test_migration_defines_profiles_and_projects_tables() -> None:
    """Verify profiles and projects tables include required columns and foreign keys."""
    sql = _read_migration()
    assert "CREATE EXTENSION IF NOT EXISTS pgcrypto" not in sql
    assert re.search(r"CREATE TABLE IF NOT EXISTS public\.profiles\b", sql)
    assert re.search(r"id uuid PRIMARY KEY REFERENCES auth\.users\(id\) ON DELETE CASCADE", sql)
    assert re.search(r"CREATE TABLE IF NOT EXISTS public\.projects\b", sql)
    assert re.search(
        r"owner_id uuid NOT NULL REFERENCES public\.profiles\(id\) ON DELETE CASCADE",
        sql,
    )
    assert "archived_at timestamptz" in sql


def test_migration_enables_and_forces_rls_and_revokes_anon() -> None:
    """Verify RLS is enabled/forced, broad grants are revoked, and UPDATE is column-scoped."""
    sql = _read_migration()
    for table in ("public.profiles", "public.projects"):
        assert f"REVOKE ALL ON {table} FROM anon, authenticated;" in sql
        assert f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;" in sql
        assert f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY;" in sql

    assert "GRANT SELECT, INSERT ON public.profiles TO authenticated;" in sql
    assert "GRANT UPDATE (display_name) ON public.profiles TO authenticated;" in sql
    assert "GRANT SELECT, INSERT, DELETE ON public.projects TO authenticated;" in sql
    assert (
        "GRANT UPDATE (name, description, archived_at) ON public.projects TO authenticated;" in sql
    )


def test_migration_defines_owner_scoped_policies() -> None:
    """Verify owner-scoped RLS policies exist for every CRUD action."""
    sql = _read_migration()

    assert re.search(
        r"CREATE POLICY profiles_select_own\s+ON public\.profiles\s+FOR SELECT\s+"
        r"TO authenticated\s+USING \(\(SELECT auth\.uid\(\)\) = id\);",
        sql,
    )
    assert re.search(
        r"CREATE POLICY profiles_insert_own\s+ON public\.profiles\s+FOR INSERT\s+"
        r"TO authenticated\s+WITH CHECK \(\(SELECT auth\.uid\(\)\) = id\);",
        sql,
    )
    assert re.search(
        r"CREATE POLICY profiles_update_own\s+ON public\.profiles\s+FOR UPDATE\s+"
        r"TO authenticated\s+USING \(\(SELECT auth\.uid\(\)\) = id\)\s+"
        r"WITH CHECK \(\(SELECT auth\.uid\(\)\) = id\);",
        sql,
    )

    assert re.search(
        r"CREATE POLICY projects_select_own\s+ON public\.projects\s+FOR SELECT\s+"
        r"TO authenticated\s+USING \(\(SELECT auth\.uid\(\)\) = owner_id\);",
        sql,
    )
    assert re.search(
        r"CREATE POLICY projects_insert_own\s+ON public\.projects\s+FOR INSERT\s+"
        r"TO authenticated\s+WITH CHECK \(\(SELECT auth\.uid\(\)\) = owner_id\);",
        sql,
    )
    assert re.search(
        r"CREATE POLICY projects_update_own\s+ON public\.projects\s+FOR UPDATE\s+"
        r"TO authenticated\s+USING \(\(SELECT auth\.uid\(\)\) = owner_id\)\s+"
        r"WITH CHECK \(\(SELECT auth\.uid\(\)\) = owner_id\);",
        sql,
    )
    assert re.search(
        r"CREATE POLICY projects_delete_own\s+ON public\.projects\s+FOR DELETE\s+"
        r"TO authenticated\s+USING \(\(SELECT auth\.uid\(\)\) = owner_id\);",
        sql,
    )


def test_migration_creates_indexes_and_triggers() -> None:
    """Verify owner/timestamp indexes and updated_at + auth profile triggers exist."""
    sql = _read_migration()
    assert "idx_projects_owner_id" in sql
    assert "idx_projects_owner_created_at" in sql
    assert "idx_projects_owner_archived_at" in sql
    assert "trg_projects_updated_at" in sql
    assert "on_auth_user_created" in sql
    assert "SECURITY DEFINER" in sql
    assert "SET search_path = ''" in sql
