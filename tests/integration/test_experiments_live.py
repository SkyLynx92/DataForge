"""Live Supabase integration tests for Milestone 5 experiments, artifacts bucket, and RLS.

Skips safely when credentials are missing OR when the Milestone 5 migration
(`20261204000005_create_experiments_and_artifacts.sql`) has not yet been applied.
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
    reason=f"Live experiment RLS tests skipped; missing env vars: {', '.join(_MISSING_VARS)}",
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


def test_live_experiment_training_artifacts_and_rls_isolation() -> None:
    """Verify live async training, private artifact bucket, comparison, and cross-user RLS."""
    supabase_url = _SETTINGS.supabase_url.strip().rstrip("/")
    anon_key = _SETTINGS.supabase_anon_key.strip()
    dataset_bucket = _SETTINGS.dataset_bucket.strip()
    artifact_bucket = _SETTINGS.artifact_bucket.strip()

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
        f"{supabase_url}/rest/v1/experiments",
        headers={"apikey": anon_key},
        params={"select": "id", "limit": "1"},
        timeout=10.0,
    )
    assert anon_rest.status_code in (401, 403)

    probe = request_with_retry(
        "GET",
        f"{supabase_url}/rest/v1/experiments",
        headers={"apikey": anon_key, "Authorization": f"Bearer {token_a}"},
        params={"select": "id", "limit": "1"},
        timeout=10.0,
    )
    if probe.status_code == 404:
        pytest.skip("Milestone 5 migration (public.experiments) is not applied on Supabase.")

    client = TestClient(create_app(_SETTINGS))
    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    project_id: str | None = None
    dataset_id: str | None = None
    storage_path: str | None = None
    artifact_paths: list[str] = []

    try:
        project_id = str(
            client.post(
                "/api/v1/projects",
                headers=headers_a,
                json={"name": f"Exp Live {uuid4().hex[:8]}"},
            ).json()["id"]
        )
        rows = ["x,cat,y"]
        for i in range(16):
            rows.append(f"{i},{'A' if i % 2 == 0 else 'B'},{'yes' if i >= 8 else 'no'}")
        ds = client.post(
            f"/api/v1/projects/{project_id}/datasets",
            headers=headers_a,
            files={"file": ("live_train.csv", ("\n".join(rows) + "\n").encode(), "text/csv")},
        ).json()
        dataset_id = str(ds["id"])
        storage_path = str(ds["storage_path"])

        def _run_experiment(exp_name: str, model_name: str) -> dict[str, object]:
            exp_start = client.post(
                f"/api/v1/datasets/{dataset_id}/experiments",
                headers=headers_a,
                json={
                    "name": exp_name,
                    "task_type": "classification",
                    "target_column": "y",
                    "models": [model_name],
                },
            )
            assert exp_start.status_code == 202
            exp_id = str(exp_start.json()["id"])

            for _ in range(60):
                poll = client.get(f"/api/v1/experiments/{exp_id}", headers=headers_a).json()
                if poll["status"] in ("succeeded", "failed"):
                    assert poll["status"] == "succeeded", poll.get("error_message_safe")
                    return dict(poll)
                time.sleep(0.3)
            pytest.fail(f"Experiment {exp_id} did not finish within timeout.")

        final_exp_1 = _run_experiment("Live Cls Logistic", "logistic_regression")
        final_exp_2 = _run_experiment("Live Cls RandomForest", "random_forest_classifier")
        exp1_id = str(final_exp_1["id"])
        exp2_id = str(final_exp_2["id"])
        art1 = str(final_exp_1["artifact_path"])
        art2 = str(final_exp_2["artifact_path"])
        artifact_paths.extend([art1, art2])

        # Listing, retrieval & comparison for User A
        ds_exps = client.get(f"/api/v1/datasets/{dataset_id}/experiments", headers=headers_a)
        assert ds_exps.status_code == 200
        assert {exp1_id, exp2_id}.issubset({item["id"] for item in ds_exps.json()["items"]})

        proj_exps = client.get(f"/api/v1/projects/{project_id}/experiments", headers=headers_a)
        assert proj_exps.status_code == 200
        assert {exp1_id, exp2_id}.issubset({item["id"] for item in proj_exps.json()["items"]})

        fetched_1 = client.get(f"/api/v1/experiments/{exp1_id}", headers=headers_a)
        assert fetched_1.status_code == 200
        assert fetched_1.json()["metrics_json"]["split"]["fitted_on_train_only"] is True

        cmp_resp = client.post(
            "/api/v1/experiments/compare",
            headers=headers_a,
            json={"experiment_ids": [exp1_id, exp2_id]},
        )
        assert cmp_resp.status_code == 200
        assert cmp_resp.json()["primary_metric"] == "f1_weighted"
        assert len(cmp_resp.json()["items"]) == 2

        # Private artifact bucket checks: User A can download; anonymous & User B blocked
        headers_rest_a = {"apikey": anon_key, "Authorization": f"Bearer {token_a}"}
        art_a = request_with_retry(
            "GET",
            f"{supabase_url}/storage/v1/object/{artifact_bucket}/{art1}",
            headers=headers_rest_a,
            timeout=15.0,
        )
        assert art_a.status_code == 200
        assert len(art_a.content) > 0

        anon_public_art = request_with_retry(
            "GET",
            f"{supabase_url}/storage/v1/object/public/{artifact_bucket}/{art1}",
            timeout=10.0,
        )
        assert anon_public_art.status_code in (400, 401, 403, 404)

        anon_auth_art = request_with_retry(
            "GET",
            f"{supabase_url}/storage/v1/object/{artifact_bucket}/{art1}",
            headers={"apikey": anon_key},
            timeout=10.0,
        )
        assert anon_auth_art.status_code in (400, 401, 403, 404)

        headers_rest_b = {"apikey": anon_key, "Authorization": f"Bearer {token_b}"}
        art_b = request_with_retry(
            "GET",
            f"{supabase_url}/storage/v1/object/{artifact_bucket}/{art1}",
            headers=headers_rest_b,
            timeout=10.0,
        )
        assert art_b.status_code in (400, 403, 404)

        # Unauthenticated & Cross-user API isolation
        assert client.get(f"/api/v1/experiments/{exp1_id}").status_code == 401
        assert (
            client.get(f"/api/v1/datasets/{dataset_id}/experiments", headers=headers_b).status_code
            == 404
        )
        assert (
            client.get(f"/api/v1/projects/{project_id}/experiments", headers=headers_b).status_code
            == 404
        )
        assert client.get(f"/api/v1/experiments/{exp1_id}", headers=headers_b).status_code == 404
        assert (
            client.post(
                "/api/v1/experiments/compare",
                headers=headers_b,
                json={"experiment_ids": [exp1_id, exp2_id]},
            ).status_code
            == 404
        )
        assert client.delete(f"/api/v1/experiments/{exp1_id}", headers=headers_b).status_code == 404

        # Direct PostgREST RLS isolation
        assert (
            request_with_retry(
                "GET",
                f"{supabase_url}/rest/v1/experiments",
                headers=headers_rest_b,
                params={"id": f"eq.{exp1_id}"},
                timeout=10.0,
            ).json()
            == []
        )

        patch_b = request_with_retry(
            "PATCH",
            f"{supabase_url}/rest/v1/experiments",
            headers={**headers_rest_b, "Prefer": "return=representation"},
            params={"id": f"eq.{exp1_id}"},
            json={"status": "failed"},
            timeout=10.0,
        )
        assert patch_b.status_code in (200, 403, 404)
        if patch_b.status_code == 200:
            assert patch_b.json() == []

        delete_b = request_with_retry(
            "DELETE",
            f"{supabase_url}/rest/v1/experiments",
            headers={**headers_rest_b, "Prefer": "return=representation"},
            params={"id": f"eq.{exp1_id}"},
            timeout=10.0,
        )
        assert delete_b.status_code in (200, 403, 404)
        if delete_b.status_code == 200:
            assert delete_b.json() == []

        forged_b = request_with_retry(
            "POST",
            f"{supabase_url}/rest/v1/experiments",
            headers={**headers_rest_b, "Content-Type": "application/json"},
            json={
                "project_id": project_id,
                "dataset_id": dataset_id,
                "owner_id": user_b_id,
                "name": "Forged Experiment",
                "task_type": "classification",
                "target_column": "y",
                "config_json": {},
            },
            timeout=10.0,
        )
        assert forged_b.status_code == 403

        # User A delete verifies experiment & artifact removal
        assert client.delete(f"/api/v1/experiments/{exp1_id}", headers=headers_a).status_code == 204
        assert client.get(f"/api/v1/experiments/{exp1_id}", headers=headers_a).status_code == 404
    finally:
        for art_path in artifact_paths:
            request_with_retry(
                "DELETE",
                f"{supabase_url}/storage/v1/object/{artifact_bucket}/{art_path}",
                headers={"apikey": anon_key, "Authorization": f"Bearer {token_a}"},
                timeout=10.0,
            )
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
                f"{supabase_url}/storage/v1/object/{dataset_bucket}/{storage_path}",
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
