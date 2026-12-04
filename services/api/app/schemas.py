"""Shared Pydantic request, response, and error schemas for the API."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator


class HealthResponse(BaseModel):
    """Health-check payload returned by system probe endpoints."""

    status: Literal["ok"]
    service: str
    version: str
    environment: str
    timestamp: datetime


class ErrorEnvelope(BaseModel):
    """Standard error payload returned for HTTP, validation, and server errors."""

    code: str
    message: str
    details: dict[str, Any] | list[dict[str, Any]] | None = None
    request_id: str


class UserProfileResponse(BaseModel):
    """Authenticated user profile metadata."""

    id: UUID
    email: str | None = None
    display_name: str | None = None


class ProjectCreateRequest(BaseModel):
    """Payload to create a new user-owned project."""

    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        """Trim project name and reject whitespace-only values."""
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("Project name must not be blank.")
        return trimmed

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        """Trim description and convert blank strings to None."""
        if value is None:
            return None
        trimmed = value.strip()
        return trimmed or None


class ProjectUpdateRequest(BaseModel):
    """Payload to rename, update description, or archive/restore a project."""

    name: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    archived: bool | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        """Trim updated name and reject whitespace-only values."""
        if value is None:
            return None
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("Project name must not be blank.")
        return trimmed

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        """Trim updated description and convert blank strings to None."""
        if value is None:
            return None
        trimmed = value.strip()
        return trimmed or None

    @model_validator(mode="after")
    def require_at_least_one_field(self) -> "ProjectUpdateRequest":
        """Ensure at least one updatable field was explicitly provided."""
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("Project name cannot be null.")
        if "archived" in self.model_fields_set and self.archived is None:
            raise ValueError("Archived flag cannot be null.")
        return self


class ProjectResponse(BaseModel):
    """Persisted project representation."""

    id: UUID
    owner_id: UUID
    name: str
    description: str | None = None
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None = None


class ProjectListResponse(BaseModel):
    """Paginated list of projects belonging to the authenticated user."""

    items: list[ProjectResponse]
    limit: int
    offset: int
    count: int
