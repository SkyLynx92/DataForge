"""Authentication identity routes."""

from fastapi import APIRouter

from services.api.app.auth import CurrentUser
from services.api.app.schemas import UserProfileResponse

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.get("/me", response_model=UserProfileResponse)
def get_me(user: CurrentUser) -> UserProfileResponse:
    """Return the currently authenticated user's profile identity."""
    return UserProfileResponse(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
    )
