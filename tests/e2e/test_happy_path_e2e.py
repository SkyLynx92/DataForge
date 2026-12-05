"""Hermetic end-to-end test covering the complete Milestone 0–6 workflow with mocked Groq."""

import csv
import io
import json
from typing import Any

import httpx
from fastapi.testclient import TestClient

from services.api.app.ai_explanations import GroqExplanationService
from services.api.app.config import Settings
from services.api.app.main import create_app
from services.api.tests.test_analysis_api import InMemoryAnalysisJobRepository
from services.api.tests.test_datasets_api import (
    InMemoryDatasetRepository,
    InMemoryDatasetStorage,
    InMemoryProjectRepository,
    StubTokenVerifier,
)
from services.api.tests.test_experiments_api import InMemoryExperimentRepository
from services.api.tests.test_explanations_and_reports_api import InMemoryReportRepository
from services.api.tests.test_preprocessing_api import InMemoryPreprocessingConfigRepository
from services.worker.jobs import InlineJobRunner


def _demo_csv_bytes() -> bytes:
    lines = ["customer_id,age,tenure_months,monthly_spend,plan_tier,churned"]
    for i in range(36):
        age = 22 + (i % 30)
        tenure = 2 + (i * 2) % 48
        spend = round(29.0 + (i % 5) * 18.5, 2)
        tier = ["starter", "pro", "enterprise"][i % 3]
        churn = "yes" if (i % 4 == 0 or spend > 80.0) else "no"
        lines.append(f"CUST_{i:03d},{age},{tenure},{spend},{tier},{churn}")
    return ("\n".join(lines) + "\n").encode("utf-8")


