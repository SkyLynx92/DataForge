"""Repository layer for user-owned datasets backed by Supabase PostgREST."""

from typing import Annotated, Any, Protocol
from uuid import UUID

import httpx
from fastapi import Depends, HTTPException, Request, status

from services.api.app.auth import AuthenticatedUser
from services.api.app.config import Settings, get_settings
from services.api.app.schemas import DatasetResponse, DatasetStatus, SupportedFileType


class DatasetRepository(Protocol):
    """Persistence contract for user-scoped dataset metadata operations."""

    def create(
        self,
        user: AuthenticatedUser,
        *,
        dataset_id: UUID,
        project_id: UUID,
        name: str,
        storage_path: str,
        file_type: SupportedFileType,
        file_size_bytes: int,
        row_count: int,
        column_count: int,
        schema_json: dict[str, Any],
        status_value: DatasetStatus = "ready",
    ) -> DatasetResponse:
        """Persist dataset metadata owned by `user`."""

    def list_for_user(
        self,
        user: AuthenticatedUser,
        *,
        project_id: UUID | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[DatasetResponse]:
        """List datasets owned by `user`, optionally filtered by `project_id`."""

    def get_for_user(self, user: AuthenticatedUser, dataset_id: UUID) -> DatasetResponse | None:
        """Fetch dataset metadata if owned by `user`, else None."""

    def update_schema_for_user(
        self,
        user: AuthenticatedUser,
        dataset_id: UUID,
        schema_json: dict[str, Any],
    ) -> DatasetResponse | None:
        """Persist updated schema overrides for a dataset owned by `user`."""


class SupabaseDatasetRepository:
    """PostgREST repository that forwards the user's JWT so RLS is enforced."""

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
            if self._client is not None:
                response = self._client.request(
                    method, url, headers=headers, params=params, json=json
                )
            else:
                with httpx.Client(timeout=15.0) as client:
                    response = client.request(
                        method, url, headers=headers, params=params, json=json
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
                detail="Dataset conflict.",
            )
        if response.status_code in (
            status.HTTP_400_BAD_REQUEST,
            status.HTTP_422_UNPROCESSABLE_CONTENT,
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Invalid dataset metadata.",
            )
        if 400 <= response.status_code < 500:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Request rejected by database service.",
            )
        if response.status_code >= status.HTTP_500_INTERNAL_SERVER_ERROR:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Database service error.",
            )
        return response

    def create(
        self,
        user: AuthenticatedUser,
        *,
        dataset_id: UUID,
        project_id: UUID,
        name: str,
        storage_path: str,
        file_type: SupportedFileType,
        file_size_bytes: int,
        row_count: int,
        column_count: int,
        schema_json: dict[str, Any],
        status_value: DatasetStatus = "ready",
    ) -> DatasetResponse:
        """Insert a dataset metadata record owned by `user` under RLS."""
        base_url, base_headers = self._base_url_and_headers(user)
        headers = {**base_headers, "Prefer": "return=representation"}
        body: dict[str, Any] = {
            "id": str(dataset_id),
            "project_id": str(project_id),
            "owner_id": str(user.id),
            "name": name,
            "storage_path": storage_path,
            "file_type": file_type,
            "file_size_bytes": file_size_bytes,
            "row_count": row_count,
            "column_count": column_count,
            "schema_json": schema_json,
            "status": status_value,
        }
        response = self._request("POST", f"{base_url}/datasets", headers=headers, json=body)
        if response.status_code not in (status.HTTP_200_OK, status.HTTP_201_CREATED):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to create dataset metadata.",
            )
        rows = response.json()
        if not isinstance(rows, list) or not rows:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Unexpected response when creating dataset.",
            )
        return DatasetResponse.model_validate(rows[0])

    def list_for_user(
        self,
        user: AuthenticatedUser,
        *,
        project_id: UUID | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[DatasetResponse]:
        """List datasets owned by `user`, ordered newest first."""
        base_url, headers = self._base_url_and_headers(user)
        params: dict[str, str] = {
            "select": (
                "id,project_id,owner_id,name,storage_path,file_type,"
                "file_size_bytes,row_count,column_count,schema_json,status,created_at"
            ),
            "owner_id": f"eq.{user.id}",
            "order": "created_at.desc",
            "limit": str(limit),
            "offset": str(offset),
        }
        if project_id is not None:
            params["project_id"] = f"eq.{project_id}"

        response = self._request("GET", f"{base_url}/datasets", headers=headers, params=params)
        if response.status_code != status.HTTP_200_OK:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to fetch datasets.",
            )
        rows = response.json()
        if not isinstance(rows, list):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Unexpected response when listing datasets.",
            )
        return [DatasetResponse.model_validate(row) for row in rows]

    def get_for_user(self, user: AuthenticatedUser, dataset_id: UUID) -> DatasetResponse | None:
        """Fetch a single dataset owned by `user`, or None if missing/unauthorized."""
        base_url, headers = self._base_url_and_headers(user)
        params = {
            "select": (
                "id,project_id,owner_id,name,storage_path,file_type,"
                "file_size_bytes,row_count,column_count,schema_json,status,created_at"
            ),
            "id": f"eq.{dataset_id}",
            "owner_id": f"eq.{user.id}",
            "limit": "1",
        }
        response = self._request("GET", f"{base_url}/datasets", headers=headers, params=params)
        if response.status_code != status.HTTP_200_OK:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to load dataset.",
            )
        rows = response.json()
        if not isinstance(rows, list) or not rows:
            return None
        return DatasetResponse.model_validate(rows[0])

    def update_schema_for_user(
        self,
        user: AuthenticatedUser,
        dataset_id: UUID,
        schema_json: dict[str, Any],
    ) -> DatasetResponse | None:
        """Update `schema_json` on a dataset owned by `user`."""
        base_url, base_headers = self._base_url_and_headers(user)
        headers = {**base_headers, "Prefer": "return=representation"}
        params = {
            "id": f"eq.{dataset_id}",
            "owner_id": f"eq.{user.id}",
        }
        response = self._request(
            "PATCH",
            f"{base_url}/datasets",
            headers=headers,
            params=params,
            json={"schema_json": schema_json},
        )
        if response.status_code != status.HTTP_200_OK:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to update dataset schema.",
            )
        rows = response.json()
        if not isinstance(rows, list) or not rows:
            return None
        return DatasetResponse.model_validate(rows[0])


def get_dataset_repository(request: Request) -> DatasetRepository:
    """Resolve the active DatasetRepository from app state or settings."""
    custom = getattr(request.app.state, "dataset_repository", None)
    if custom is not None:
        return custom  # type: ignore[no-any-return]
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    return SupabaseDatasetRepository(settings=settings)


DatasetRepo = Annotated[DatasetRepository, Depends(get_dataset_repository)]
