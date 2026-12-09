"""Repository layer for user-owned projects backed by Supabase PostgREST."""

from datetime import UTC, datetime
from typing import Annotated, Any, Protocol
from uuid import UUID

import httpx
from fastapi import Depends, HTTPException, Request, status

from services.api.app.auth import AuthenticatedUser
from services.api.app.config import Settings, get_settings
from services.api.app.http_client import request_with_retry
from services.api.app.schemas import (
    ProjectCreateRequest,
    ProjectResponse,
    ProjectUpdateRequest,
)


class ProjectRepository(Protocol):
    """Persistence contract for user-scoped project operations."""

    def create(self, user: AuthenticatedUser, payload: ProjectCreateRequest) -> ProjectResponse:
        """Create a project owned by `user`."""

    def list_for_user(
        self,
        user: AuthenticatedUser,
        *,
        include_archived: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ProjectResponse]:
        """List projects owned by `user`."""

    def get_for_user(self, user: AuthenticatedUser, project_id: UUID) -> ProjectResponse | None:
        """Fetch a single project if owned by `user`, else None."""

    def update_for_user(
        self,
        user: AuthenticatedUser,
        project_id: UUID,
        payload: ProjectUpdateRequest,
    ) -> ProjectResponse | None:
        """Update a project if owned by `user`, else None."""

    def delete_for_user(self, user: AuthenticatedUser, project_id: UUID) -> bool:
        """Delete a project if owned by `user`, returning True when deleted."""


class SupabaseProjectRepository:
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
            response = request_with_retry(
                method,
                url,
                client=self._client,
                headers=headers,
                params=params,
                json=json,
                timeout=10.0,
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
                detail="Resource conflict.",
            )
        if response.status_code in (
            status.HTTP_400_BAD_REQUEST,
            status.HTTP_422_UNPROCESSABLE_CONTENT,
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Invalid request data.",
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

    def _ensure_profile(self, user: AuthenticatedUser) -> None:
        base_url, base_headers = self._base_url_and_headers(user)
        headers = {
            **base_headers,
            "Prefer": "resolution=ignore-duplicates,return=minimal",
        }
        profile_payload: dict[str, Any] = {"id": str(user.id)}
        if user.display_name is not None:
            profile_payload["display_name"] = user.display_name
        response = self._request(
            "POST",
            f"{base_url}/profiles",
            headers=headers,
            params={"on_conflict": "id"},
            json=profile_payload,
        )
        if response.status_code not in (status.HTTP_200_OK, status.HTTP_201_CREATED, 204):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Unable to initialize user profile.",
            )

    def create(self, user: AuthenticatedUser, payload: ProjectCreateRequest) -> ProjectResponse:
        """Create a project owned by `user` under RLS."""
        self._ensure_profile(user)
        base_url, base_headers = self._base_url_and_headers(user)
        headers = {**base_headers, "Prefer": "return=representation"}
        body: dict[str, Any] = {
            "owner_id": str(user.id),
            "name": payload.name,
            "description": payload.description,
        }
        response = self._request(
            "POST",
            f"{base_url}/projects",
            headers=headers,
            json=body,
        )
        if response.status_code not in (status.HTTP_200_OK, status.HTTP_201_CREATED):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to create project.",
            )
        rows = response.json()
        if not isinstance(rows, list) or not rows:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Unexpected response when creating project.",
            )
        return ProjectResponse.model_validate(rows[0])

    def list_for_user(
        self,
        user: AuthenticatedUser,
        *,
        include_archived: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ProjectResponse]:
        """List projects owned by `user` ordered by newest first."""
        base_url, headers = self._base_url_and_headers(user)
        params: dict[str, str] = {
            "select": "id,owner_id,name,description,created_at,updated_at,archived_at",
            "owner_id": f"eq.{user.id}",
            "order": "created_at.desc",
            "limit": str(limit),
            "offset": str(offset),
        }
        if not include_archived:
            params["archived_at"] = "is.null"
        response = self._request("GET", f"{base_url}/projects", headers=headers, params=params)
        if response.status_code != status.HTTP_200_OK:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to fetch projects.",
            )
        rows = response.json()
        if not isinstance(rows, list):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Unexpected response when listing projects.",
            )
        return [ProjectResponse.model_validate(row) for row in rows]

    def get_for_user(self, user: AuthenticatedUser, project_id: UUID) -> ProjectResponse | None:
        """Fetch a single project owned by `user`, or None if absent/unauthorized."""
        base_url, headers = self._base_url_and_headers(user)
        params = {
            "select": "id,owner_id,name,description,created_at,updated_at,archived_at",
            "id": f"eq.{project_id}",
            "owner_id": f"eq.{user.id}",
            "limit": "1",
        }
        response = self._request("GET", f"{base_url}/projects", headers=headers, params=params)
        if response.status_code != status.HTTP_200_OK:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to load project.",
            )
        rows = response.json()
        if not isinstance(rows, list) or not rows:
            return None
        return ProjectResponse.model_validate(rows[0])

    def update_for_user(
        self,
        user: AuthenticatedUser,
        project_id: UUID,
        payload: ProjectUpdateRequest,
    ) -> ProjectResponse | None:
        """Update fields on a project owned by `user`, or None if absent/unauthorized."""
        base_url, base_headers = self._base_url_and_headers(user)
        headers = {**base_headers, "Prefer": "return=representation"}
        patch_body: dict[str, Any] = {}
        if "name" in payload.model_fields_set and payload.name is not None:
            patch_body["name"] = payload.name
        if "description" in payload.model_fields_set:
            patch_body["description"] = payload.description
        if "archived" in payload.model_fields_set:
            patch_body["archived_at"] = datetime.now(UTC).isoformat() if payload.archived else None

        params = {
            "id": f"eq.{project_id}",
            "owner_id": f"eq.{user.id}",
        }
        response = self._request(
            "PATCH",
            f"{base_url}/projects",
            headers=headers,
            params=params,
            json=patch_body,
        )
        if response.status_code != status.HTTP_200_OK:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to update project.",
            )
        rows = response.json()
        if not isinstance(rows, list) or not rows:
            return None
        return ProjectResponse.model_validate(rows[0])

    def delete_for_user(self, user: AuthenticatedUser, project_id: UUID) -> bool:
        """Delete a project owned by `user`, returning True when a row was deleted."""
        base_url, base_headers = self._base_url_and_headers(user)
        headers = {**base_headers, "Prefer": "return=representation"}
        params = {
            "id": f"eq.{project_id}",
            "owner_id": f"eq.{user.id}",
        }
        response = self._request(
            "DELETE",
            f"{base_url}/projects",
            headers=headers,
            params=params,
        )
        if response.status_code == status.HTTP_204_NO_CONTENT:
            return True
        if response.status_code != status.HTTP_200_OK:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to delete project.",
            )
        rows = response.json()
        return isinstance(rows, list) and len(rows) > 0


def get_project_repository(request: Request) -> ProjectRepository:
    """Resolve the active ProjectRepository from app state or settings."""
    custom = getattr(request.app.state, "project_repository", None)
    if custom is not None:
        return custom  # type: ignore[no-any-return]
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    return SupabaseProjectRepository(settings=settings)


ProjectRepo = Annotated[ProjectRepository, Depends(get_project_repository)]