def test_complete_milestone_0_to_6_happy_path_and_isolation() -> None:
    """Exercise full Milestone 0-6 workflow and cross-user isolation end-to-end."""
    groq_calls: list[dict[str, Any]] = []

    def mock_groq_handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("authorization") == "Bearer e2e-mock-groq-key"
        body = json.loads(request.content.decode("utf-8"))
        groq_calls.append(body)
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
                                        "Held-out test metrics show Logistic Regression "
                                        "performed above the Dummy Classifier baseline."
                                    ),
                                    "key_points": [
                                        "36 rows and 6 columns were evaluated.",
                                        "Preprocessing fitted strictly on training split.",
                                    ],
                                    "caveats": [
                                        "Small sample size; correlations do not imply causation.",
                                    ],
                                }
                            ),
                        }
                    }
                ]
            },
        )

    settings = Settings(
        _env_file=None,
        app_env="test",
        supabase_url="https://example.supabase.co",
        supabase_anon_key="anon",
        ai_provider="groq",
        groq_api_key="e2e-mock-groq-key",
        groq_model="openai/gpt-oss-20b",
    )
    app = create_app(settings)
    app.state.token_verifier = StubTokenVerifier()
    app.state.project_repository = InMemoryProjectRepository()
    app.state.dataset_repository = InMemoryDatasetRepository()
    app.state.dataset_storage = InMemoryDatasetStorage()
    app.state.artifact_storage = InMemoryDatasetStorage()
    app.state.preprocessing_config_repository = InMemoryPreprocessingConfigRepository()
    app.state.analysis_job_repository = InMemoryAnalysisJobRepository()
    app.state.experiment_repository = InMemoryExperimentRepository()
    app.state.report_repository = InMemoryReportRepository()
    app.state.job_runner = InlineJobRunner()
    app.state.explanation_service = GroqExplanationService(
        settings=settings,
        client=httpx.Client(transport=httpx.MockTransport(mock_groq_handler)),
    )

    client = TestClient(app)
    headers_a = {"Authorization": "Bearer token-user-a"}
    headers_b = {"Authorization": "Bearer token-user-b"}

    # 1. Health & unauthenticated guard
    health = client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.headers["X-Content-Type-Options"] == "nosniff"
    assert client.get("/api/v1/projects").status_code == 401

    # 2. Auth & Project CRUD
    me = client.get("/api/v1/auth/me", headers=headers_a)
    assert me.status_code == 200
    proj_resp = client.post(
        "/api/v1/projects",
        headers=headers_a,
        json={"name": "E2E Churn Study", "description": "Milestone 7 E2E"},
    )
    assert proj_resp.status_code == 201
    project_id = proj_resp.json()["id"]

    # 3. Upload, preview & schema override
    upload = client.post(
        f"/api/v1/projects/{project_id}/datasets",
        headers=headers_a,
        files={"file": ("churn_demo.csv", _demo_csv_bytes(), "text/csv")},
    )
    assert upload.status_code == 201
    dataset_id = upload.json()["id"]
    assert upload.json()["row_count"] == 36

    preview = client.get(f"/api/v1/datasets/{dataset_id}/preview", headers=headers_a)
    assert preview.status_code == 200
    assert len(preview.json()["rows"]) == 36

    schema_patch = client.patch(
        f"/api/v1/datasets/{dataset_id}/schema",
        headers=headers_a,
        json={"overrides": {"customer_id": "text"}},
    )
    assert schema_patch.status_code == 200

    # 4. Profiling & EDA
    assert (
        client.post(f"/api/v1/datasets/{dataset_id}/profile", headers=headers_a).status_code == 202
    )
    profile = client.get(f"/api/v1/datasets/{dataset_id}/profile", headers=headers_a)
    assert profile.status_code == 200
    assert profile.json()["profile"]["summary"]["row_count"] == 36

    assert client.post(f"/api/v1/datasets/{dataset_id}/eda", headers=headers_a).status_code == 202
    eda = client.get(f"/api/v1/datasets/{dataset_id}/eda", headers=headers_a)
    assert eda.status_code == 200
    assert eda.json()["eda"]["total_row_count"] == 36

    # 5. Preprocessing preview & persistence
    prep_cfg = {
        "target_column": "churned",
        "drop_columns": ["customer_id"],
        "numeric_scaling": "standard",
    }
    prep_preview = client.post(
        f"/api/v1/datasets/{dataset_id}/preprocessing/preview",
        headers=headers_a,
        json={"config": prep_cfg, "preview_limit": 10},
    )
    assert prep_preview.status_code == 200
    saved_prep = client.post(
        f"/api/v1/datasets/{dataset_id}/preprocessing",
        headers=headers_a,
        json={"name": "Drop ID + Scale", "config": prep_cfg, "is_default": True},
    )
    assert saved_prep.status_code == 201
    prep_id = saved_prep.json()["id"]

    # 6. Target inspect & ML experiment training
    inspect_resp = client.post(
        f"/api/v1/datasets/{dataset_id}/target-inspect",
        headers=headers_a,
        json={"target_column": "churned"},
    )
    assert inspect_resp.status_code == 200
    assert inspect_resp.json()["suggested_task"] == "classification"

    exp_create = client.post(
        f"/api/v1/datasets/{dataset_id}/experiments",
        headers=headers_a,
        json={
            "name": "E2E Churn Baseline",
            "task_type": "classification",
            "target_column": "churned",
            "models": ["dummy_classifier", "logistic_regression", "random_forest_classifier"],
            "test_size": 0.25,
            "random_seed": 42,
            "preprocessing_config_id": prep_id,
        },
    )
    assert exp_create.status_code == 202
    experiment_id = exp_create.json()["id"]

    exp_detail = client.get(f"/api/v1/experiments/{experiment_id}", headers=headers_a)
    assert exp_detail.status_code == 200
    assert exp_detail.json()["status"] == "succeeded"

    # 7. Grounded Groq explanation (mocked)
    explain_resp = client.post(
        f"/api/v1/datasets/{dataset_id}/explanations",
        headers=headers_a,
        json={"scope": "experiment", "experiment_id": experiment_id},
    )
    assert explain_resp.status_code == 200
    explain_data = explain_resp.json()
    assert explain_data["is_ai_assisted"] is True
    assert explain_data["model_name"] == "openai/gpt-oss-20b"
    assert explain_data["grounded_summary"]["raw_rows_included"] is False
    assert len(groq_calls) == 1
    assert "CUST_000" not in json.dumps(groq_calls[0])

    # 8. Deterministic PDF report & CSV/JSON/model exports
    rep_resp = client.post(
        f"/api/v1/projects/{project_id}/reports",
        headers=headers_a,
        json={
            "dataset_id": dataset_id,
            "experiment_id": experiment_id,
            "title": "E2E Complete Report",
            "report_type": "full",
            "include_profile": True,
            "include_eda": True,
            "include_experiment": True,
            "include_ai_summary": True,
        },
    )
    assert rep_resp.status_code == 201
    report_id = rep_resp.json()["id"]

    pdf_dl = client.get(f"/api/v1/reports/{report_id}/download", headers=headers_a)
    assert pdf_dl.status_code == 200
    assert pdf_dl.content.startswith(b"%PDF-1.4")

    csv_metrics = client.get(
        f"/api/v1/experiments/{experiment_id}/exports/metrics",
        headers=headers_a,
        params={"format": "csv"},
    )
    assert csv_metrics.status_code == 200
    assert len(list(csv.reader(io.StringIO(csv_metrics.text)))) == 4

    assert (
        client.get(
            f"/api/v1/experiments/{experiment_id}/exports/model",
            headers=headers_a,
        ).status_code
        == 400
    )
    model_dl = client.get(
        f"/api/v1/experiments/{experiment_id}/exports/model",
        headers=headers_a,
        params={"acknowledge_security_warning": "true"},
    )
    assert model_dl.status_code == 200
    assert len(model_dl.content) > 50

    # 9. Cross-user authorization checks
    assert client.get(f"/api/v1/projects/{project_id}", headers=headers_b).status_code == 404
    assert client.get(f"/api/v1/datasets/{dataset_id}", headers=headers_b).status_code == 404
    assert client.get(f"/api/v1/experiments/{experiment_id}", headers=headers_b).status_code == 404
    assert client.get(f"/api/v1/reports/{report_id}/download", headers=headers_b).status_code == 404
    assert (
        client.get(
            f"/api/v1/experiments/{experiment_id}/exports/model",
            headers=headers_b,
            params={"acknowledge_security_warning": "true"},
        ).status_code
        == 404
    )
