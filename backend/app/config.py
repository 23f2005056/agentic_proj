"""Typed application settings.

Settings are read from environment variables and from the repository-root
``.env`` file. The provider key, database URL and access code are optional
here: they are required only by the future features that use them.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import PositiveInt, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from app.agents.lineup import DEFAULT_VERSION_2_MODELS, complete_lineup

# backend/app/config.py -> repository root is three levels up from this file.
REPO_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = REPO_ROOT / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        # A rejected setting must not print the others, secrets included, to the log.
        hide_input_in_errors=True,
    )

    environment: Literal["development", "test", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    # Secrets: optional now, required by later features. Never log or return them.
    openrouter_api_key: SecretStr | None = None
    database_url: SecretStr | None = None
    tribunal_access_code: SecretStr | None = None

    # Version 1: this model plays all seven agents.
    tribunal_model_id: str = "qwen/qwen4-35b-a3b"
    # Version 2: JSON object, agent id to model id. Agents left out keep their default.
    tribunal_version_2_models: dict[str, str] = dict(DEFAULT_VERSION_2_MODELS)
    tribunal_daily_run_limit: PositiveInt = 3
    tribunal_agent_timeout_seconds: PositiveInt = 120

    # Serve the routes that start and retry agents. See local_execution_enabled.
    tribunal_local_execution: bool = False

    # Set to "true" by Render itself on every service. Never set it by hand.
    render: bool = False

    # JSON list (e.g. ["https://localhost:5173"]) or comma-separated string.
    cors_origins: Annotated[list[str], NoDecode] = [
        "https://localhost:5173", "https://127.0.0.1:5173"
    ]

    @field_validator(
        "openrouter_api_key", "database_url", "tribunal_access_code", mode="before"
    )
    @classmethod
    def _blank_secret_is_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("log_level", "environment", mode="before")
    @classmethod
    def _normalise_case(cls, value: object, info) -> object:
        if isinstance(value, str):
            value = value.strip()
            return value.upper() if info.field_name == "log_level" else value.lower()
        return value

    @field_validator("tribunal_version_2_models")
    @classmethod
    def _seven_different_models(cls, value: dict[str, str]) -> dict[str, str]:
        return complete_lineup(value)

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_origins(cls, value: object) -> object:
        if isinstance(value, str):
            text = value.strip()
            if text.startswith("["):
                try:
                    value = json.loads(text)
                except json.JSONDecodeError as exc:
                    raise ValueError("CORS_ORIGINS is not valid JSON") from exc
            else:
                value = [item.strip() for item in text.split(",") if item.strip()]
        if isinstance(value, list):
            return [str(item).strip().rstrip("/") for item in value if str(item).strip()]
        return value

    @model_validator(mode="after")
    def _no_wildcard_cors_in_production(self) -> "Settings":
        if self.environment == "production" and "*" in self.cors_origins:
            raise ValueError("CORS_ORIGINS must not contain a wildcard in production")
        return self

    @model_validator(mode="after")
    def _https_only_in_production(self) -> "Settings":
        # The access code travels in a header, so the site must not be plain HTTP.
        if self.environment == "production" and "cors_origins" in self.model_fields_set:
            if not all(origin.startswith("https://") for origin in self.cors_origins):
                raise ValueError("CORS_ORIGINS must use https:// in production")
        return self

    @model_validator(mode="after")
    def _render_is_production(self) -> "Settings":
        # Forgetting ENVIRONMENT would silently switch the production checks off.
        if self.render and self.environment != "production":
            raise ValueError("ENVIRONMENT must be production on Render")
        return self

    @property
    def local_execution_enabled(self) -> bool:
        """Whether this process may start agent work: local development only.

        The flag is not enough. ENVIRONMENT must be set to "development" by name,
        because that is also its default: a deployment that forgot to set it must
        not count as local.
        """
        return (
            self.tribunal_local_execution
            and self.environment == "development"
            and "environment" in self.model_fields_set
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
