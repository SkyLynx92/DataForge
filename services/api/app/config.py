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

    max_upload_mb: int = Field(default=10, ge=1, le=500)
    max_dataset_rows: int = Field(default=100_000, ge=10)
    max_dataset_columns: int = Field(default=200, ge=1, le=5_000)
    max_rows_for_interactive_eda: int = Field(default=50_000, ge=100)
    max_training_rows: int = Field(default=50_000, ge=100)
    random_seed: int = 42
    dataset_bucket: str = "datasets"
    artifact_bucket: str = "dataforge-artifacts"

    rate_limit_enabled: bool = True
    rate_limit_window_seconds: int = Field(default=60, ge=1, le=3600)
    rate_limit_upload_per_minute: int = Field(default=15, ge=1, le=1000)
    rate_limit_compute_per_minute: int = Field(default=20, ge=1, le=1000)
    rate_limit_explain_per_minute: int = Field(default=20, ge=1, le=1000)
    rate_limit_report_per_minute: int = Field(default=15, ge=1, le=1000)
    rate_limit_public_per_minute: int = Field(default=120, ge=1, le=5000)

    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_service_role_key: SecretStr = SecretStr("")
    ai_provider: str = "groq"
    groq_api_key: SecretStr = SecretStr("")
    groq_model: str = "openai/gpt-oss-20b"
    groq_base_url: str = "https://api.groq.com/openai/v1"
    database_url: SecretStr = SecretStr("")

    @property
    def cors_origin_list(self) -> list[str]:
        """Return non-empty trimmed CORS origins."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
