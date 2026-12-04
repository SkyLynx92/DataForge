"""Authentication dependencies and Supabase JWT verification."""

from typing import Annotated, Protocol
from uuid import UUID

import httpx
from fastapi import Depends, HTTPException, Request, status
from pydantic import BaseModel

from services.api.app.config import Settings, get_settings


class AuthenticatedUser(BaseModel):
    """Verified identity extracted from a bearer JWT."""

    id: UUID
    email: str | None = None
    display_name: str | None = None
    access_token: str


class TokenVerifier(Protocol):
    """Protocol for verifying bearer access tokens."""

    def verify_token(self, token: str) -> AuthenticatedUser:
        """Validate a bearer token and return the authenticated user."""


class SupabaseTokenVerifier:
    """Verify Supabase user JWTs via Supabase Auth `/auth/v1/user`."""

    def __init__(
        self,
        settings: Settings,
        client: httpx.Client | None = None,
    ) -> None:
        self._settings = settings
        self._client = client

    def verify_token(self, token: str) -> AuthenticatedUser:
        """Validate a user bearer token against Supabase Auth."""
        supabase_url = self._settings.supabase_url.strip().rstrip("/")
        anon_key = self._settings.supabase_anon_key.strip()
        if not supabase_url or not anon_key:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Authentication service is not configured.",
            )

        headers = {
            "apikey": anon_key,
            "Authorization": f"Bearer {token}",
        }
        try:
            if self._client is not None:
                response = self._client.get(f"{supabase_url}/auth/v1/user", headers=headers)
            else:
                with httpx.Client(timeout=10.0) as client:
                    response = client.get(f"{supabase_url}/auth/v1/user", headers=headers)
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Authentication provider unavailable.",
            ) from exc

        if response.status_code in (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired authentication token.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        if response.status_code >= status.HTTP_500_INTERNAL_SERVER_ERROR:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Authentication provider unavailable.",
            )
        if response.status_code != status.HTTP_200_OK:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired authentication token.",
                headers={"WWW-Authenticate": "Bearer"},
            )

        try:
            payload = response.json()
            user_id = UUID(str(payload["id"]))
        except (ValueError, KeyError, TypeError) as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authentication payload.",
                headers={"WWW-Authenticate": "Bearer"},
            ) from exc

        email = payload.get("email")
        metadata = payload.get("user_metadata")
        display_name: str | None = None
        if isinstance(metadata, dict):
            raw_name = metadata.get("display_name")
            if isinstance(raw_name, str) and raw_name.strip():
                display_name = raw_name.strip()

        return AuthenticatedUser(
            id=user_id,
            email=email if isinstance(email, str) else None,
            display_name=display_name,
            access_token=token,
        )


def get_token_verifier(request: Request) -> TokenVerifier:
    """Resolve the active TokenVerifier from app state or settings."""
    custom = getattr(request.app.state, "token_verifier", None)
    if custom is not None:
        return custom  # type: ignore[no-any-return]
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    return SupabaseTokenVerifier(settings=settings)


def _extract_bearer_token(request: Request) -> str:
    auth_header = request.headers.get("Authorization", "")
    scheme, _, token = auth_header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return token.strip()


def get_current_user(
    request: Request,
    verifier: Annotated[TokenVerifier, Depends(get_token_verifier)],
) -> AuthenticatedUser:
    """FastAPI dependency returning the authenticated user for the request."""
    token = _extract_bearer_token(request)
    return verifier.verify_token(token)


CurrentUser = Annotated[AuthenticatedUser, Depends(get_current_user)]
