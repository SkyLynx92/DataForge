"""API tests for Milestone 5 ML training, evaluation, comparison, and isolation."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi.testclient import TestClient

from ml.training.config import TrainingConfig
from services.api.app.auth import AuthenticatedUser
from services.api.app.config import Settings
from services.api.app.main import create_app
from services.api.app.schemas import ExperimentResponse, JobStatus
from services.api.tests.test_analysis_api import InMemoryAnalysisJobRepository
from services.api.tests.test_datasets_api import (
    InMemoryDatasetRepository,
    InMemoryDatasetStorage,
    InMemoryProjectRepository,
    StubTokenVerifier,
)
from services.api.tests.test_preprocessing_api import InMemoryPreprocessingConfigRepository
from services.worker.jobs import InlineJobRunner


class InMemoryExperimentRepository:
    """Owner-scoped in-memory experiment store mirroring PostgreSQL RLS."""

    def __init__(self) -> None:
        self._rows: dict[UUID, ExperimentResponse] = {}

    def create_experiment(
        self,
        user: AuthenticatedUser,
        *,
        experiment_id: UUID,
        project_id: UUID,
        dataset_id: UUID,
        preprocessing_config_id: UUID | None,
        job_id: UUID | None,
        name: str,
        config: TrainingConfig,
    ) -> ExperimentResponse:
        exp = ExperimentResponse(
            id=experiment_id,
            project_id=project_id,
            dataset_id=dataset_id,
            preprocessing_config_id=preprocessing_config_id,
            job_id=job_id,
            owner_id=user.id,
            name=name,
            task_type=config.task_type,
            target_column=config.target_column,
            status="queued",
            config_json=config,
            created_at=datetime.now(UTC),
        )
        self._rows[exp.id] = exp
        return exp

    def get_for_user(
        self, user: AuthenticatedUser, experiment_id: UUID
    ) -> ExperimentResponse | None:
        exp = self._rows.get(experiment_id)
        if exp is None or exp.owner_id != user.id:
            return None
        return exp

    def list_for_dataset(
        self,
        user: AuthenticatedUser,
        dataset_id: UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ExperimentResponse]:
        items = [
            e for e in self._rows.values() if e.owner_id == user.id and e.dataset_id == dataset_id
        ]
        items.sort(key=lambda e: e.created_at, reverse=True)
        return items[offset : offset + limit]

    def list_for_project(
        self,
        user: AuthenticatedUser,
        project_id: UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ExperimentResponse]:
        items = [
            e for e in self._rows.values() if e.owner_id == user.id and e.project_id == project_id
        ]
        items.sort(key=lambda e: e.created_at, reverse=True)
        return items[offset : offset + limit]

    def update_experiment(
        self,
        user: AuthenticatedUser,
        experiment_id: UUID,
        *,
        status_value: JobStatus | None = None,
        metrics_json: dict[str, Any] | None = None,
        best_model_name: str | None = None,
        artifact_path: str | None = None,
        error_code: str | None = None,
        error_message_safe: str | None = None,
        started_at: datetime | None = None,
        finished_at: datetime | None = None,
    ) -> ExperimentResponse | None:
        existing = self.get_for_user(user, experiment_id)
        if existing is None:
            return None
        updates: dict[str, Any] = {}
        if status_value is not None:
            updates["status"] = status_value
        if metrics_json is not None:
            updates["metrics_json"] = metrics_json
        if best_model_name is not None:
            updates["best_model_name"] = best_model_name
        if artifact_path is not None:
            updates["artifact_path"] = artifact_path
        if error_code is not None:
            updates["error_code"] = error_code
        if error_message_safe is not None:
            updates["error_message_safe"] = error_message_safe
        if started_at is not None:
            updates["started_at"] = started_at
        if finished_at is not None:
            updates["finished_at"] = finished_at
        updated = existing.model_copy(update=updates)
        self._rows[experiment_id] = updated
        return updated

    def delete(self, user: AuthenticatedUser, experiment_id: UUID) -> bool:
        if self.get_for_user(user, experiment_id) is None:
            return False
        del self._rows[experiment_id]
        return True


def _build_client() -> tuple[TestClient, dict[str, str], dict[str, str], InMemoryDatasetStorage]:
    app = create_app(
        Settings(
            _env_file=None, supabase_url="https://example.supabase.co", supabase_anon_key="anon"
        )
    )
    dataset_storage = InMemoryDatasetStorage()
    artifact_storage = InMemoryDatasetStorage()
    app.state.token_verifier = StubTokenVerifier()
    app.state.project_repository = InMemoryProjectRepository()
    app.state.dataset_repository = InMemoryDatasetRepository()
    app.state.dataset_storage = dataset_storage
    app.state.artifact_storage = artifact_storage
    app.state.preprocessing_config_repository = InMemoryPreprocessingConfigRepository()
    app.state.analysis_job_repository = InMemoryAnalysisJobRepository()
    app.state.experiment_repository = InMemoryExperimentRepository()
    app.state.job_runner = InlineJobRunner()
    return (
        TestClient(app),
        {"Authorization": "Bearer token-user-a"},
        {"Authorization": "Bearer token-user-b"},
        artifact_storage,
    )


def _upload_training_csv(client: TestClient, headers: dict[str, str]) -> tuple[str, str]:
    proj = client.post("/api/v1/projects", headers=headers, json={"name": "ML Proj"}).json()
    rows = ["age,salary,city,score,churn"]
    for i in range(24):
        city = "NYC" if i % 2 == 0 else "LA"
        age = 22 + i
        salary = 40000 + i * 2500
        score = round(10.0 + i * 1.5, 2)
        churn = "yes" if i >= 12 else "no"
        rows.append(f"{age},{salary},{city},{score},{churn}")
    csv_bytes = ("\n".join(rows) + "\n").encode("utf-8")
    ds = client.post(
        f"/api/v1/projects/{proj['id']}/datasets",
        headers=headers,
        files={"file": ("train.csv", csv_bytes, "text/csv")},
    ).json()
    return str(proj["id"]), str(ds["id"])


def test_target_inspect_training_comparison_and_artifact_isolation() -> None:
    """Verify classification & regression flows, comparison endpoint, and cross-user isolation."""
    client, headers_a, headers_b, artifact_storage = _build_client()
    project_id, dataset_id = _upload_training_csv(client, headers_a)

    # Target inspection
    insp = client.post(
        f"/api/v1/datasets/{dataset_id}/target-inspect",
        headers=headers_a,
        json={"target_column": "churn"},
    )
    assert insp.status_code == 200
    assert insp.json()["suggested_task"] == "classification"

    # Saved preprocessing config from Milestone 4
    prep = client.post(
        f"/api/v1/datasets/{dataset_id}/preprocessing",
        headers=headers_a,
        json={
            "name": "Clean Scale OneHot",
            "config": {"target_column": "churn", "numeric_scaling": "standard"},
            "is_default": True,
        },
    )
    assert prep.status_code == 201
    prep_id = prep.json()["id"]

    # Classification experiment 1 using saved preprocessing config
    exp1_resp = client.post(
        f"/api/v1/datasets/{dataset_id}/experiments",
        headers=headers_a,
        json={
            "name": "Cls Run 1",
            "task_type": "classification",
            "target_column": "churn",
            "models": ["logistic_regression"],
            "preprocessing_config_id": prep_id,
        },
    )
    assert exp1_resp.status_code == 202
    exp1_id = exp1_resp.json()["id"]

    exp1 = client.get(f"/api/v1/experiments/{exp1_id}", headers=headers_a).json()
    assert exp1["status"] == "succeeded"
    assert exp1["preprocessing_config_id"] == prep_id
    assert exp1["artifact_path"] in artifact_storage.objects

    # Classification experiment 2 with Random Forest
    exp2_resp = client.post(
        f"/api/v1/datasets/{dataset_id}/experiments",
        headers=headers_a,
        json={
            "name": "Cls Run 2",
            "task_type": "classification",
            "target_column": "churn",
            "models": ["random_forest_classifier"],
        },
    )
    assert exp2_resp.status_code == 202
    exp2_id = exp2_resp.json()["id"]

    # Compare two classification runs
    cmp_resp = client.post(
        "/api/v1/experiments/compare",
        headers=headers_a,
        json={"experiment_ids": [exp1_id, exp2_id]},
    )
    assert cmp_resp.status_code == 200
    assert cmp_resp.json()["primary_metric"] == "f1_weighted"
    assert len(cmp_resp.json()["items"]) == 2

    # Regression experiment + mixed comparison rejection
    reg_resp = client.post(
        f"/api/v1/datasets/{dataset_id}/experiments",
        headers=headers_a,
        json={
            "name": "Reg Score",
            "task_type": "regression",
            "target_column": "score",
            "models": ["ridge_regression"],
        },
    )
    assert reg_resp.status_code == 202
    reg_id = reg_resp.json()["id"]
    reg_fetched = client.get(f"/api/v1/experiments/{reg_id}", headers=headers_a).json()
    assert reg_fetched["status"] == "succeeded"
    assert reg_fetched["metrics_json"]["primary_metric"] == "rmse"

    mixed_cmp = client.post(
        "/api/v1/experiments/compare",
        headers=headers_a,
        json={"experiment_ids": [exp1_id, reg_id]},
    )
    assert mixed_cmp.status_code == 422

    # Project & dataset experiment history listing
    assert (
        client.get(f"/api/v1/datasets/{dataset_id}/experiments", headers=headers_a).json()["count"]
        == 3
    )
    assert (
        client.get(f"/api/v1/projects/{project_id}/experiments", headers=headers_a).json()["count"]
        == 3
    )

    # Cross-user isolation
    assert client.get(f"/api/v1/experiments/{exp1_id}", headers=headers_b).status_code == 404
    assert (
        client.get(f"/api/v1/datasets/{dataset_id}/experiments", headers=headers_b).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/experiments/compare",
            headers=headers_b,
            json={"experiment_ids": [exp1_id, exp2_id]},
        ).status_code
        == 404
    )
    assert client.delete(f"/api/v1/experiments/{exp1_id}", headers=headers_b).status_code == 404

    # Owner delete removes experiment and private artifact
    assert client.delete(f"/api/v1/experiments/{exp1_id}", headers=headers_a).status_code == 204
    assert client.get(f"/api/v1/experiments/{exp1_id}", headers=headers_a).status_code == 404
    assert exp1["artifact_path"] not in artifact_storage.objects


def test_training_failure_on_invalid_target_sets_safe_error() -> None:
    """Invalid task/target combination transitions experiment to failed with safe message."""
    client, headers_a, _, _ = _build_client()
    _, dataset_id = _upload_training_csv(client, headers_a)

    # Request regression on non-numeric string target 'churn'
    resp = client.post(
        f"/api/v1/datasets/{dataset_id}/experiments",
        headers=headers_a,
        json={
            "name": "Bad Target",
            "task_type": "regression",
            "target_column": "churn",
            "models": ["ridge_regression"],
        },
    )
    assert resp.status_code == 202
    exp_id = resp.json()["id"]
    fetched = client.get(f"/api/v1/experiments/{exp_id}", headers=headers_a).json()
    assert fetched["status"] == "failed"
    assert fetched["error_code"] == "INVALID_TARGET"
    assert "non-numeric" in fetched["error_message_safe"].lower()
