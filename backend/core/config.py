"""Application configuration loaded from environment variables."""

from __future__ import annotations

import logging
import os
import secrets
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger("nightshift.config")
PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _resolve_session_secret() -> str:
    env_val = os.getenv("NIGHTSHIFT_SESSION_SECRET", "").strip()
    if env_val:
        return env_val
    if os.getenv("NIGHTSHIFT_ENV", "development").lower() == "production":
        raise RuntimeError("NIGHTSHIFT_SESSION_SECRET must be set in production")
    logger.warning(
        "NIGHTSHIFT_SESSION_SECRET not set; generating ephemeral dev secret (instance-isolated)."
    )
    return secrets.token_hex(32)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    nightshift_env: str = Field(default="development", alias="NIGHTSHIFT_ENV")
    database_url: str = Field(
        default="postgresql+psycopg://nightshift:nightshift_dev@127.0.0.1:5432/nightshift",
        alias="DATABASE_URL",
    )
    vulnerable_app_url: str = Field(
        default="http://127.0.0.1:8001",
        alias="VULNERABLE_APP_URL",
    )
    session_secret: str = Field(default_factory=_resolve_session_secret)
    api_key: str | None = Field(default=None, alias="NIGHTSHIFT_API_KEY")
    admin_username: str = Field(default="sre-admin", alias="NIGHTSHIFT_ADMIN_USER")
    admin_password: str | None = Field(default=None, alias="NIGHTSHIFT_ADMIN_PASSWORD")
    cors_origins: list[str] = Field(
        default=["http://localhost:3000", "http://127.0.0.1:3000"],
        alias="CORS_ORIGINS",
    )
    llm_api_key: str | None = Field(default=None, alias="LLM_API_KEY")
    llm_base_url: str = Field(
        default="https://api.openai.com/v1",
        alias="LLM_BASE_URL",
    )
    llm_model: str = Field(default="gpt-4o-mini", alias="LLM_MODEL")
    sandbox_image: str = Field(
        default="nightshift-test-runner:latest",
        alias="SANDBOX_IMAGE",
    )
    sandbox_timeout_seconds: int = Field(default=45, alias="SANDBOX_TIMEOUT_SECONDS")
    sandbox_memory_limit: str = Field(default="512m", alias="SANDBOX_MEMORY_LIMIT")
    sandbox_cpus: str = Field(default="1.0", alias="SANDBOX_CPUS")
    rate_limit_per_minute: int = Field(default=120, alias="RATE_LIMIT_PER_MINUTE")
    auto_watch_enabled: bool = Field(default=True, alias="AUTO_WATCH_ENABLED")
    auto_watch_interval_seconds: int = Field(default=8, alias="AUTO_WATCH_INTERVAL_SECONDS")
    auto_remediate_enabled: bool = Field(default=False, alias="AUTO_REMEDIATE_ENABLED")

    @property
    def vulnerable_app_dir(self) -> Path:
        return PROJECT_ROOT / "sandbox" / "vulnerable-app"

    @property
    def scenarios_file(self) -> Path:
        return PROJECT_ROOT / "scenarios" / "scenarios.json"


@lru_cache
def get_settings() -> Settings:
    return Settings()
