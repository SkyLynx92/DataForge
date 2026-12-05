"""Live Supabase Auth + PostgreSQL RLS integration verification.

This module skips safely unless all required non-privileged test credentials
are configured in the environment (or root `.env`):
- SUPABASE_URL
- SUPABASE_ANON_KEY
- TEST_USER_A_EMAIL / TEST_USER_A_PASSWORD
- TEST_USER_B_EMAIL / TEST_USER_B_PASSWORD

It intentionally never requires `SUPABASE_SERVICE_ROLE_KEY` or database passwords.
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
    reason=f"Live Supabase RLS tests skipped; missing env vars: {', '.join(_MISSING_VARS)}",
)


def _sign_in_password(
    supabase_url: str,
    anon_key: str,
    email: str,
    password: str,
) -> tuple[str, str]:
    response = request_with_retry(
        "POST",
        f"{supabase_url}/auth/v1/token",
        params={"grant_type": "password"},
        headers={"apikey": anon_key, "Content-Type": "application/json"},
        json={"email": email, "password": password},
        timeout=15.0,
        retry_read=True,
    )
    assert response.status_code == 200, (
        f"Supabase sign-in failed for {email}: HTTP {response.status_code}"
    )
    payload = response.json()
    return str(payload["access_token"]), str(payload["user"]["id"])


def test_live_supabase_rls_and_api_isolation() -> None:
    """Verify end-to-end auth, project CRUD, spoof protection, and RLS isolation."""
    supabase_url = _SETTINGS.supabase_url.strip().rstrip("/")
    anon_key = _SETTINGS.supabase_anon_key.strip()

    token_a, user_a_id = _sign_in_password(
        supabase_url,
        anon_key,
        os.environ["TEST_USER_A_EMAIL"],
        os.environ["TEST_USER_A_PASSWORD"],
    )
    token_b, user_b_id = _sign_in_password(
        supabase_url,
        anon_key,
        os.environ["TEST_USER_B_EMAIL"],
        os.environ["TEST_USER_B_PASSWORD"],
    )
    assert user_a_id != user_b_id, "TEST_USER_A and TEST_USER_B must be distinct accounts."

    client = TestClient(create_app(_SETTINGS))
    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    created_ids_a: list[str] = []
    created_ids_b: list[str] = []

    try:
        # 0. Missing and invalid Bearer tokens are rejected against live Supabase Auth
        missing_auth = client.get("/api/v1/projects")
        assert missing_auth.status_code == 401
        assert missing_auth.headers.get("WWW-Authenticate") == "Bearer"

        invalid_auth = client.get(
            "/api/v1/projects",
            headers={"Authorization": "Bearer invalid.jwt.token"},
        )
        assert invalid_auth.status_code == 401
        assert invalid_auth.headers.get("WWW-Authenticate") == "Bearer"

        # 1. User A creates, lists, reads, renames, archives, and restores via API
        unique_name = f"RLS Live Test {uuid4().hex[:8]}"
        create_resp = client.post(
            "/api/v1/projects",
            headers=headers_a,
            json={"name": unique_name, "description": "Live RLS check"},
        )
        assert create_resp.status_code == 201
        project_a = create_resp.json()
        project_a_id = str(project_a["id"])
        created_ids_a.append(project_a_id)
        assert project_a["owner_id"] == user_a_id

        rename_resp = client.patch(
            f"/api/v1/projects/{project_a_id}",
            headers=headers_a,
            json={"name": f"{unique_name} Renamed", "archived": True},
        )
        assert rename_resp.status_code == 200
        assert rename_resp.json()["archived_at"] is not None

        restore_resp = client.patch(
            f"/api/v1/projects/{project_a_id}",
            headers=headers_a,
            json={"archived": False},
        )
        assert restore_resp.status_code == 200
        assert restore_resp.json()["archived_at"] is None

        # 2. User B cannot see, read, or mutate User A's project via API
        list_b = client.get("/api/v1/projects?include_archived=true", headers=headers_b)
        assert list_b.status_code == 200
        assert all(item["id"] != project_a_id for item in list_b.json()["items"])

        assert client.get(f"/api/v1/projects/{project_a_id}", headers=headers_b).status_code == 404
        assert (
            client.patch(
                f"/api/v1/projects/{project_a_id}",
                headers=headers_b,
                json={"name": "Hijacked"},
            ).status_code
            == 404
        )

        # 3. Spoofed owner_id in User B's request is ignored; project is owned by User B
        spoof_resp = client.post(
            "/api/v1/projects",
            headers=headers_b,
            json={"name": f"Spoof Check {uuid4().hex[:8]}", "owner_id": user_a_id},
        )
        assert spoof_resp.status_code == 201
        spoof_project = spoof_resp.json()
        project_b_id = str(spoof_project["id"])
        created_ids_b.append(project_b_id)
        assert spoof_project["owner_id"] == user_b_id

        # Symmetric API isolation: User A cannot list, read, or update User B's project
        list_a = client.get("/api/v1/projects?include_archived=true", headers=headers_a)
        assert list_a.status_code == 200
        assert all(item["id"] != project_b_id for item in list_a.json()["items"])
        assert client.get(f"/api/v1/projects/{project_b_id}", headers=headers_a).status_code == 404
        assert (
            client.patch(
                f"/api/v1/projects/{project_b_id}",
                headers=headers_a,
                json={"name": "Hijacked by A"},
            ).status_code
            == 404
        )

        # 4. Direct PostgREST checks proving PostgreSQL RLS independently of FastAPI
        rest_url = f"{supabase_url}/rest/v1/projects"
        anon_get = request_with_retry("GET", rest_url, headers={"apikey": anon_key}, timeout=10.0)
        assert anon_get.status_code in (401, 403)

        rls_headers_b = {
            "apikey": anon_key,
            "Authorization": f"Bearer {token_b}",
            "Content-Type": "application/json",
            "Prefer": "return=representation",
        }
        b_get = request_with_retry(
            "GET",
            rest_url,
            headers=rls_headers_b,
            params={"id": f"eq.{project_a_id}"},
            timeout=10.0,
        )
        assert b_get.status_code == 200
        assert b_get.json() == []

        b_patch = request_with_retry(
            "PATCH",
            rest_url,
            headers=rls_headers_b,
            params={"id": f"eq.{project_a_id}"},
            json={"name": "Direct PostgREST Hijack"},
            timeout=10.0,
        )
        assert b_patch.status_code == 200
        assert b_patch.json() == []

        b_delete = request_with_retry(
            "DELETE",
            rest_url,
            headers=rls_headers_b,
            params={"id": f"eq.{project_a_id}"},
            timeout=10.0,
        )
        assert b_delete.status_code == 200
        assert b_delete.json() == []

        b_forged_insert = request_with_retry(
            "POST",
            rest_url,
            headers=rls_headers_b,
            json={"owner_id": user_a_id, "name": "Forged RLS Insert"},
            timeout=10.0,
        )
        assert b_forged_insert.status_code == 403

        # Symmetric PostgREST RLS: User A cannot read, update, or delete User B's project
        rls_headers_a = {
            "apikey": anon_key,
            "Authorization": f"Bearer {token_a}",
            "Content-Type": "application/json",
            "Prefer": "return=representation",
        }
        assert (
            request_with_retry(
                "GET",
                rest_url,
                headers=rls_headers_a,
                params={"id": f"eq.{project_b_id}"},
                timeout=10.0,
            ).json()
            == []
        )
        assert (
            request_with_retry(
                "PATCH",
                rest_url,
                headers=rls_headers_a,
                params={"id": f"eq.{project_b_id}"},
                json={"name": "Direct PostgREST Hijack by A"},
                timeout=10.0,
            ).json()
            == []
        )
        assert (
            request_with_retry(
                "DELETE",
                rest_url,
                headers=rls_headers_a,
                params={"id": f"eq.{project_b_id}"},
                timeout=10.0,
            ).json()
            == []
        )

        # Confirm User A's project still exists untouched
        verify_a = client.get(f"/api/v1/projects/{project_a_id}", headers=headers_a)
        assert verify_a.status_code == 200
        assert verify_a.json()["name"] == f"{unique_name} Renamed"
    finally:
        for pid in created_ids_a:
            request_with_retry(
                "DELETE",
                f"{supabase_url}/rest/v1/projects",
                headers={"apikey": anon_key, "Authorization": f"Bearer {token_a}"},
                params={"id": f"eq.{pid}"},
                timeout=10.0,
            )
        for pid in created_ids_b:
            request_with_retry(
                "DELETE",
                f"{supabase_url}/rest/v1/projects",
                headers={"apikey": anon_key, "Authorization": f"Bearer {token_b}"},
                params={"id": f"eq.{pid}"},
                timeout=10.0,
            )
