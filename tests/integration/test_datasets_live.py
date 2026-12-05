"""Live Supabase integration tests for Milestone 2 datasets table + private Storage RLS.

Skips safely when Supabase/test credentials are missing OR when the Milestone 2
migration (`20261204000002_create_datasets_and_storage.sql`) has not yet been
applied to the target Supabase project.
"""

import os
from io import BytesIO
from uuid import uuid4

import pandas as pd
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
    reason=f"Live dataset RLS tests skipped; missing env vars: {', '.join(_MISSING_VARS)}",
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


def test_live_dataset_upload_preview_override_and_rls_isolation() -> None:
    """Verify live CSV upload, private storage, schema override, and cross-user isolation."""
    supabase_url = _SETTINGS.supabase_url.strip().rstrip("/")
    anon_key = _SETTINGS.supabase_anon_key.strip()
    bucket = _SETTINGS.dataset_bucket.strip()

    token_a, user_a_id = _sign_in(
        supabase_url,
        anon_key,
        os.environ["TEST_USER_A_EMAIL"],
        os.environ["TEST_USER_A_PASSWORD"],
    )
    token_b, _ = _sign_in(
        supabase_url,
        anon_key,
        os.environ["TEST_USER_B_EMAIL"],
        os.environ["TEST_USER_B_PASSWORD"],
    )

    probe = request_with_retry(
        "GET",
        f"{supabase_url}/rest/v1/datasets",
        headers={"apikey": anon_key, "Authorization": f"Bearer {token_a}"},
        params={"select": "id", "limit": "1"},
        timeout=10.0,
    )
    if probe.status_code == 404:
        pytest.skip(
            "Milestone 2 migration (public.datasets) is not applied on the target Supabase project."
        )

    client = TestClient(create_app(_SETTINGS))
    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    project_id: str | None = None
    dataset_id: str | None = None
    storage_path: str | None = None
    xlsx_dataset_id: str | None = None
    xlsx_storage_path: str | None = None

    try:
        proj_resp = client.post(
            "/api/v1/projects",
            headers=headers_a,
            json={"name": f"Dataset Live Test {uuid4().hex[:8]}"},
        )
        assert proj_resp.status_code == 201
        project_id = str(proj_resp.json()["id"])

        # Reject invalid live uploads before storage write
        bad_ext = client.post(
            f"/api/v1/projects/{project_id}/datasets",
            headers=headers_a,
            files={"file": ("notes.txt", b"hello", "text/plain")},
        )
        assert bad_ext.status_code == 415

        empty_upload = client.post(
            f"/api/v1/projects/{project_id}/datasets",
            headers=headers_a,
            files={"file": ("empty.csv", b"", "text/csv")},
        )
        assert empty_upload.status_code == 400

        raw_csv = b"id,value,category\n1,12.5,alpha\n2,18.0,beta\n"
        upload_resp = client.post(
            f"/api/v1/projects/{project_id}/datasets",
            headers=headers_a,
            files={"file": ("live_sample.csv", raw_csv, "text/csv")},
        )
        assert upload_resp.status_code == 201
        dataset = upload_resp.json()
        dataset_id = str(dataset["id"])
        storage_path = str(dataset["storage_path"])
        assert dataset["owner_id"] == user_a_id
        assert dataset["row_count"] == 2
        assert dataset["column_count"] == 3

        preview_resp = client.get(f"/api/v1/datasets/{dataset_id}/preview", headers=headers_a)
        assert preview_resp.status_code == 200
        assert len(preview_resp.json()["rows"]) == 2

        override_resp = client.patch(
            f"/api/v1/datasets/{dataset_id}/schema",
            headers=headers_a,
            json={"overrides": {"id": "categorical"}},
        )
        assert override_resp.status_code == 200

        # Live XLSX upload and preview
        xlsx_buf = BytesIO()
        with pd.ExcelWriter(xlsx_buf, engine="openpyxl") as writer:
            pd.DataFrame({"score": [10, 20], "tier": ["gold", "silver"]}).to_excel(
                writer, index=False
            )
        xlsx_resp = client.post(
            f"/api/v1/projects/{project_id}/datasets",
            headers=headers_a,
            files={
                "file": (
                    "live_metrics.xlsx",
                    xlsx_buf.getvalue(),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        assert xlsx_resp.status_code == 201
        xlsx_data = xlsx_resp.json()
        xlsx_dataset_id = str(xlsx_data["id"])
        xlsx_storage_path = str(xlsx_data["storage_path"])
        assert xlsx_data["file_type"] == "xlsx"
        assert xlsx_data["row_count"] == 2

        xlsx_preview = client.get(f"/api/v1/datasets/{xlsx_dataset_id}/preview", headers=headers_a)
        assert xlsx_preview.status_code == 200
        assert xlsx_preview.json()["rows"] == [
            {"score": 10, "tier": "gold"},
            {"score": 20, "tier": "silver"},
        ]

        # Cross-user API isolation
        assert client.get(f"/api/v1/datasets/{dataset_id}", headers=headers_b).status_code == 404
        assert (
            client.get(f"/api/v1/datasets/{dataset_id}/preview", headers=headers_b).status_code
            == 404
        )
        assert (
            client.post(
                f"/api/v1/projects/{project_id}/datasets",
                headers=headers_b,
                files={"file": ("intrude.csv", b"x\n1\n", "text/csv")},
            ).status_code
            == 404
        )

        # Direct PostgREST & Private Storage RLS checks
        anon_rest = request_with_retry(
            "GET",
            f"{supabase_url}/rest/v1/datasets",
            headers={"apikey": anon_key},
            timeout=10.0,
        )
        assert anon_rest.status_code in (401, 403)

        anon_public_storage = request_with_retry(
            "GET",
            f"{supabase_url}/storage/v1/object/public/{bucket}/{storage_path}",
            timeout=10.0,
        )
        assert anon_public_storage.status_code in (400, 401, 403, 404)

        anon_auth_storage = request_with_retry(
            "GET",
            f"{supabase_url}/storage/v1/object/{bucket}/{storage_path}",
            headers={"apikey": anon_key},
            timeout=10.0,
        )
        assert anon_auth_storage.status_code in (400, 401, 403, 404)

        rest_b = request_with_retry(
            "GET",
            f"{supabase_url}/rest/v1/datasets",
            headers={"apikey": anon_key, "Authorization": f"Bearer {token_b}"},
            params={"id": f"eq.{dataset_id}"},
            timeout=10.0,
        )
        assert rest_b.status_code == 200
        assert rest_b.json() == []

        storage_b = request_with_retry(
            "GET",
            f"{supabase_url}/storage/v1/object/{bucket}/{storage_path}",
            headers={"apikey": anon_key, "Authorization": f"Bearer {token_b}"},
            timeout=10.0,
        )
        assert storage_b.status_code in (400, 403, 404)
    finally:
        for ds_id in (dataset_id, xlsx_dataset_id):
            if ds_id:
                request_with_retry(
                    "DELETE",
                    f"{supabase_url}/rest/v1/datasets",
                    headers={"apikey": anon_key, "Authorization": f"Bearer {token_a}"},
                    params={"id": f"eq.{ds_id}"},
                    timeout=10.0,
                )
        for obj_path in (storage_path, xlsx_storage_path):
            if obj_path:
                request_with_retry(
                    "DELETE",
                    f"{supabase_url}/storage/v1/object/{bucket}/{obj_path}",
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
