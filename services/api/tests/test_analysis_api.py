"""API and worker tests for Milestone 3 async profiling, EDA, and owner isolation."""

import threading
import time
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from services.api.app.auth import AuthenticatedUser
from services.api.app.config import Settings
from services.api.app.main import create_app
from services.api.app.repositories.jobs import StoredAnalysisJob
from services.api.app.schemas import JobStatus, JobType
from services.api.tests.test_datasets_api import (
    InMemoryDatasetRepository,
    InMemoryDatasetStorage,
    InMemoryProjectRepository,
    StubTokenVerifier,
)
from services.worker.jobs import BackgroundThreadJobRunner, InlineJobRunner


class InMemoryAnalysisJobRepository:
    """Thread-safe owner-scoped in-memory job store mirroring PostgreSQL RLS."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._rows: dict[UUID, StoredAnalysisJob] = {}

    def create_job(
        self,
        user: AuthenticatedUser,
        *,
        dataset_id: UUID,
        job_type: JobType,
    ) -> StoredAnalysisJob:
        with self._lock:
            job = StoredAnalysisJob(
                id=uuid4(),
                dataset_id=dataset_id,
                owner_id=user.id,
                job_type=job_type,
                status="queued",
                progress=0,
                result_json=None,
                created_at=datetime.now(UTC),
            )
            self._rows[job.id] = job
            return job

    def get_job(self, user: AuthenticatedUser, job_id: UUID) -> StoredAnalysisJob | None:
        with self._lock:
            job = self._rows.get(job_id)
            if job is None or job.owner_id != user.id:
                return None
            return job

    def list_for_dataset(
        self,
        user: AuthenticatedUser,
        dataset_id: UUID,
        *,
        job_type: JobType | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> list[StoredAnalysisJob]:
        with self._lock:
            items = [
                job
                for job in self._rows.values()
                if job.owner_id == user.id
                and job.dataset_id == dataset_id
                and (job_type is None or job.job_type == job_type)
            ]
            items.sort(key=lambda job: job.created_at, reverse=True)
            return items[offset : offset + limit]

    def get_latest_succeeded(
        self,
        user: AuthenticatedUser,
        dataset_id: UUID,
        job_type: JobType,
    ) -> StoredAnalysisJob | None:
        with self._lock:
            candidates = [
                job
                for job in self._rows.values()
                if job.owner_id == user.id
                and job.dataset_id == dataset_id
                and job.job_type == job_type
                and job.status == "succeeded"
            ]
            if not candidates:
                return None
            candidates.sort(key=lambda j: j.finished_at or j.created_at, reverse=True)
            return candidates[0]

    def update_job(
        self,
        user: AuthenticatedUser,
        job_id: UUID,
        *,
        status_value: JobStatus | None = None,
        progress: int | None = None,
        error_code: str | None = None,
        error_message_safe: str | None = None,
        result_json: dict[str, Any] | None = None,
        started_at: datetime | None = None,
        finished_at: datetime | None = None,
    ) -> StoredAnalysisJob | None:
        with self._lock:
            existing = self._rows.get(job_id)
            if existing is None or existing.owner_id != user.id:
                return None
            updates: dict[str, Any] = {}
            if status_value is not None:
                updates["status"] = status_value
            if progress is not None:
                updates["progress"] = progress
            if error_code is not None:
                updates["error_code"] = error_code
            if error_message_safe is not None:
                updates["error_message_safe"] = error_message_safe
            if result_json is not None:
                updates["result_json"] = result_json
            if started_at is not None:
                updates["started_at"] = started_at
            if finished_at is not None:
                updates["finished_at"] = finished_at
            updated = existing.model_copy(update=updates)
            self._rows[job_id] = updated
            return updated


def _make_client(*, use_async_worker: bool = False) -> tuple[TestClient, InMemoryDatasetStorage]:
    app = create_app(Settings(_env_file=None, app_env="test"))
    storage = InMemoryDatasetStorage()
    app.state.token_verifier = StubTokenVerifier()
    app.state.project_repository = InMemoryProjectRepository()
    app.state.dataset_repository = InMemoryDatasetRepository()
    app.state.dataset_storage = storage
    app.state.analysis_job_repository = InMemoryAnalysisJobRepository()
    app.state.job_runner = BackgroundThreadJobRunner() if use_async_worker else InlineJobRunner()
    return TestClient(app), storage


def _upload_sample_csv(client: TestClient, headers: dict[str, str]) -> str:
    project_id = client.post(
        "/api/v1/projects",
        headers=headers,
        json={"name": "Analytics Project"},
    ).json()["id"]
    csv_bytes = b"x,y,segment\n1,2.0,north\n2,4.0,north\n3,6.0,south\n4,8.0,east\n5,,west\n"
    dataset = client.post(
        f"/api/v1/projects/{project_id}/datasets",
        headers=headers,
        files={"file": ("sample.csv", csv_bytes, "text/csv")},
    ).json()
    return str(dataset["id"])


def test_profile_and_eda_async_jobs_and_results() -> None:
    """Async BackgroundThreadJobRunner computes profile & EDA and exposes job progress."""
    client, _storage = _make_client(use_async_worker=True)
    headers = {"Authorization": "Bearer token-user-a"}
    dataset_id = _upload_sample_csv(client, headers)

    # Before running jobs, profile and EDA return 404
    assert client.get(f"/api/v1/datasets/{dataset_id}/profile", headers=headers).status_code == 404
    assert client.get(f"/api/v1/datasets/{dataset_id}/eda", headers=headers).status_code == 404

    prof_start = client.post(
        f"/api/v1/datasets/{dataset_id}/profile",
        headers=headers,
        json={"iqr_multiplier": 1.5},
    )
    assert prof_start.status_code == 202
    prof_job_id = prof_start.json()["id"]

    final_prof_job = None
    for _ in range(50):
        poll = client.get(f"/api/v1/jobs/{prof_job_id}", headers=headers)
        assert poll.status_code == 200
        if poll.json()["status"] == "succeeded":
            final_prof_job = poll.json()
            break
        time.sleep(0.05)

    assert final_prof_job is not None
    assert final_prof_job["progress"] == 100

    prof_res = client.get(f"/api/v1/datasets/{dataset_id}/profile", headers=headers)
    assert prof_res.status_code == 200
    assert prof_res.json()["profile"]["summary"]["row_count"] == 5

    eda_start = client.post(
        f"/api/v1/datasets/{dataset_id}/eda",
        headers=headers,
        json={"selected_x": "x", "selected_y": "y"},
    )
    assert eda_start.status_code == 202
    eda_job_id = eda_start.json()["id"]

    final_eda_job = None
    for _ in range(50):
        poll = client.get(f"/api/v1/jobs/{eda_job_id}", headers=headers)
        if poll.json()["status"] == "succeeded":
            final_eda_job = poll.json()
            break
        time.sleep(0.05)

    assert final_eda_job is not None
    eda_res = client.get(f"/api/v1/datasets/{dataset_id}/eda", headers=headers)
    assert eda_res.status_code == 200
    assert eda_res.json()["eda"]["correlation_matrix"] is not None
    assert eda_res.json()["eda"]["scatter_plots"][0]["x_column"] == "x"

    jobs_list = client.get(f"/api/v1/datasets/{dataset_id}/jobs", headers=headers)
    assert jobs_list.status_code == 200
    assert jobs_list.json()["count"] == 2


def test_failed_job_exposes_safe_error_without_stack_trace() -> None:
    """Missing/corrupted storage object fails job safely without leaking stack traces."""
    client, storage = _make_client(use_async_worker=False)
    headers = {"Authorization": "Bearer token-user-a"}
    dataset_id = _upload_sample_csv(client, headers)

    # Remove stored file to force a worker failure
    storage.objects.clear()

    start_resp = client.post(f"/api/v1/datasets/{dataset_id}/profile", headers=headers)
    assert start_resp.status_code == 202
    job_id = start_resp.json()["id"]

    job = client.get(f"/api/v1/jobs/{job_id}", headers=headers).json()
    assert job["status"] == "failed"
    assert job["error_code"] == "HTTP_404"
    assert job["error_message_safe"]
    assert "Traceback" not in job["error_message_safe"]


def test_analysis_endpoints_enforce_auth_and_owner_isolation() -> None:
    """Unauthenticated callers get 401 and User B cannot access User A's profile/EDA/jobs."""
    client, _storage = _make_client(use_async_worker=False)
    headers_a = {"Authorization": "Bearer token-user-a"}
    headers_b = {"Authorization": "Bearer token-user-b"}

    assert client.post(f"/api/v1/datasets/{uuid4()}/profile").status_code == 401
    assert client.get(f"/api/v1/datasets/{uuid4()}/profile").status_code == 401
    assert client.post(f"/api/v1/datasets/{uuid4()}/eda").status_code == 401
    assert client.get(f"/api/v1/datasets/{uuid4()}/eda").status_code == 401
    assert client.get(f"/api/v1/jobs/{uuid4()}").status_code == 401

    dataset_id = _upload_sample_csv(client, headers_a)
    job_id = client.post(f"/api/v1/datasets/{dataset_id}/profile", headers=headers_a).json()["id"]

    assert (
        client.post(f"/api/v1/datasets/{dataset_id}/profile", headers=headers_b).status_code == 404
    )
    assert (
        client.get(f"/api/v1/datasets/{dataset_id}/profile", headers=headers_b).status_code == 404
    )
    assert client.post(f"/api/v1/datasets/{dataset_id}/eda", headers=headers_b).status_code == 404
    assert client.get(f"/api/v1/datasets/{dataset_id}/eda", headers=headers_b).status_code == 404
    assert client.get(f"/api/v1/datasets/{dataset_id}/jobs", headers=headers_b).status_code == 404
    assert client.get(f"/api/v1/jobs/{job_id}", headers=headers_b).status_code == 404
