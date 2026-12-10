"""Repository layer for user-owned ML experiments backed by Supabase PostgREST."""

from datetime import datetime
from typing import Annotated, Any, Protocol
from uuid import UUID

import httpx
from fastapi import Depends, HTTPException, Request, status

from ml.training.config import TaskType, TrainingConfig
from services.api.app.auth import AuthenticatedUser
from services.api.app.config import Settings, get_settings
from services.api.app.http_client import request_with_retry
from services.api.app.schemas import ExperimentResponse, JobStatus

_EXPERIMENT_SELECT = (
    "id,project_id,dataset_id,preprocessing_config_id,job_id,owner_id,name,"
    "task_type,target_column,status,config_json,metrics_json,best_model_name,"
    "artifact_path,error_code,error_message_safe,created_at,started_at,finished_at"
)


class ExperimentRepository(Protocol):
    """Persistence contract for owner-scoped ML experiments."""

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
        """Persist a queued ML experiment owned by `user`."""

    def get_for_user(
        self, user: AuthenticatedUser, experiment_id: UUID
    ) -> ExperimentResponse | None:
        """Fetch a single experiment owned by `user`, else None."""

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
        """List experiments owned by `user` with optional filters."""

    def list_for_dataset(
        self,
        user: AuthenticatedUser,
        dataset_id: UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ExperimentResponse]:
        """List experiments belonging to `dataset_id` owned by `user`."""

    def list_for_project(
        self,
        user: AuthenticatedUser,
        project_id: UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ExperimentResponse]:
        """List experiments belonging to `project_id` owned by `user`."""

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
        """Update experiment status, metrics, artifact path, or safe error details."""

    def delete(self, user: AuthenticatedUser, experiment_id: UUID) -> bool:
        """Delete an owned experiment; returns True if deleted."""


