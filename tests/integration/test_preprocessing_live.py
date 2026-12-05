"""Live Supabase integration tests for Milestone 4 preprocessing configs & RLS.

Skips safely when credentials are missing OR when the Milestone 4 migration
(`20261204000004_create_preprocessing_configs.sql`) has not yet been applied.
"""

import os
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
    reason=f"Live preprocessing RLS tests skipped; missing env vars: {', '.join(_MISSING_VARS)}",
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


def test_live_preprocessing_preview_crud_and_rls_isolation() -> None:
    """Verify live preprocessing preview, persistence CRUD, and cross-user RLS."""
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
        f"{supabase_url}/rest/v1/preprocessing_configs",
        headers={"apikey": anon_key},
        params={"select": "id", "limit": "1"},
        timeout=10.0,
    )
    assert anon_rest.status_code in (401, 403)

    probe = request_with_retry(
        "GET",
        f"{supabase_url}/rest/v1/preprocessing_configs",
        headers={"apikey": anon_key, "Authorization": f"Bearer {token_a}"},
        params={"select": "id", "limit": "1"},
        timeout=10.0,
    )
    if probe.status_code == 404:
        pytest.skip(
            "Milestone 4 migration (public.preprocessing_configs) is not applied on Supabase."
        )

    client = TestClient(create_app(_SETTINGS))
    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    project_id: str | None = None
    dataset_id: str | None = None
    storage_path: str | None = None
    config_id: str | None = None

    try:
        project_id = str(
            client.post(
                "/api/v1/projects",
                headers=headers_a,
                json={"name": f"Prep Live {uuid4().hex[:8]}"},
            ).json()["id"]
        )
        csv_bytes = (
            b"age,income,city,y\n"
            b"20,100,NYC,0\n22,110,LA,1\n24,120,NYC,0\n26,130,SF,1\n"
            b"28,140,LA,0\n30,150,NYC,1\n32,160,SF,0\n34,170,LA,1\n"
        )
        ds = client.post(
            f"/api/v1/projects/{project_id}/datasets",
            headers=headers_a,
            files={"file": ("live_prep.csv", csv_bytes, "text/csv")},
        ).json()
        dataset_id = str(ds["id"])
        storage_path = str(ds["storage_path"])

        cfg_payload = {
            "target_column": "y",
            "drop_duplicates": True,
            "numeric_imputation": "median",
            "numeric_scaling": "standard",
            "categorical_imputation": "most_frequent",
            "categorical_encoding": "onehot",
            "outlier_method": "iqr_clip",
        }
        prev = client.post(
            f"/api/v1/datasets/{dataset_id}/preprocessing/preview",
            headers=headers_a,
            json={"config": cfg_payload},
        )
        assert prev.status_code == 200
        assert prev.json()["summary"]["fitted_on_train_only"] is True

        created = client.post(
            f"/api/v1/datasets/{dataset_id}/preprocessing",
            headers=headers_a,
            json={"name": "Live Default Config", "config": cfg_payload, "is_default": True},
        )
        assert created.status_code == 201
        config_id = str(created.json()["id"])

        listed = client.get(f"/api/v1/datasets/{dataset_id}/preprocessing", headers=headers_a)
        assert listed.status_code == 200
        assert any(item["id"] == config_id for item in listed.json()["items"])

        fetched = client.get(f"/api/v1/preprocessing/{config_id}", headers=headers_a)
        assert fetched.status_code == 200
        assert fetched.json()["name"] == "Live Default Config"

        updated_payload = {**cfg_payload, "numeric_scaling": "robust"}
        updated = client.patch(
            f"/api/v1/preprocessing/{config_id}",
            headers=headers_a,
            json={"name": "Updated Live Config", "config": updated_payload},
        )
        assert updated.status_code == 200
        assert updated.json()["name"] == "Updated Live Config"
        assert updated.json()["config_json"]["numeric_scaling"] == "robust"

        # Unauthenticated API check
        assert client.get(f"/api/v1/preprocessing/{config_id}").status_code == 401

        # Cross-user API isolation
        assert (
            client.post(
                f"/api/v1/datasets/{dataset_id}/preprocessing/preview",
                headers=headers_b,
                json={"config": cfg_payload},
            ).status_code
            == 404
        )
        assert (
            client.post(
                f"/api/v1/datasets/{dataset_id}/preprocessing",
                headers=headers_b,
                json={"name": "Intrude", "config": cfg_payload},
            ).status_code
            == 404
        )
        assert (
            client.get(
                f"/api/v1/datasets/{dataset_id}/preprocessing", headers=headers_b
            ).status_code
            == 404
        )
        assert (
            client.get(f"/api/v1/preprocessing/{config_id}", headers=headers_b).status_code == 404
        )
        assert (
            client.patch(
                f"/api/v1/preprocessing/{config_id}",
                headers=headers_b,
                json={"name": "Hijack"},
            ).status_code
            == 404
        )
        assert (
            client.delete(f"/api/v1/preprocessing/{config_id}", headers=headers_b).status_code
            == 404
        )

        # Direct PostgREST RLS isolation
        headers_rest_b = {"apikey": anon_key, "Authorization": f"Bearer {token_b}"}
        rest_b = request_with_retry(
            "GET",
            f"{supabase_url}/rest/v1/preprocessing_configs",
            headers=headers_rest_b,
            params={"id": f"eq.{config_id}"},
            timeout=10.0,
        )
        assert rest_b.status_code == 200
        assert rest_b.json() == []

        patch_b = request_with_retry(
            "PATCH",
            f"{supabase_url}/rest/v1/preprocessing_configs",
            headers={**headers_rest_b, "Prefer": "return=representation"},
            params={"id": f"eq.{config_id}"},
            json={"name": "RLS Hijack"},
            timeout=10.0,
        )
        assert patch_b.status_code in (200, 403, 404)
        if patch_b.status_code == 200:
            assert patch_b.json() == []

        delete_b = request_with_retry(
            "DELETE",
            f"{supabase_url}/rest/v1/preprocessing_configs",
            headers={**headers_rest_b, "Prefer": "return=representation"},
            params={"id": f"eq.{config_id}"},
            timeout=10.0,
        )
        assert delete_b.status_code in (200, 403, 404)
        if delete_b.status_code == 200:
            assert delete_b.json() == []

        forged_b = request_with_retry(
            "POST",
            f"{supabase_url}/rest/v1/preprocessing_configs",
            headers={**headers_rest_b, "Content-Type": "application/json"},
            json={
                "dataset_id": dataset_id,
                "owner_id": user_b_id,
                "name": "Forged Config",
                "config_json": cfg_payload,
            },
            timeout=10.0,
        )
        assert forged_b.status_code == 403

        # User A delete lifecycle
        deleted = client.delete(f"/api/v1/preprocessing/{config_id}", headers=headers_a)
        assert deleted.status_code == 204
        assert (
            client.get(f"/api/v1/preprocessing/{config_id}", headers=headers_a).status_code == 404
        )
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
