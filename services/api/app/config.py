"""Application configuration loaded from environment variables."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings for the DataForge API service."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "DataForge API"
    app_version: str = "0.1.0"
    app_env: Literal["development", "test", "production"] = "development"
    cors_origins: str = "http://localhost:3000"

    max_upload_mb: int = Field(default=50, ge=1, le=500)
    max_dataset_rows: int = Field(default=500_000, ge=10)
    max_dataset_columns: int = Field(default=1_000, ge=1)
    max_rows_for_interactive_eda: int = Field(default=200_000, ge=100)
    random_seed: int = 42
    dataset_bucket: str = "datasets"
    artifact_bucket: str = "dataforge-artifacts"

    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_service_role_key: SecretStr = SecretStr("")
    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = "gemini-4-hydrogen"
    database_url: SecretStr = SecretStr("")

    @property
    def cors_origin_list(self) -> list[str]:
        """Return non-empty trimmed CORS origins."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
