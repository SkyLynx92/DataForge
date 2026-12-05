"""Live Supabase E2E test covering the complete Milestone 0–6 workflow with mocked Groq.

Skips cleanly when Supabase test user credentials are not configured or required
migrations have not been applied. Uses mocked Groq transport so live API credits
are never consumed and explanation assertions remain deterministic.
"""

import contextlib
import json
import os
import time
from uuid import uuid4

import httpx
import pytest
from dotenv import load_dotenv
from fastapi.testclient import TestClient
from pydantic import SecretStr

from services.api.app.ai_explanations import GroqExplanationService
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


def _missing_vars(settings: Settings) -> list[str]:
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
_MISSING = _missing_vars(_SETTINGS)

pytestmark = pytest.mark.skipif(
    bool(_MISSING),
    reason=f"Live E2E test skipped; missing env vars: {', '.join(_MISSING)}",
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


def _poll_job(client: TestClient, headers: dict[str, str], job_id: str) -> dict[str, object]:
    for _ in range(40):
        resp = client.get(f"/api/v1/jobs/{job_id}", headers=headers)
        assert resp.status_code == 200
        body: dict[str, object] = resp.json()
        if body["status"] in ("succeeded", "failed", "cancelled"):
            return body
        time.sleep(0.25)
    raise AssertionError(f"Job {job_id} did not finish within polling window.")


def test_live_supabase_complete_e2e_workflow_and_rls() -> None:
    """Run full Milestone 0–6 flow against live Supabase with mocked Groq and RLS checks."""
    supabase_url = _SETTINGS.supabase_url.strip().rstrip("/")
    anon_key = _SETTINGS.supabase_anon_key.strip()
    dataset_bucket = _SETTINGS.dataset_bucket.strip()

    token_a, _ = _sign_in(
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

    for table in ("projects", "datasets", "analysis_jobs", "experiments", "reports"):
        probe = request_with_retry(
            "GET",
            f"{supabase_url}/rest/v1/{table}",
            headers={"apikey": anon_key, "Authorization": f"Bearer {token_a}"},
            params={"select": "id", "limit": "1"},
            timeout=10.0,
        )
        if probe.status_code == 404:
            pytest.skip(f"Required Supabase table '{table}' is not migrated yet.")

    def mock_groq(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": json.dumps(
                                {
                                    "narrative": (
                                        "Mocked deterministic Groq summary for live E2E run."
                                    ),
                                    "key_points": ["Metrics derived from held-out test split."],
                                    "caveats": ["No causal inference."],
                                }
                            ),
                        }
                    }
                ]
            },
        )

    e2e_settings = _SETTINGS.model_copy(
        update={
            "ai_provider": "groq",
            "groq_api_key": SecretStr("live-e2e-mock-key"),
            "groq_model": "openai/gpt-oss-20b",
        }
    )
    app = create_app(e2e_settings)
    app.state.explanation_service = GroqExplanationService(
        settings=e2e_settings,
        client=httpx.Client(transport=httpx.MockTransport(mock_groq)),
    )
    client = TestClient(app)
    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    project_id: str | None = None
    storage_path: str | None = None
    experiment_id: str | None = None
    report_id: str | None = None

    try:
        # 1. Project
        proj = client.post(
            "/api/v1/projects",
            headers=headers_a,
            json={"name": f"Live E2E {uuid4().hex[:8]}"},
        )
        assert proj.status_code == 201
        project_id = str(proj.json()["id"])

        # 2. Dataset upload & preview
        rows = ["id_col,age,spend,tier,churn"] + [
            f"ROW_{i},{20 + i},{100 + i * 10},{'pro' if i % 2 == 0 else 'basic'},"
            f"{'yes' if i >= 12 else 'no'}"
            for i in range(24)
        ]
        ds = client.post(
            f"/api/v1/projects/{project_id}/datasets",
            headers=headers_a,
            files={"file": ("live_e2e.csv", ("\n".join(rows) + "\n").encode(), "text/csv")},
        )
        assert ds.status_code == 201
        dataset_id = str(ds.json()["id"])
        storage_path = str(ds.json()["storage_path"])
        assert (
            client.get(f"/api/v1/datasets/{dataset_id}/preview", headers=headers_a).status_code
            == 200
        )

        # 3. Profile & EDA
        prof_job = client.post(f"/api/v1/datasets/{dataset_id}/profile", headers=headers_a)
        assert prof_job.status_code == 202
        assert _poll_job(client, headers_a, str(prof_job.json()["id"]))["status"] == "succeeded"

        eda_job = client.post(f"/api/v1/datasets/{dataset_id}/eda", headers=headers_a)
        assert eda_job.status_code == 202
        assert _poll_job(client, headers_a, str(eda_job.json()["id"]))["status"] == "succeeded"

        # 4. Preprocessing config & ML training
        prep = client.post(
            f"/api/v1/datasets/{dataset_id}/preprocessing",
            headers=headers_a,
            json={
                "name": "E2E Prep",
                "config": {"target_column": "churn", "drop_columns": ["id_col"]},
                "is_default": True,
            },
        )
        assert prep.status_code == 201

        exp = client.post(
            f"/api/v1/datasets/{dataset_id}/experiments",
            headers=headers_a,
            json={
                "name": "Live E2E Train",
                "task_type": "classification",
                "target_column": "churn",
                "models": ["dummy_classifier", "logistic_regression"],
                "test_size": 0.25,
                "random_seed": 42,
                "preprocessing_config_id": prep.json()["id"],
            },
        )
        assert exp.status_code == 202
        experiment_id = str(exp.json()["id"])
        _poll_job(client, headers_a, str(exp.json()["job_id"]))

        # 5. Grounded explanation (mocked Groq)
        exp_ai = client.post(
            f"/api/v1/datasets/{dataset_id}/explanations",
            headers=headers_a,
            json={"scope": "experiment", "experiment_id": experiment_id},
        )
        assert exp_ai.status_code == 200
        assert exp_ai.json()["is_ai_assisted"] is True
        assert exp_ai.json()["grounded_summary"]["raw_rows_included"] is False

        # 6. Report generation, download & exports
        rep = client.post(
            f"/api/v1/projects/{project_id}/reports",
            headers=headers_a,
            json={
                "dataset_id": dataset_id,
                "experiment_id": experiment_id,
                "title": "Live E2E Report",
                "report_type": "full",
                "include_profile": True,
                "include_eda": True,
                "include_experiment": True,
                "include_ai_summary": True,
            },
        )
        assert rep.status_code == 201
        report_id = str(rep.json()["id"])
        dl = client.get(f"/api/v1/reports/{report_id}/download", headers=headers_a)
        assert dl.status_code == 200
        assert dl.content.startswith(b"%PDF-1.4")

        assert (
            client.get(
                f"/api/v1/experiments/{experiment_id}/exports/model",
                headers=headers_a,
            ).status_code
            == 400
        )
        assert (
            client.get(
                f"/api/v1/experiments/{experiment_id}/exports/model",
                headers=headers_a,
                params={"acknowledge_security_warning": "true"},
            ).status_code
            == 200
        )

        # 7. Cross-user RLS & export authorization checks
        assert client.get(f"/api/v1/datasets/{dataset_id}", headers=headers_b).status_code == 404
        assert (
            client.get(f"/api/v1/experiments/{experiment_id}", headers=headers_b).status_code == 404
        )
        assert (
            client.get(f"/api/v1/reports/{report_id}/download", headers=headers_b).status_code
            == 404
        )
        assert (
            client.get(
                f"/api/v1/experiments/{experiment_id}/exports/model",
                headers=headers_b,
                params={"acknowledge_security_warning": "true"},
            ).status_code
            == 404
        )
    finally:
        if report_id:
            with contextlib.suppress(Exception):
                client.delete(f"/api/v1/reports/{report_id}", headers=headers_a)
        if experiment_id:
            with contextlib.suppress(Exception):
                client.delete(f"/api/v1/experiments/{experiment_id}", headers=headers_a)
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
