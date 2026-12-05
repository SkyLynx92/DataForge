"""Repository layer for user-owned generated reports backed by Supabase PostgREST."""

from typing import Annotated, Any, Protocol
from uuid import UUID

import httpx
from fastapi import Depends, HTTPException, Request, status

from services.api.app.auth import AuthenticatedUser
from services.api.app.config import Settings, get_settings
from services.api.app.http_client import request_with_retry
from services.api.app.schemas import ReportResponse, ReportType

_REPORT_SELECT = (
    "id,project_id,dataset_id,experiment_id,owner_id,title,report_type,"
    "sections_json,storage_path,content_type,file_size_bytes,"
    "include_ai_summary,ai_model,prompt_version,created_at"
)


class ReportRepository(Protocol):
    """Persistence contract for owner-scoped report metadata."""

    def create_report(
        self,
        user: AuthenticatedUser,
        *,
        report_id: UUID,
        project_id: UUID,
        dataset_id: UUID,
        experiment_id: UUID | None,
        title: str,
        report_type: ReportType,
        sections_json: dict[str, Any],
        storage_path: str,
        file_size_bytes: int,
        include_ai_summary: bool,
        ai_model: str | None,
        prompt_version: str | None,
    ) -> ReportResponse:
        """Persist a generated report record owned by `user`."""

    def get_for_user(self, user: AuthenticatedUser, report_id: UUID) -> ReportResponse | None:
        """Fetch a single report owned by `user`, else None."""

    def list_for_user(
        self,
        user: AuthenticatedUser,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ReportResponse]:
        """List all reports owned by `user`."""

    def list_for_project(
        self,
        user: AuthenticatedUser,
        project_id: UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ReportResponse]:
        """List reports belonging to `project_id` owned by `user`."""

    def delete(self, user: AuthenticatedUser, report_id: UUID) -> bool:
        """Delete an owned report record; returns True if deleted."""


class SupabaseReportRepository:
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
                detail="Not authorized to access this report resource.",
            )
        if response.status_code == status.HTTP_409_CONFLICT:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Report record conflict.",
            )
        if response.status_code in (
            status.HTTP_400_BAD_REQUEST,
            status.HTTP_422_UNPROCESSABLE_CONTENT,
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Invalid report payload.",
            )
        if response.status_code >= status.HTTP_500_INTERNAL_SERVER_ERROR:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Database service error.",
            )
        return response

    def create_report(
        self,
        user: AuthenticatedUser,
        *,
        report_id: UUID,
        project_id: UUID,
        dataset_id: UUID,
        experiment_id: UUID | None,
        title: str,
        report_type: ReportType,
        sections_json: dict[str, Any],
        storage_path: str,
        file_size_bytes: int,
        include_ai_summary: bool,
        ai_model: str | None,
        prompt_version: str | None,
    ) -> ReportResponse:
        """Insert a report metadata row under RLS."""
        base_url, base_headers = self._base_url_and_headers(user)
        headers = {**base_headers, "Prefer": "return=representation"}
        body: dict[str, Any] = {
            "id": str(report_id),
            "project_id": str(project_id),
            "dataset_id": str(dataset_id),
            "experiment_id": str(experiment_id) if experiment_id is not None else None,
            "owner_id": str(user.id),
            "title": title,
            "report_type": report_type,
            "sections_json": sections_json,
            "storage_path": storage_path,
            "content_type": "application/pdf",
            "file_size_bytes": file_size_bytes,
            "include_ai_summary": include_ai_summary,
            "ai_model": ai_model,
            "prompt_version": prompt_version,
        }
        response = self._request("POST", f"{base_url}/reports", headers=headers, json=body)
        if response.status_code not in (status.HTTP_200_OK, status.HTTP_201_CREATED):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to create report record.",
            )
        rows = response.json()
        if not isinstance(rows, list) or not rows:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Unexpected response when creating report.",
            )
        return ReportResponse.model_validate(rows[0])

    def get_for_user(self, user: AuthenticatedUser, report_id: UUID) -> ReportResponse | None:
        """Fetch a single report owned by `user`, else None."""
        base_url, headers = self._base_url_and_headers(user)
        params = {
            "select": _REPORT_SELECT,
            "id": f"eq.{report_id}",
            "owner_id": f"eq.{user.id}",
            "limit": "1",
        }
        response = self._request("GET", f"{base_url}/reports", headers=headers, params=params)
        if response.status_code != status.HTTP_200_OK:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to fetch report.",
            )
        rows = response.json()
        if not isinstance(rows, list) or not rows:
            return None
        return ReportResponse.model_validate(rows[0])

    def list_for_user(
        self,
        user: AuthenticatedUser,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ReportResponse]:
        """List all reports owned by `user`."""
        base_url, headers = self._base_url_and_headers(user)
        params = {
            "select": _REPORT_SELECT,
            "owner_id": f"eq.{user.id}",
            "order": "created_at.desc",
            "limit": str(limit),
            "offset": str(offset),
        }
        response = self._request("GET", f"{base_url}/reports", headers=headers, params=params)
        if response.status_code != status.HTTP_200_OK:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to list reports.",
            )
        rows = response.json()
        if not isinstance(rows, list):
            return []
        return [ReportResponse.model_validate(row) for row in rows]

    def list_for_project(
        self,
        user: AuthenticatedUser,
        project_id: UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ReportResponse]:
        """List reports belonging to `project_id` owned by `user`."""
        base_url, headers = self._base_url_and_headers(user)
        params = {
            "select": _REPORT_SELECT,
            "project_id": f"eq.{project_id}",
            "owner_id": f"eq.{user.id}",
            "order": "created_at.desc",
            "limit": str(limit),
            "offset": str(offset),
        }
        response = self._request("GET", f"{base_url}/reports", headers=headers, params=params)
        if response.status_code != status.HTTP_200_OK:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to list project reports.",
            )
        rows = response.json()
        if not isinstance(rows, list):
            return []
        return [ReportResponse.model_validate(row) for row in rows]

    def delete(self, user: AuthenticatedUser, report_id: UUID) -> bool:
        """Delete an owned report record."""
        base_url, base_headers = self._base_url_and_headers(user)
        headers = {**base_headers, "Prefer": "return=representation"}
        response = self._request(
            "DELETE",
            f"{base_url}/reports",
            headers=headers,
            params={"id": f"eq.{report_id}", "owner_id": f"eq.{user.id}"},
        )
        if response.status_code != status.HTTP_200_OK:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to delete report.",
            )
        rows = response.json()
        return isinstance(rows, list) and len(rows) > 0


def get_report_repository(request: Request) -> ReportRepository:
    """Resolve the active ReportRepository from app state or settings."""
    custom = getattr(request.app.state, "report_repository", None)
    if custom is not None:
        return custom  # type: ignore[no-any-return]
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    return SupabaseReportRepository(settings=settings)


ReportRepo = Annotated[ReportRepository, Depends(get_report_repository)]
