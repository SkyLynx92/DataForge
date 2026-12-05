"""Private Supabase object storage client forwarding user JWTs."""

from typing import Annotated, Protocol
from urllib.parse import quote

import httpx
from fastapi import Depends, HTTPException, Request, status

from services.api.app.auth import AuthenticatedUser
from services.api.app.config import Settings, get_settings
from services.api.app.http_client import request_with_retry


class DatasetObjectStorage(Protocol):
    """Storage contract for immutable dataset files."""

    def upload_bytes(
        self,
        user: AuthenticatedUser,
        storage_path: str,
        content: bytes,
        content_type: str,
    ) -> None:
        """Store original dataset bytes privately without overwriting existing files."""

    def download_bytes(self, user: AuthenticatedUser, storage_path: str) -> bytes:
        """Download original dataset bytes as `user`."""

    def delete_object(self, user: AuthenticatedUser, storage_path: str) -> None:
        """Remove an object when rolling back a failed upload."""


class SupabaseDatasetObjectStorage:
    """Supabase Storage REST adapter enforcing RLS via caller Bearer JWT."""

    def __init__(
        self,
        settings: Settings,
        client: httpx.Client | None = None,
    ) -> None:
        self._settings = settings
        self._client = client

    def _object_url(self, storage_path: str) -> tuple[str, str]:
        supabase_url = self._settings.supabase_url.strip().rstrip("/")
        anon_key = self._settings.supabase_anon_key.strip()
        bucket = self._settings.dataset_bucket.strip()
        if not supabase_url or not anon_key or not bucket:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Object storage service is not configured.",
            )
        encoded_path = quote(storage_path.lstrip("/"), safe="/")
        return f"{supabase_url}/storage/v1/object/{quote(bucket)}/{encoded_path}", anon_key

    def _request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        content: bytes | None = None,
    ) -> httpx.Response:
        try:
            response = request_with_retry(
                method,
                url,
                client=self._client,
                headers=headers,
                content=content,
                timeout=30.0,
            )
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Object storage service unavailable.",
            ) from exc

        if response.status_code in (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not authorized to access dataset storage.",
            )
        if response.status_code == status.HTTP_404_NOT_FOUND:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Dataset file not found in storage.",
            )
        if response.status_code == status.HTTP_409_CONFLICT:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Dataset object already exists in storage.",
            )
        if response.status_code >= status.HTTP_500_INTERNAL_SERVER_ERROR:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Object storage service error.",
            )
        return response

    def upload_bytes(
        self,
        user: AuthenticatedUser,
        storage_path: str,
        content: bytes,
        content_type: str,
    ) -> None:
        """Upload raw dataset bytes with `x-upsert: false` to keep originals immutable."""
        url, anon_key = self._object_url(storage_path)
        headers = {
            "apikey": anon_key,
            "Authorization": f"Bearer {user.access_token}",
            "Content-Type": content_type,
            "x-upsert": "false",
        }
        response = self._request("POST", url, headers=headers, content=content)
        if response.status_code not in (status.HTTP_200_OK, status.HTTP_201_CREATED):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to store dataset file.",
            )

    def download_bytes(self, user: AuthenticatedUser, storage_path: str) -> bytes:
        """Download stored dataset bytes using the authenticated user's JWT."""
        url, anon_key = self._object_url(storage_path)
        headers = {
            "apikey": anon_key,
            "Authorization": f"Bearer {user.access_token}",
        }
        response = self._request("GET", url, headers=headers)
        if response.status_code != status.HTTP_200_OK:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to retrieve dataset file.",
            )
        return response.content

    def delete_object(self, user: AuthenticatedUser, storage_path: str) -> None:
        """Delete an uploaded object using the owner's JWT."""
        url, anon_key = self._object_url(storage_path)
        headers = {
            "apikey": anon_key,
            "Authorization": f"Bearer {user.access_token}",
        }
        self._request("DELETE", url, headers=headers)


def get_dataset_storage(request: Request) -> DatasetObjectStorage:
    """Resolve the active DatasetObjectStorage from app state or settings."""
    custom = getattr(request.app.state, "dataset_storage", None)
    if custom is not None:
        return custom  # type: ignore[no-any-return]
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    return SupabaseDatasetObjectStorage(settings=settings)


DatasetStorageDep = Annotated[DatasetObjectStorage, Depends(get_dataset_storage)]


ArtifactObjectStorage = DatasetObjectStorage


class SupabaseArtifactObjectStorage(SupabaseDatasetObjectStorage):
    """Supabase Storage adapter for private ML model artifacts under owner RLS."""

    def _object_url(self, storage_path: str) -> tuple[str, str]:
        supabase_url = self._settings.supabase_url.strip().rstrip("/")
        anon_key = self._settings.supabase_anon_key.strip()
        bucket = self._settings.artifact_bucket.strip()
        if not supabase_url or not anon_key or not bucket:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Artifact storage service is not configured.",
            )
        encoded_path = quote(storage_path.lstrip("/"), safe="/")
        return f"{supabase_url}/storage/v1/object/{quote(bucket)}/{encoded_path}", anon_key


def get_artifact_storage(request: Request) -> ArtifactObjectStorage:
    """Resolve the active ArtifactObjectStorage from app state or settings."""
    custom = getattr(request.app.state, "artifact_storage", None)
    if custom is not None:
        return custom  # type: ignore[no-any-return]
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    return SupabaseArtifactObjectStorage(settings=settings)


ArtifactStorageDep = Annotated[ArtifactObjectStorage, Depends(get_artifact_storage)]