class SupabaseExperimentRepository:
    """PostgREST repository forwarding the user's JWT so RLS is enforced."""

    def __init__(
        self,
        settings: Settings,
        client: httpx.Client | None = None,
    ) -> None:
        self._settings = settings
        self._client = client

    def _base_url_and_headers(self, user: AuthenticatedUser) -> tuple[str, dict[str, str]]:
        supabase_url = self._settings.supabase_url.strip().rstrip("/")
        anon_key = self._settings.supabase_anon_key.strip()
        if not supabase_url or not anon_key:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Database service is not configured.",
            )
        headers = {
            "apikey": anon_key,
            "Authorization": f"Bearer {user.access_token}",
            "Content-Type": "application/json",
        }
        return f"{supabase_url}/rest/v1", headers

    def _request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        params: dict[str, str] | None = None,
        json: dict[str, Any] | None = None,
    ) -> httpx.Response:
        try:
            response = request_with_retry(
                method,
                url,
                client=self._client,
                headers=headers,
                params=params,
                json=json,
                timeout=20.0,
            )
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Database service unavailable.",
            ) from exc

        if response.status_code in (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not authorized to access this resource.",
            )
        if response.status_code == status.HTTP_409_CONFLICT:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Experiment record conflict.",
            )
        if response.status_code in (
            status.HTTP_400_BAD_REQUEST,
            status.HTTP_422_UNPROCESSABLE_CONTENT,
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Invalid experiment configuration.",
            )
        if response.status_code >= status.HTTP_500_INTERNAL_SERVER_ERROR:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Database service error.",
            )
        return response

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
        """Insert a queued experiment row under RLS."""
        base_url, base_headers = self._base_url_and_headers(user)
        headers = {**base_headers, "Prefer": "return=representation"}
        body: dict[str, Any] = {
            "id": str(experiment_id),
            "project_id": str(project_id),
            "dataset_id": str(dataset_id),
            "preprocessing_config_id": (
                str(preprocessing_config_id) if preprocessing_config_id is not None else None
            ),
            "job_id": str(job_id) if job_id is not None else None,
            "owner_id": str(user.id),
            "name": name,
            "task_type": config.task_type,
            "target_column": config.target_column,
            "status": "queued",
            "config_json": config.model_dump(mode="json"),
        }
        response = self._request("POST", f"{base_url}/experiments", headers=headers, json=body)
        if response.status_code not in (status.HTTP_200_OK, status.HTTP_201_CREATED):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to create experiment record.",
            )
        rows = response.json()
        if not isinstance(rows, list) or not rows:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Unexpected response when creating experiment.",
            )
        return ExperimentResponse.model_validate(rows[0])

    def get_for_user(
        self, user: AuthenticatedUser, experiment_id: UUID
    ) -> ExperimentResponse | None:
        """Fetch an experiment by ID if owned by `user`."""
        base_url, headers = self._base_url_and_headers(user)
        params = {
            "select": _EXPERIMENT_SELECT,
            "id": f"eq.{experiment_id}",
            "owner_id": f"eq.{user.id}",
            "limit": "1",
        }
        response = self._request("GET", f"{base_url}/experiments", headers=headers, params=params)
        if response.status_code != status.HTTP_200_OK:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to fetch experiment.",
            )
        rows = response.json()
        if not isinstance(rows, list) or not rows:
            return None
        return ExperimentResponse.model_validate(rows[0])

    def _list_by_filter(
        self,
        user: AuthenticatedUser,
        filter_key: str,
        filter_value: UUID,
        *,
        limit: int,
        offset: int,
    ) -> list[ExperimentResponse]:
        base_url, headers = self._base_url_and_headers(user)
        params = {
            "select": _EXPERIMENT_SELECT,
            filter_key: f"eq.{filter_value}",
            "owner_id": f"eq.{user.id}",
            "order": "created_at.desc",
            "limit": str(limit),
            "offset": str(offset),
        }
        response = self._request("GET", f"{base_url}/experiments", headers=headers, params=params)
        if response.status_code != status.HTTP_200_OK:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to list experiments.",
            )
        rows = response.json()
        if not isinstance(rows, list):
            return []
        return [ExperimentResponse.model_validate(row) for row in rows]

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
        """List experiments owned by `user` with optional filters."""
        base_url, headers = self._base_url_and_headers(user)
        params: dict[str, str] = {
            "select": _EXPERIMENT_SELECT,
            "owner_id": f"eq.{user.id}",
            "order": "created_at.desc",
            "limit": str(limit),
            "offset": str(offset),
        }
        if project_id is not None:
            params["project_id"] = f"eq.{project_id}"
        if dataset_id is not None:
            params["dataset_id"] = f"eq.{dataset_id}"
        if task_type is not None:
            params["task_type"] = f"eq.{task_type}"
        if status_filter is not None:
            params["status"] = f"eq.{status_filter}"

        response = self._request("GET", f"{base_url}/experiments", headers=headers, params=params)
        if response.status_code != status.HTTP_200_OK:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to list experiments.",
            )
        rows = response.json()
        if not isinstance(rows, list):
            return []
        return [ExperimentResponse.model_validate(row) for row in rows]

    def list_for_dataset(
        self,
        user: AuthenticatedUser,
        dataset_id: UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ExperimentResponse]:
        """List experiments for an owned dataset."""
        return self._list_by_filter(user, "dataset_id", dataset_id, limit=limit, offset=offset)

    def list_for_project(
        self,
        user: AuthenticatedUser,
        project_id: UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ExperimentResponse]:
        """List experiments for an owned project."""
        return self._list_by_filter(user, "project_id", project_id, limit=limit, offset=offset)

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
        """Update experiment execution state/metrics/artifact for an owned row."""
        base_url, base_headers = self._base_url_and_headers(user)
        headers = {**base_headers, "Prefer": "return=representation"}
        patch_body: dict[str, Any] = {}
        if status_value is not None:
            patch_body["status"] = status_value
        if metrics_json is not None:
            patch_body["metrics_json"] = metrics_json
        if best_model_name is not None:
            patch_body["best_model_name"] = best_model_name
        if artifact_path is not None:
            patch_body["artifact_path"] = artifact_path
        if error_code is not None:
            patch_body["error_code"] = error_code
        if error_message_safe is not None:
            patch_body["error_message_safe"] = error_message_safe
        if started_at is not None:
            patch_body["started_at"] = started_at.isoformat()
        if finished_at is not None:
            patch_body["finished_at"] = finished_at.isoformat()

        response = self._request(
            "PATCH",
            f"{base_url}/experiments",
            headers=headers,
            params={"id": f"eq.{experiment_id}", "owner_id": f"eq.{user.id}"},
            json=patch_body,
        )
        if response.status_code != status.HTTP_200_OK:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to update experiment.",
            )
        rows = response.json()
        if not isinstance(rows, list) or not rows:
            return None
        return ExperimentResponse.model_validate(rows[0])

    def delete(self, user: AuthenticatedUser, experiment_id: UUID) -> bool:
        """Delete an owned experiment row."""
        base_url, base_headers = self._base_url_and_headers(user)
        headers = {**base_headers, "Prefer": "return=representation"}
        response = self._request(
            "DELETE",
            f"{base_url}/experiments",
            headers=headers,
            params={"id": f"eq.{experiment_id}", "owner_id": f"eq.{user.id}"},
        )
        if response.status_code != status.HTTP_200_OK:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to delete experiment.",
            )
        rows = response.json()
        return isinstance(rows, list) and len(rows) > 0


def get_experiment_repository(request: Request) -> ExperimentRepository:
    """Resolve the active ExperimentRepository from app state or settings."""
    custom = getattr(request.app.state, "experiment_repository", None)
    if custom is not None:
        return custom  # type: ignore[no-any-return]
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    return SupabaseExperimentRepository(settings=settings)


ExperimentRepo = Annotated[ExperimentRepository, Depends(get_experiment_repository)]
