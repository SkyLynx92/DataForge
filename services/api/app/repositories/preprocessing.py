"""Repository layer for dataset-scoped preprocessing configurations under RLS."""

from datetime import UTC, datetime
from typing import Annotated, Any, Protocol
from uuid import UUID

import httpx
from fastapi import Depends, HTTPException, Request, status

from ml.preprocessing.config import PreprocessingConfig
from services.api.app.auth import AuthenticatedUser
from services.api.app.config import Settings, get_settings
from services.api.app.http_client import request_with_retry
from services.api.app.schemas import PreprocessingConfigResponse

_PREPROCESSING_SELECT = (
    "id,dataset_id,owner_id,name,version,config_json,summary_json,is_default,created_at,updated_at"
)


class PreprocessingConfigRepository(Protocol):
    """Persistence contract for owner-scoped preprocessing pipeline configurations."""

    def create(
        self,
        user: AuthenticatedUser,
        *,
        dataset_id: UUID,
        name: str,
        config: PreprocessingConfig,
        summary_json: dict[str, Any] | None = None,
        is_default: bool = False,
    ) -> PreprocessingConfigResponse:
        """Persist a new preprocessing configuration owned by `user`."""

    def list_for_dataset(
        self,
        user: AuthenticatedUser,
        dataset_id: UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[PreprocessingConfigResponse]:
        """List saved configurations for an owned `dataset_id`."""

    def get_for_user(
        self,
        user: AuthenticatedUser,
        config_id: UUID,
    ) -> PreprocessingConfigResponse | None:
        """Fetch a single saved configuration if owned by `user`, else None."""

    def update(
        self,
        user: AuthenticatedUser,
        config_id: UUID,
        *,
        name: str | None = None,
        config: PreprocessingConfig | None = None,
        summary_json: dict[str, Any] | None = None,
        is_default: bool | None = None,
    ) -> PreprocessingConfigResponse | None:
        """Update an owned preprocessing configuration."""

    def delete(self, user: AuthenticatedUser, config_id: UUID) -> bool:
        """Delete an owned preprocessing configuration; returns True if deleted."""


class SupabasePreprocessingConfigRepository:
    """PostgREST repository forwarding the user's JWT so RLS is always enforced."""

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
                timeout=15.0,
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
                detail="Preprocessing configuration conflict.",
            )
        if response.status_code in (
            status.HTTP_400_BAD_REQUEST,
            status.HTTP_422_UNPROCESSABLE_CONTENT,
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Invalid preprocessing configuration data.",
            )
        if response.status_code >= status.HTTP_500_INTERNAL_SERVER_ERROR:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Database service error.",
            )
        return response

    def _next_version(self, user: AuthenticatedUser, dataset_id: UUID) -> int:
        base_url, headers = self._base_url_and_headers(user)
        response = self._request(
            "GET",
            f"{base_url}/preprocessing_configs",
            headers=headers,
            params={
                "select": "version",
                "dataset_id": f"eq.{dataset_id}",
                "owner_id": f"eq.{user.id}",
                "order": "version.desc",
                "limit": "1",
            },
        )
        if response.status_code != status.HTTP_200_OK:
            return 1
        rows = response.json()
        if isinstance(rows, list) and rows:
            current = rows[0].get("version")
            if isinstance(current, int) and current >= 1:
                return current + 1
        return 1

    def _clear_defaults(self, user: AuthenticatedUser, dataset_id: UUID) -> None:
        base_url, headers = self._base_url_and_headers(user)
        self._request(
            "PATCH",
            f"{base_url}/preprocessing_configs",
            headers=headers,
            params={
                "dataset_id": f"eq.{dataset_id}",
                "owner_id": f"eq.{user.id}",
                "is_default": "eq.true",
            },
            json={
                "is_default": False,
                "updated_at": datetime.now(UTC).isoformat(),
            },
        )

    def create(
        self,
        user: AuthenticatedUser,
        *,
        dataset_id: UUID,
        name: str,
        config: PreprocessingConfig,
        summary_json: dict[str, Any] | None = None,
        is_default: bool = False,
    ) -> PreprocessingConfigResponse:
        """Create a preprocessing configuration under user RLS."""
        next_version = self._next_version(user, dataset_id)
        if is_default:
            self._clear_defaults(user, dataset_id)

        base_url, base_headers = self._base_url_and_headers(user)
        headers = {**base_headers, "Prefer": "return=representation"}
        body: dict[str, Any] = {
            "dataset_id": str(dataset_id),
            "owner_id": str(user.id),
            "name": name,
            "version": next_version,
            "config_json": config.model_dump(mode="json"),
            "summary_json": summary_json,
            "is_default": is_default,
        }
        response = self._request(
            "POST",
            f"{base_url}/preprocessing_configs",
            headers=headers,
            json=body,
        )
        if response.status_code not in (status.HTTP_200_OK, status.HTTP_201_CREATED):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to persist preprocessing configuration.",
            )
        rows = response.json()
        if not isinstance(rows, list) or not rows:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Unexpected response when saving preprocessing configuration.",
            )
        return PreprocessingConfigResponse.model_validate(rows[0])

    def list_for_dataset(
        self,
        user: AuthenticatedUser,
        dataset_id: UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[PreprocessingConfigResponse]:
        """List saved preprocessing configurations for an owned dataset."""
        base_url, headers = self._base_url_and_headers(user)
        params = {
            "select": _PREPROCESSING_SELECT,
            "dataset_id": f"eq.{dataset_id}",
            "owner_id": f"eq.{user.id}",
            "order": "is_default.desc,created_at.desc",
            "limit": str(limit),
            "offset": str(offset),
        }
        response = self._request(
            "GET",
            f"{base_url}/preprocessing_configs",
            headers=headers,
            params=params,
        )
        if response.status_code != status.HTTP_200_OK:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to list preprocessing configurations.",
            )
        rows = response.json()
        if not isinstance(rows, list):
            return []
        return [PreprocessingConfigResponse.model_validate(row) for row in rows]

    def get_for_user(
        self,
        user: AuthenticatedUser,
        config_id: UUID,
    ) -> PreprocessingConfigResponse | None:
        """Fetch an owned preprocessing configuration by ID."""
        base_url, headers = self._base_url_and_headers(user)
        params = {
            "select": _PREPROCESSING_SELECT,
            "id": f"eq.{config_id}",
            "owner_id": f"eq.{user.id}",
            "limit": "1",
        }
        response = self._request(
            "GET",
            f"{base_url}/preprocessing_configs",
            headers=headers,
            params=params,
        )
        if response.status_code != status.HTTP_200_OK:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to fetch preprocessing configuration.",
            )
        rows = response.json()
        if not isinstance(rows, list) or not rows:
            return None
        return PreprocessingConfigResponse.model_validate(rows[0])

    def update(
        self,
        user: AuthenticatedUser,
        config_id: UUID,
        *,
        name: str | None = None,
        config: PreprocessingConfig | None = None,
        summary_json: dict[str, Any] | None = None,
        is_default: bool | None = None,
    ) -> PreprocessingConfigResponse | None:
        """Update an owned preprocessing configuration under RLS."""
        existing = self.get_for_user(user, config_id)
        if existing is None:
            return None

        if is_default is True:
            self._clear_defaults(user, existing.dataset_id)

        patch_body: dict[str, Any] = {"updated_at": datetime.now(UTC).isoformat()}
        if name is not None:
            patch_body["name"] = name
        if config is not None:
            patch_body["config_json"] = config.model_dump(mode="json")
        if summary_json is not None:
            patch_body["summary_json"] = summary_json
        if is_default is not None:
            patch_body["is_default"] = is_default

        base_url, base_headers = self._base_url_and_headers(user)
        headers = {**base_headers, "Prefer": "return=representation"}
        response = self._request(
            "PATCH",
            f"{base_url}/preprocessing_configs",
            headers=headers,
            params={"id": f"eq.{config_id}", "owner_id": f"eq.{user.id}"},
            json=patch_body,
        )
        if response.status_code != status.HTTP_200_OK:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to update preprocessing configuration.",
            )
        rows = response.json()
        if not isinstance(rows, list) or not rows:
            return None
        return PreprocessingConfigResponse.model_validate(rows[0])

    def delete(self, user: AuthenticatedUser, config_id: UUID) -> bool:
        """Delete an owned preprocessing configuration."""
        base_url, base_headers = self._base_url_and_headers(user)
        headers = {**base_headers, "Prefer": "return=representation"}
        response = self._request(
            "DELETE",
            f"{base_url}/preprocessing_configs",
            headers=headers,
            params={"id": f"eq.{config_id}", "owner_id": f"eq.{user.id}"},
        )
        if response.status_code != status.HTTP_200_OK:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to delete preprocessing configuration.",
            )
        rows = response.json()
        return isinstance(rows, list) and len(rows) > 0


def get_preprocessing_config_repository(request: Request) -> PreprocessingConfigRepository:
    """Resolve the active PreprocessingConfigRepository from app state or settings."""
    custom = getattr(request.app.state, "preprocessing_config_repository", None)
    if custom is not None:
        return custom  # type: ignore[no-any-return]
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    return SupabasePreprocessingConfigRepository(settings=settings)


PreprocessingConfigRepo = Annotated[
    PreprocessingConfigRepository,
    Depends(get_preprocessing_config_repository),
]
