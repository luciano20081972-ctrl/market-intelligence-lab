from __future__ import annotations

import re
import tempfile
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

EXPECTED_SCHEMA_REVISION = "f01800000001"


def normalize_database_url(value: str) -> str:
    """Select the installed psycopg v3 SQLAlchemy dialect without exposing the URL."""

    if value.startswith("postgresql://"):
        return value.replace("postgresql://", "postgresql+psycopg://", 1)
    return value


class Settings(BaseSettings):
    """Environment-only configuration; secret values are never exposed by the API."""

    model_config = SettingsConfigDict(
        env_prefix="MIL_", env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    app_name: str = "Market Intelligence Lab"
    version: str = "0.16.0"
    environment: str = "development"
    database_url: str = "sqlite:///./data/market_intelligence.db"
    migration_database_url: str | None = None
    expected_schema_revision: str = EXPECTED_SCHEMA_REVISION
    api_host: str = "127.0.0.1"
    api_port: int = Field(default=8000, ge=1, le=65535)
    web_host: str = "127.0.0.1"
    web_port: int = Field(default=5173, ge=1, le=65535)
    cors_origins: list[str] = ["http://127.0.0.1:5173", "http://localhost:5173"]
    seed_demo_data: bool = True
    worker_poll_interval: float = Field(default=2.0, ge=0.1, le=300)
    worker_lease_seconds: int = Field(default=60, ge=10, le=3600)
    stooq_timeout_seconds: float = Field(default=10.0, ge=1, le=60)
    json_logs: bool = False
    expensive_request_limit_per_minute: int = Field(default=10, ge=1, le=1000)
    auth_mode: str = "disabled"
    tailnet_owner_login: str | None = Field(default=None, repr=False)
    tailnet_owner_user_id: UUID | None = None
    auth_allowed_origins: list[str] = ["http://127.0.0.1:5173", "http://localhost:5173"]
    auth_idle_seconds: int = Field(default=1800, ge=300, le=3600)
    auth_absolute_seconds: int = Field(default=28800, ge=1800, le=86400)
    auth_touch_seconds: int = Field(default=60, ge=10, le=120)
    auth_account_limit: int = Field(default=10, ge=1, le=30)
    auth_source_limit: int = Field(default=30, ge=1, le=120)
    auth_global_limit: int = Field(default=60, ge=1, le=240)
    supabase_project_ref: str | None = None
    supabase_url: str | None = None
    supabase_jwt_audience: str = "authenticated"
    supabase_publishable_key: str | None = None
    supabase_secret_key: str | None = None
    supabase_secret_key_file: str | None = None
    run_live_supabase_tests: bool = False
    twelve_data_api_key: str | None = None
    trusted_hosts: list[str] = ["127.0.0.1", "localhost", "testserver"]
    max_request_bytes: int = Field(default=1_000_000, ge=1_024, le=10_000_000)
    sentry_dsn: str | None = None
    sentry_traces_sample_rate: float = Field(default=0.0, ge=0, le=1)
    sec_user_agent: str = "Market Intelligence Lab research@example.invalid"
    sec_requests_per_second: float = Field(default=4.0, gt=0, le=10)
    sec_timeout_seconds: float = Field(default=20.0, ge=1, le=60)
    run_live_sec_tests: bool = False
    fred_api_key: str | None = None
    eia_api_key: str | None = None
    raw_object_store_root: str = "data/raw"
    backup_root: str = "data/backups"
    scheduler_enabled: bool = True
    scheduler_poll_interval: float = Field(default=5.0, ge=0.5, le=300)
    scheduler_lease_seconds: int = Field(default=60, ge=10, le=3600)
    max_concurrent_ingestion_jobs: int = Field(default=2, ge=1, le=32)
    max_concurrent_research_jobs: int = Field(default=1, ge=1, le=16)
    max_job_backlog: int = Field(default=10_000, ge=10, le=1_000_000)
    max_raw_storage_bytes: int = Field(default=20_000_000_000, ge=1_000_000)
    minimum_free_disk_bytes: int = Field(default=1_000_000_000, ge=1_000_000)
    git_sha: str = "unknown"
    build_time: str = "unknown"
    run_live_world_data_tests: bool = False
    required_live_providers: list[str] = Field(default_factory=list)
    lean_executable: str | None = None

    @field_validator("database_url", "migration_database_url")
    @classmethod
    def validate_database_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not value.startswith(("sqlite://", "postgresql://", "postgresql+psycopg://")):
            raise ValueError("Database URLs must use SQLite or PostgreSQL")
        return normalize_database_url(value)

    @field_validator("supabase_url")
    @classmethod
    def validate_supabase_url(cls, value: str | None) -> str | None:
        if value is not None and not value.startswith("https://"):
            raise ValueError("MIL_SUPABASE_URL must use HTTPS")
        return value

    @field_validator("auth_mode")
    @classmethod
    def validate_auth_mode(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in {"disabled", "supabase", "native", "tailnet-owner"}:
            raise ValueError("MIL_AUTH_MODE must be disabled, supabase, native or tailnet-owner")
        return normalized

    @model_validator(mode="after")
    def validate_production_security(self) -> Settings:
        production = self.environment.lower() == "production"
        if production and self.auth_mode == "disabled":
            raise ValueError("MIL_AUTH_MODE=disabled is forbidden in production")
        if self.auth_mode == "disabled" and self.environment.lower() not in {"development", "test"}:
            raise ValueError("Disabled authentication is restricted to development/test")
        if self.auth_idle_seconds > self.auth_absolute_seconds:
            raise ValueError("Idle expiration must not exceed absolute expiration")
        if self.auth_mode == "tailnet-owner":
            login = self.tailnet_owner_login
            if (
                login is None
                or not re.fullmatch(r"[A-Za-z0-9_.+%-]+@[A-Za-z0-9.-]+", login)
                or len(login) > 254
                or self.tailnet_owner_user_id is None
            ):
                raise ValueError("Tailnet owner mode requires one owner login and existing user ID")
            if self.seed_demo_data:
                raise ValueError("Tailnet owner mode requires demo seeding to be disabled")
            if len(self.auth_allowed_origins) != 1:
                raise ValueError("Tailnet owner mode requires one approved HTTPS origin")
            parsed_owner = urlsplit(self.auth_allowed_origins[0])
            if (
                parsed_owner.scheme != "https"
                or not parsed_owner.hostname
                or not parsed_owner.hostname.endswith(".ts.net")
                or parsed_owner.hostname not in self.trusted_hosts
                or "mil-internal" not in self.trusted_hosts
            ):
                raise ValueError("Tailnet owner origin must be an approved Tailscale Serve host")
        if self.auth_mode in {"native", "tailnet-owner"}:
            if not self.auth_allowed_origins:
                raise ValueError("Native authentication requires exact allowed origins")
            for origin in self.auth_allowed_origins:
                parsed = urlsplit(origin)
                if (
                    parsed.scheme not in {"http", "https"}
                    or not parsed.hostname
                    or parsed.username
                    or parsed.password
                    or parsed.path
                    or parsed.query
                    or parsed.fragment
                    or "*" in origin
                ):
                    raise ValueError("Authentication origins must be exact origins")
                if self.environment.lower() not in {"development", "test"} and (
                    parsed.scheme != "https"
                ):
                    raise ValueError("Native production authentication requires HTTPS origins")
            if (production or self.auth_mode == "tailnet-owner") and not set(
                self.cors_origins
            ).issubset(self.auth_allowed_origins):
                raise ValueError("Production CORS must be restricted to authentication origins")
        if production and any(origin == "*" for origin in self.cors_origins):
            raise ValueError("Wildcard CORS is forbidden in production")
        if production and any(host == "*" for host in self.trusted_hosts):
            raise ValueError("Wildcard trusted hosts are forbidden in production")
        if production and self.database_url.startswith("sqlite"):
            raise ValueError("Production requires PostgreSQL")
        raw_root = Path(self.raw_object_store_root).resolve()
        if production and raw_root == Path(tempfile.gettempdir()).resolve():
            raise ValueError("Production raw-object storage must be persistent")
        if self.auth_mode == "supabase" and not self.supabase_url:
            raise ValueError("MIL_SUPABASE_URL is required when Supabase authentication is enabled")
        if production and self.auth_mode == "supabase" and not self.supabase_project_ref:
            raise ValueError("MIL_SUPABASE_PROJECT_REF is required with Supabase authentication")
        return self

    def ensure_runtime_directories(self, root: Path | None = None) -> None:
        project_root = root or Path.cwd()
        if self.database_url.startswith("sqlite"):
            database_path = self.database_url.split("///", maxsplit=1)[-1]
            if database_path != ":memory:":
                path = Path(database_path)
                if not path.is_absolute():
                    path = project_root / path
                path.parent.mkdir(parents=True, exist_ok=True)
        (project_root / self.raw_object_store_root).mkdir(parents=True, exist_ok=True)
        (project_root / self.backup_root).mkdir(parents=True, exist_ok=True)

    def public_summary(self) -> dict[str, str | bool]:
        return {
            "app_name": self.app_name,
            "version": self.version,
            "environment": self.environment,
            "database_engine": self.database_url.split(":", maxsplit=1)[0].split("+", maxsplit=1)[
                0
            ],
            "demonstration_mode": self.seed_demo_data,
            "authentication_mode": self.auth_mode,
        }

    def load_supabase_secret_key(self) -> str | None:
        """Load an optional backend-only key without exposing it in summaries."""
        if self.supabase_secret_key:
            return self.supabase_secret_key
        if not self.supabase_secret_key_file:
            return None
        value = Path(self.supabase_secret_key_file).read_text(encoding="utf-8").strip()
        return value or None


@lru_cache
def get_settings() -> Settings:
    return Settings()
