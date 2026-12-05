"""Live Supabase integration tests for Milestone 3 profiling, EDA, and analysis_jobs RLS.

Skips safely when credentials are missing OR when the Milestone 3 migration
(`20261204000003_create_analysis_jobs_and_profiles.sql`) has not yet been
applied to the target Supabase project.
"""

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
    reason=f"Live analysis RLS tests skipped; missing env vars: {', '.join(_MISSING_VARS)}",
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
    payload = resp.json()
    return str(payload["access_token"]), str(payload["user"]["id"])


def test_live_profiling_eda_jobs_and_rls_isolation() -> None:
    """Verify live async profiling/EDA execution and cross-user isolation on analysis_jobs."""
    supabase_url = _SETTINGS.supabase_url.strip().rstrip("/")
    anon_key = _SETTINGS.supabase_anon_key.strip()
    bucket = _SETTINGS.dataset_bucket.strip()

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

    anon_rest = request_with_retry(
        "GET",
        f"{supabase_url}/rest/v1/analysis_jobs",
        headers={"apikey": anon_key},
        params={"select": "id", "limit": "1"},
        timeout=10.0,
    )
    assert anon_rest.status_code in (401, 403)

    probe = request_with_retry(
        "GET",
        f"{supabase_url}/rest/v1/analysis_jobs",
        headers={"apikey": anon_key, "Authorization": f"Bearer {token_a}"},
        params={"select": "id", "limit": "1"},
        timeout=10.0,
    )
    if probe.status_code == 404:
        pytest.skip("Milestone 3 migration (public.analysis_jobs) is not applied on Supabase.")

    client = TestClient(create_app(_SETTINGS))
    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    project_id: str | None = None
    dataset_id: str | None = None
    storage_path: str | None = None

    try:
        project_id = str(
            client.post(
                "/api/v1/projects",
                headers=headers_a,
                json={"name": f"Analysis Live {uuid4().hex[:8]}"},
            ).json()["id"]
        )
        csv_bytes = b"a,b,cat\n1,2,x\n2,4,x\n3,6,y\n"
        ds = client.post(
            f"/api/v1/projects/{project_id}/datasets",
            headers=headers_a,
            files={"file": ("live_eda.csv", csv_bytes, "text/csv")},
        ).json()
        dataset_id = str(ds["id"])
        storage_path = str(ds["storage_path"])

        prof_job = client.post(f"/api/v1/datasets/{dataset_id}/profile", headers=headers_a)
        assert prof_job.status_code == 202
        prof_job_id = str(prof_job.json()["id"])

        for _ in range(40):
            poll = client.get(f"/api/v1/jobs/{prof_job_id}", headers=headers_a).json()
            if poll["status"] in ("succeeded", "failed"):
                assert poll["status"] == "succeeded", poll.get("error_message_safe")
                assert poll["progress"] == 100
                break
            time.sleep(0.25)
        else:
            pytest.fail("Profiling job did not finish within timeout")

        prof_result = client.get(f"/api/v1/datasets/{dataset_id}/profile", headers=headers_a)
        assert prof_result.status_code == 200
        assert prof_result.json()["profile"]["summary"]["row_count"] == 3

        eda_job = client.post(f"/api/v1/datasets/{dataset_id}/eda", headers=headers_a)
        assert eda_job.status_code == 202
        eda_job_id = str(eda_job.json()["id"])

        for _ in range(40):
            poll = client.get(f"/api/v1/jobs/{eda_job_id}", headers=headers_a).json()
            if poll["status"] in ("succeeded", "failed"):
                assert poll["status"] == "succeeded", poll.get("error_message_safe")
                assert poll["progress"] == 100
                break
            time.sleep(0.25)
        else:
            pytest.fail("EDA job did not finish within timeout")

        eda_result = client.get(f"/api/v1/datasets/{dataset_id}/eda", headers=headers_a)
        assert eda_result.status_code == 200
        assert eda_result.json()["eda"]["correlation_matrix"] is not None

        jobs_list = client.get(f"/api/v1/datasets/{dataset_id}/jobs", headers=headers_a)
        assert jobs_list.status_code == 200
        job_ids = {item["id"] for item in jobs_list.json()["items"]}
        assert {prof_job_id, eda_job_id}.issubset(job_ids)

        # Unauthenticated API check
        assert client.get(f"/api/v1/jobs/{prof_job_id}").status_code == 401

        # Cross-user API isolation
        assert client.get(f"/api/v1/jobs/{prof_job_id}", headers=headers_b).status_code == 404
        assert (
            client.get(f"/api/v1/datasets/{dataset_id}/profile", headers=headers_b).status_code
            == 404
        )
        assert (
            client.get(f"/api/v1/datasets/{dataset_id}/eda", headers=headers_b).status_code == 404
        )
        assert (
            client.get(f"/api/v1/datasets/{dataset_id}/jobs", headers=headers_b).status_code == 404
        )
        assert (
            client.post(f"/api/v1/datasets/{dataset_id}/profile", headers=headers_b).status_code
            == 404
        )
        assert (
            client.post(f"/api/v1/datasets/{dataset_id}/eda", headers=headers_b).status_code == 404
        )

        # Cross-user PostgREST RLS isolation
        headers_rest_b = {"apikey": anon_key, "Authorization": f"Bearer {token_b}"}
        rest_b = request_with_retry(
            "GET",
            f"{supabase_url}/rest/v1/analysis_jobs",
            headers=headers_rest_b,
            params={"id": f"eq.{prof_job_id}"},
            timeout=10.0,
        )
        assert rest_b.status_code == 200
        assert rest_b.json() == []

        patch_b = request_with_retry(
            "PATCH",
            f"{supabase_url}/rest/v1/analysis_jobs",
            headers={**headers_rest_b, "Prefer": "return=representation"},
            params={"id": f"eq.{prof_job_id}"},
            json={"status": "failed"},
            timeout=10.0,
        )
        assert patch_b.status_code in (200, 403, 404)
        if patch_b.status_code == 200:
            assert patch_b.json() == []

        delete_b = request_with_retry(
            "DELETE",
            f"{supabase_url}/rest/v1/analysis_jobs",
            headers={**headers_rest_b, "Prefer": "return=representation"},
            params={"id": f"eq.{prof_job_id}"},
            timeout=10.0,
        )
        assert delete_b.status_code in (200, 403, 404)
        if delete_b.status_code == 200:
            assert delete_b.json() == []

        forged_insert_b = request_with_retry(
            "POST",
            f"{supabase_url}/rest/v1/analysis_jobs",
            headers={**headers_rest_b, "Content-Type": "application/json"},
            json={
                "dataset_id": dataset_id,
                "owner_id": user_b_id,
                "job_type": "profile",
            },
            timeout=10.0,
        )
        assert forged_insert_b.status_code == 403
    finally:
        if dataset_id:
            request_with_retry(
                "DELETE",
                f"{supabase_url}/rest/v1/datasets",
                headers={"apikey": anon_key, "Authorization": f"Bearer {token_a}"},
                params={"id": f"eq.{dataset_id}"},
                timeout=10.0,
            )
        if storage_path:
            request_with_retry(
                "DELETE",
                f"{supabase_url}/storage/v1/object/{bucket}/{storage_path}",
                headers={"apikey": anon_key, "Authorization": f"Bearer {token_a}"},
                timeout=10.0,
            )
        if project_id:
            request_with_retry(
                "DELETE",
                f"{supabase_url}/rest/v1/projects",
                headers={"apikey": anon_key, "Authorization": f"Bearer {token_a}"},
                params={"id": f"eq.{project_id}"},
                timeout=10.0,
            )
