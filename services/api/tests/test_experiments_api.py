"""API tests for Milestone 5 ML training, evaluation, comparison, and isolation."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi.testclient import TestClient

from ml.training.config import TaskType, TrainingConfig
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

    def list_for_user(
        self,
        user: AuthenticatedUser,
        *,
        project_id: UUID | None = None,
        dataset_id: UUID | None = None,
        task_type: TaskType | None = None,
        status_filter: JobStatus | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ExperimentResponse]:
        items = [e for e in self._rows.values() if e.owner_id == user.id]
        if project_id is not None:
            items = [e for e in items if e.project_id == project_id]
        if dataset_id is not None:
            items = [e for e in items if e.dataset_id == dataset_id]
        if task_type is not None:
            items = [e for e in items if e.task_type == task_type]
        if status_filter is not None:
            items = [e for e in items if e.status == status_filter]
        items.sort(key=lambda e: e.created_at, reverse=True)
        return items[offset : offset + limit]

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


def test_list_experiments_across_projects_filters_pagination_and_isolation() -> None:
    """GET /api/v1/experiments returns owner-scoped experiments with filters and pagination."""
    client, headers_a, headers_b, _ = _build_client()

    # Unauthenticated request rejected
    assert client.get("/api/v1/experiments").status_code == 401

    proj_a1_id, ds_a1_id = _upload_training_csv(client, headers_a)
    proj_a2_id, ds_a2_id = _upload_training_csv(client, headers_a)
    _proj_b_id, ds_b_id = _upload_training_csv(client, headers_b)

    # Create experiments for User A across two projects (classification, regression, failed)
    exp_cls_resp = client.post(
        f"/api/v1/datasets/{ds_a1_id}/experiments",
        headers=headers_a,
        json={
            "name": "A1 Churn Classification",
            "task_type": "classification",
            "target_column": "churn",
            "models": ["logistic_regression"],
        },
    )
    assert exp_cls_resp.status_code == 202
    exp_cls_id = exp_cls_resp.json()["id"]

    exp_reg_resp = client.post(
        f"/api/v1/datasets/{ds_a2_id}/experiments",
        headers=headers_a,
        json={
            "name": "A2 Score Regression",
            "task_type": "regression",
            "target_column": "score",
            "models": ["ridge_regression"],
        },
    )
    assert exp_reg_resp.status_code == 202
    exp_reg_id = exp_reg_resp.json()["id"]

    exp_fail_resp = client.post(
        f"/api/v1/datasets/{ds_a2_id}/experiments",
        headers=headers_a,
        json={
            "name": "A2 Failed Run",
            "task_type": "regression",
            "target_column": "churn",
            "models": ["ridge_regression"],
        },
    )
    assert exp_fail_resp.status_code == 202
    exp_fail_id = exp_fail_resp.json()["id"]

    # Create experiment for User B to confirm strict owner isolation
    exp_b_resp = client.post(
        f"/api/v1/datasets/{ds_b_id}/experiments",
        headers=headers_b,
        json={
            "name": "B1 Private Run",
            "task_type": "classification",
            "target_column": "churn",
            "models": ["logistic_regression"],
        },
    )
    assert exp_b_resp.status_code == 202
    exp_b_id = exp_b_resp.json()["id"]

    # Cross-project listing for User A returns only A's 3 experiments (newest first)
    all_a = client.get("/api/v1/experiments", headers=headers_a)
    assert all_a.status_code == 200
    all_a_body = all_a.json()
    assert all_a_body["count"] == 3
    assert {item["id"] for item in all_a_body["items"]} == {exp_cls_id, exp_reg_id, exp_fail_id}
    assert exp_b_id not in {item["id"] for item in all_a_body["items"]}

    # User B only sees User B's experiment
    all_b = client.get("/api/v1/experiments", headers=headers_b)
    assert all_b.status_code == 200
    assert [item["id"] for item in all_b.json()["items"]] == [exp_b_id]

    # Filter by project_id
    by_proj = client.get(f"/api/v1/experiments?project_id={proj_a1_id}", headers=headers_a)
    assert by_proj.status_code == 200
    assert [item["id"] for item in by_proj.json()["items"]] == [exp_cls_id]

    # Filter by dataset_id + status
    by_ds_status = client.get(
        f"/api/v1/experiments?dataset_id={ds_a2_id}&status=failed",
        headers=headers_a,
    )
    assert by_ds_status.status_code == 200
    assert [item["id"] for item in by_ds_status.json()["items"]] == [exp_fail_id]

    # Filter by task_type + status
    by_task_status = client.get(
        "/api/v1/experiments?task_type=regression&status=succeeded",
        headers=headers_a,
    )
    assert by_task_status.status_code == 200
    assert [item["id"] for item in by_task_status.json()["items"]] == [exp_reg_id]

    # Pagination limit/offset across User A's 3 experiments
    page_1 = client.get("/api/v1/experiments?limit=2&offset=0", headers=headers_a)
    page_2 = client.get("/api/v1/experiments?limit=2&offset=2", headers=headers_a)
    assert page_1.status_code == 200 and page_2.status_code == 200
    ids_1 = [item["id"] for item in page_1.json()["items"]]
    ids_2 = [item["id"] for item in page_2.json()["items"]]
    assert len(ids_1) == 2
    assert len(ids_2) == 1
    assert set(ids_1 + ids_2) == {exp_cls_id, exp_reg_id, exp_fail_id}
