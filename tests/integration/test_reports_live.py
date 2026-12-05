"""Live Supabase integration tests for Milestone 6 reports table, PDF storage, and RLS.

Skips safely when credentials are missing OR when the Milestone 6 migration
(`20261204000006_create_reports.sql`) has not yet been applied.
"""

import contextlib
import os
import time
from uuid import uuid4

import pytest
from dotenv import load_dotenv
from fastapi.testclient import TestClient

from services.api.app.config import Settings
from services.api.app.http_client import request_with_retry
from services.api.app.main import create_app

load_dotenv(override=False)

_REQUIRED_ENV_VARS = (
    "SUPABASE_URL",
    "SUPABASE_ANON_KEY",
    "TEST_USER_A_EMAIL",
    "TEST_USER_A_PASSWORD",
    "TEST_USER_B_EMAIL",
    "TEST_USER_B_PASSWORD",
)


def _get_missing_env_vars(settings: Settings) -> list[str]:
    missing: list[str] = []
    if not settings.supabase_url.strip():
        missing.append("SUPABASE_URL")
    if not settings.supabase_anon_key.strip():
        missing.append("SUPABASE_ANON_KEY")
    for var in _REQUIRED_ENV_VARS[2:]:
        if not os.getenv(var, "").strip():
            missing.append(var)
    return missing


_SETTINGS = Settings()
_MISSING_VARS = _get_missing_env_vars(_SETTINGS)

pytestmark = pytest.mark.skipif(
    bool(_MISSING_VARS),
    reason=f"Live report RLS tests skipped; missing env vars: {', '.join(_MISSING_VARS)}",
)


def _sign_in(supabase_url: str, anon_key: str, email: str, password: str) -> tuple[str, str]:
    resp = request_with_retry(
        "POST",
        f"{supabase_url}/auth/v1/token",
        params={"grant_type": "password"},
        headers={"apikey": anon_key, "Content-Type": "application/json"},
        json={"email": email, "password": password},
        timeout=15.0,
        retry_read=True,
    )
    assert resp.status_code == 200, f"Sign-in failed for {email}: HTTP {resp.status_code}"
    data = resp.json()
    return str(data["access_token"]), str(data["user"]["id"])


def test_live_reports_pdf_storage_and_rls_isolation() -> None:
    """Verify live report creation, PDF download, exports, and cross-user RLS."""
    supabase_url = _SETTINGS.supabase_url.strip().rstrip("/")
    anon_key = _SETTINGS.supabase_anon_key.strip()
    dataset_bucket = _SETTINGS.dataset_bucket.strip()

    token_a, _ = _sign_in(
        supabase_url,
        anon_key,
        os.environ["TEST_USER_A_EMAIL"],
        os.environ["TEST_USER_A_PASSWORD"],
    )
    token_b, user_b_id = _sign_in(
        supabase_url,
        anon_key,
        os.environ["TEST_USER_B_EMAIL"],
        os.environ["TEST_USER_B_PASSWORD"],
    )

    probe = request_with_retry(
        "GET",
        f"{supabase_url}/rest/v1/reports",
        headers={"apikey": anon_key, "Authorization": f"Bearer {token_a}"},
        params={"select": "id", "limit": "1"},
        timeout=10.0,
    )
    if probe.status_code == 404:
        pytest.skip("Milestone 6 migration (public.reports) is not applied on Supabase.")

    anon_rest = request_with_retry(
        "GET",
        f"{supabase_url}/rest/v1/reports",
        headers={"apikey": anon_key},
        params={"select": "id", "limit": "1"},
        timeout=10.0,
    )
    assert anon_rest.status_code in (401, 403)

    client = TestClient(create_app(_SETTINGS))
    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    project_id: str | None = None
    dataset_id: str | None = None
    storage_path: str | None = None
    report_id: str | None = None

    try:
        project_id = str(
            client.post(
                "/api/v1/projects",
                headers=headers_a,
                json={"name": f"Report Live {uuid4().hex[:8]}"},
            ).json()["id"]
        )
        csv_rows = ["age,score,target"] + [
            f"{20 + i},{100 + i * 5},{'yes' if i % 2 == 0 else 'no'}" for i in range(24)
        ]
        ds_resp = client.post(
            f"/api/v1/projects/{project_id}/datasets",
            headers=headers_a,
            files={"file": ("live_report.csv", ("\n".join(csv_rows) + "\n").encode(), "text/csv")},
        )
        assert ds_resp.status_code == 201
        ds_data = ds_resp.json()
        dataset_id = str(ds_data["id"])
        storage_path = str(ds_data["storage_path"])

        job_id = str(
            client.post(f"/api/v1/datasets/{dataset_id}/profile", headers=headers_a).json()["id"]
        )
        for _ in range(30):
            job_state = client.get(f"/api/v1/jobs/{job_id}", headers=headers_a).json()
            if job_state["status"] in ("succeeded", "failed"):
                break
            time.sleep(0.25)

        rep_resp = client.post(
            f"/api/v1/projects/{project_id}/reports",
            headers=headers_a,
            json={
                "dataset_id": dataset_id,
                "title": "Live Integration Report",
                "report_type": "profile_eda",
                "include_profile": True,
                "include_eda": False,
                "include_experiment": False,
                "include_ai_summary": True,
            },
        )
        assert rep_resp.status_code == 201
        report_id = str(rep_resp.json()["id"])

        dl = client.get(f"/api/v1/reports/{report_id}/download", headers=headers_a)
        assert dl.status_code == 200
        assert dl.content.startswith(b"%PDF-1.4")

        # Cross-user RLS verification
        assert client.get(f"/api/v1/reports/{report_id}", headers=headers_b).status_code == 404
        assert (
            client.get(f"/api/v1/reports/{report_id}/download", headers=headers_b).status_code
            == 404
        )

        # User B cannot forge report row owned by User B referencing User A's dataset
        forged_insert = request_with_retry(
            "POST",
            f"{supabase_url}/rest/v1/reports",
            headers={
                "apikey": anon_key,
                "Authorization": f"Bearer {token_b}",
                "Content-Type": "application/json",
            },
            json={
                "project_id": project_id,
                "dataset_id": dataset_id,
                "owner_id": user_b_id,
                "title": "Forged Report",
                "report_type": "profile_eda",
                "storage_path": f"{user_b_id}/reports/forged/report.pdf",
                "file_size_bytes": 100,
            },
            timeout=10.0,
        )
        assert forged_insert.status_code in (401, 403)
    finally:
        if report_id:
            with contextlib.suppress(Exception):
                client.delete(f"/api/v1/reports/{report_id}", headers=headers_a)
        if storage_path:
            with contextlib.suppress(Exception):
                request_with_retry(
                    "DELETE",
                    f"{supabase_url}/storage/v1/object/{dataset_bucket}/{storage_path}",
                    headers={"apikey": anon_key, "Authorization": f"Bearer {token_a}"},
                    timeout=10.0,
                )
        if project_id:
            with contextlib.suppress(Exception):
                request_with_retry(
                    "DELETE",
                    f"{supabase_url}/rest/v1/projects",
                    headers={"apikey": anon_key, "Authorization": f"Bearer {token_a}"},
                    params={"id": f"eq.{project_id}"},
                    timeout=10.0,
                )
