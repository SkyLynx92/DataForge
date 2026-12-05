"""Repository layer for background analysis jobs backed by Supabase PostgREST."""

from datetime import datetime
from typing import Annotated, Any, Protocol
from uuid import UUID

import httpx
from fastapi import Depends, HTTPException, Request, status

from services.api.app.auth import AuthenticatedUser
from services.api.app.config import Settings, get_settings
from services.api.app.http_client import request_with_retry
from services.api.app.schemas import AnalysisJobResponse, JobStatus, JobType


class StoredAnalysisJob(AnalysisJobResponse):
    """Full job record including computed `result_json`."""

    result_json: dict[str, Any] | None = None


class AnalysisJobRepository(Protocol):
    """Persistence contract for owner-scoped analysis job state and results."""

    def create_job(
        self,
        user: AuthenticatedUser,
        *,
        dataset_id: UUID,
        job_type: JobType,
    ) -> StoredAnalysisJob:
        """Insert a queued analysis job owned by `user`."""

    def get_job(self, user: AuthenticatedUser, job_id: UUID) -> StoredAnalysisJob | None:
        """Fetch a single job if owned by `user`, else None."""

    def list_for_dataset(
        self,
        user: AuthenticatedUser,
        dataset_id: UUID,
        *,
        job_type: JobType | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> list[StoredAnalysisJob]:
        """List recent jobs for `dataset_id` owned by `user`."""

    def get_latest_succeeded(
        self,
        user: AuthenticatedUser,
        dataset_id: UUID,
        job_type: JobType,
    ) -> StoredAnalysisJob | None:
        """Return the latest succeeded job of `job_type` for `dataset_id`."""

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
        """Update job status/progress/result for an owned job."""


_JOB_SELECT = (
    "id,dataset_id,owner_id,job_type,status,progress,error_code,"
    "error_message_safe,result_json,created_at,started_at,finished_at"
)


class SupabaseAnalysisJobRepository:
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
        if response.status_code >= status.HTTP_500_INTERNAL_SERVER_ERROR:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Database service error.",
            )
        return response

    def create_job(
        self,
        user: AuthenticatedUser,
        *,
        dataset_id: UUID,
        job_type: JobType,
    ) -> StoredAnalysisJob:
        """Create a queued job record owned by `user` under RLS."""
        base_url, base_headers = self._base_url_and_headers(user)
        headers = {**base_headers, "Prefer": "return=representation"}
        body = {
            "dataset_id": str(dataset_id),
            "owner_id": str(user.id),
            "job_type": job_type,
            "status": "queued",
            "progress": 0,
        }
        response = self._request("POST", f"{base_url}/analysis_jobs", headers=headers, json=body)
        if response.status_code not in (status.HTTP_200_OK, status.HTTP_201_CREATED):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to create analysis job.",
            )
        rows = response.json()
        if not isinstance(rows, list) or not rows:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Unexpected response when creating analysis job.",
            )
        return StoredAnalysisJob.model_validate(rows[0])

    def get_job(self, user: AuthenticatedUser, job_id: UUID) -> StoredAnalysisJob | None:
        """Fetch an owned job by ID."""
        base_url, headers = self._base_url_and_headers(user)
        params = {
            "select": _JOB_SELECT,
            "id": f"eq.{job_id}",
            "owner_id": f"eq.{user.id}",
            "limit": "1",
        }
        response = self._request("GET", f"{base_url}/analysis_jobs", headers=headers, params=params)
        if response.status_code != status.HTTP_200_OK:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to fetch analysis job.",
            )
        rows = response.json()
        if not isinstance(rows, list) or not rows:
            return None
        return StoredAnalysisJob.model_validate(rows[0])

    def list_for_dataset(
        self,
        user: AuthenticatedUser,
        dataset_id: UUID,
        *,
        job_type: JobType | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> list[StoredAnalysisJob]:
        """List recent analysis jobs for `dataset_id`."""
        base_url, headers = self._base_url_and_headers(user)
        params: dict[str, str] = {
            "select": _JOB_SELECT,
            "dataset_id": f"eq.{dataset_id}",
            "owner_id": f"eq.{user.id}",
            "order": "created_at.desc",
            "limit": str(limit),
            "offset": str(offset),
        }
        if job_type is not None:
            params["job_type"] = f"eq.{job_type}"
        response = self._request("GET", f"{base_url}/analysis_jobs", headers=headers, params=params)
        if response.status_code != status.HTTP_200_OK:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to list analysis jobs.",
            )
        rows = response.json()
        if not isinstance(rows, list):
            return []
        return [StoredAnalysisJob.model_validate(row) for row in rows]

    def get_latest_succeeded(
        self,
        user: AuthenticatedUser,
        dataset_id: UUID,
        job_type: JobType,
    ) -> StoredAnalysisJob | None:
        """Fetch the latest succeeded job of `job_type` for `dataset_id`."""
        base_url, headers = self._base_url_and_headers(user)
        params = {
            "select": _JOB_SELECT,
            "dataset_id": f"eq.{dataset_id}",
            "owner_id": f"eq.{user.id}",
            "job_type": f"eq.{job_type}",
            "status": "eq.succeeded",
            "order": "finished_at.desc.nullslast,created_at.desc",
            "limit": "1",
        }
        response = self._request("GET", f"{base_url}/analysis_jobs", headers=headers, params=params)
        if response.status_code != status.HTTP_200_OK:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to load analysis result.",
            )
        rows = response.json()
        if not isinstance(rows, list) or not rows:
            return None
        return StoredAnalysisJob.model_validate(rows[0])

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
        """Update job state/progress/result for an owned job."""
        base_url, base_headers = self._base_url_and_headers(user)
        headers = {**base_headers, "Prefer": "return=representation"}
        patch_body: dict[str, Any] = {}
        if status_value is not None:
            patch_body["status"] = status_value
        if progress is not None:
            patch_body["progress"] = progress
        if error_code is not None:
            patch_body["error_code"] = error_code
        if error_message_safe is not None:
            patch_body["error_message_safe"] = error_message_safe
        if result_json is not None:
            patch_body["result_json"] = result_json
        if started_at is not None:
            patch_body["started_at"] = started_at.isoformat()
        if finished_at is not None:
            patch_body["finished_at"] = finished_at.isoformat()

        response = self._request(
            "PATCH",
            f"{base_url}/analysis_jobs",
            headers=headers,
            params={"id": f"eq.{job_id}", "owner_id": f"eq.{user.id}"},
            json=patch_body,
        )
        if response.status_code != status.HTTP_200_OK:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to update analysis job.",
            )
        rows = response.json()
        if not isinstance(rows, list) or not rows:
            return None
        return StoredAnalysisJob.model_validate(rows[0])


def get_analysis_job_repository(request: Request) -> AnalysisJobRepository:
    """Resolve the active AnalysisJobRepository from app state or settings."""
    custom = getattr(request.app.state, "analysis_job_repository", None)
    if custom is not None:
        return custom  # type: ignore[no-any-return]
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    return SupabaseAnalysisJobRepository(settings=settings)


AnalysisJobRepo = Annotated[AnalysisJobRepository, Depends(get_analysis_job_repository)]
