"""Application configuration loaded from PARTSTOW_* environment variables."""

from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_ALLOWED_EXTENSIONS = (
    ".pdf,.png,.jpg,.jpeg,.gif,.webp,.bmp,.txt,.csv,.md,.xlsx,.xls,.doc,.docx,.ppt,.pptx,"
    ".zip,.7z,.gz,.step,.stp,.igs,.iges,.stl,.dxf,.gbr,.ger,.drl,.kicad_pcb,.kicad_sch,"
    ".sch,.brd,.sp,.cir,.lib,.mod"
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="PARTSTOW_",
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    database_url: str = "sqlite:////data/db/partstow.db"
    data_dir: Path = Path("/data")
    base_url: str = "https://parts.example.com"
    secret_key: str | None = None
    secret_key_file: Path | None = None
    log_level: str = "INFO"
    upload_max_size: int = Field(default=25 * 1024 * 1024, gt=0)
    upload_allowed_extensions: str = DEFAULT_ALLOWED_EXTENSIONS
    trusted_proxies: str = ""
    timezone: str = Field(default_factory=lambda: os.environ.get("TZ") or "Asia/Shanghai")
    import_max_rows: int = Field(default=2000, ge=1)
    session_ttl_hours: int = Field(default=12, ge=1, le=720)
    frontend_dist: Path | None = None

    oidc_enabled: bool = False
    oidc_issuer_url: str | None = None
    oidc_client_id: str | None = None
    oidc_client_secret: str | None = None
    oidc_client_secret_file: Path | None = None
    oidc_scopes: str = "openid profile email"
    oidc_group_claim: str = "groups"
    oidc_token_auth_method: Literal["client_secret_basic", "client_secret_post"] = (
        "client_secret_basic"
    )

    # External material data providers. Credentials are read from the
    # environment or a protected secret file and are never persisted in the
    # database, returned by the API, or written to logs.
    digikey_client_id: str | None = None
    digikey_client_secret: str | None = None
    digikey_client_secret_file: Path | None = None
    external_api_connect_timeout_seconds: float = Field(default=5.0, gt=0, le=60)
    external_api_request_timeout_seconds: float = Field(default=15.0, gt=0, le=120)
    external_api_max_retries: int = Field(default=2, ge=0, le=5)
    external_api_retry_backoff_seconds: float = Field(default=0.5, ge=0, le=10)
    external_api_max_retry_wait_seconds: float = Field(default=5.0, ge=0, le=30)
    external_api_rate_limit_per_minute: int = Field(default=60, ge=1, le=600)
    external_api_cache_ttl_seconds: int = Field(default=600, ge=0, le=86400)
    external_api_max_page_size: int = Field(default=50, ge=1, le=100)

    # Optional AI provider (OpenAI-compatible HTTP API). Credentials are read
    # from the environment or a protected file and never stored in the
    # database or returned to clients.
    ai_enabled: bool = False
    ai_api_base: str | None = None
    ai_api_key: str | None = None
    ai_api_key_file: Path | None = None
    ai_model: str | None = None
    ai_model_part_candidate: str | None = None
    ai_model_extraction: str | None = None
    ai_model_search: str | None = None
    ai_model_comparison: str | None = None
    ai_connect_timeout_seconds: float = Field(default=5.0, gt=0, le=60)
    ai_request_timeout_seconds: float = Field(default=60.0, gt=0, le=300)
    ai_max_retries: int = Field(default=1, ge=0, le=3)
    ai_retry_backoff_seconds: float = Field(default=0.5, ge=0, le=10)
    ai_max_retries_wait_seconds: float = Field(default=10.0, ge=0, le=60)
    ai_max_concurrency: int = Field(default=2, ge=1, le=8)
    ai_max_input_chars: int = Field(default=60000, ge=1000, le=300000)
    ai_max_output_tokens: int = Field(default=2000, ge=100, le=16000)
    ai_max_pdf_pages: int = Field(default=50, ge=1, le=500)
    ai_max_pdf_bytes: int = Field(default=20 * 1024 * 1024, ge=1024, le=200 * 1024 * 1024)
    ai_job_retention_days: int = Field(default=90, ge=1, le=3650)
    ai_data_policy: str = (
        "Only the text explicitly sent from this form is transmitted to the "
        "administrator-configured AI provider. Review the provider's data "
        "handling terms before sending datasheets or sensitive content."
    )

    # Optional MCP server (Streamable HTTP, Bearer API Token authentication).
    mcp_enabled: bool = False
    mcp_rate_limit_per_minute: int = Field(default=120, ge=1, le=6000)
    mcp_max_concurrency: int = Field(default=4, ge=1, le=64)
    mcp_max_request_body_bytes: int = Field(default=1_048_576, ge=1024, le=16 * 1024 * 1024)

    # Optional outbound webhooks.
    webhook_enabled: bool = True
    webhook_poll_interval_seconds: float = Field(default=2.0, ge=0.2, le=60)
    webhook_allowed_hosts: str = ""
    webhook_allowed_ports: str = "80,443,8080,8443"
    webhook_retention_days: int = Field(default=30, ge=1, le=3650)

    @field_validator("database_url")
    @classmethod
    def _validate_database_url(cls, value: str) -> str:
        value = value.strip()
        if value.startswith("postgres://"):
            value = "postgresql://" + value.removeprefix("postgres://")
        if value.startswith("postgresql://"):
            value = "postgresql+psycopg://" + value.removeprefix("postgresql://")
        parsed = urlsplit(value)
        if parsed.scheme == "sqlite":
            return value
        if parsed.scheme in {"sqlite+pysqlite", "postgresql+psycopg"}:
            return value
        raise ValueError("database_url must use sqlite or postgresql")

    @field_validator("base_url")
    @classmethod
    def _validate_base_url(cls, value: str) -> str:
        value = value.strip().rstrip("/")
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("base_url must be an absolute http(s) URL")
        if parsed.query or parsed.fragment or parsed.path not in {"", "/"}:
            raise ValueError("base_url must not include a path, query, or fragment")
        return value

    @field_validator("timezone")
    @classmethod
    def _validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("timezone must be a valid IANA time zone") from exc
        return value

    @field_validator("log_level")
    @classmethod
    def _validate_log_level(cls, value: str) -> str:
        value = value.upper()
        if value not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError("log_level must be DEBUG, INFO, WARNING, ERROR, or CRITICAL")
        return value

    @field_validator("oidc_issuer_url")
    @classmethod
    def _validate_oidc_issuer(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip().rstrip("/")
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("oidc_issuer_url must be an absolute http(s) URL")
        return value

    @model_validator(mode="after")
    def _validate_secrets_and_oidc(self) -> "Settings":
        if self.secret_key is not None and self.secret_key_file is not None:
            raise ValueError("secret_key and secret_key_file are mutually exclusive")
        if self.secret_key is None and self.secret_key_file is not None:
            try:
                self.secret_key = self.secret_key_file.read_text(encoding="utf-8").strip()
            except OSError as exc:
                raise ValueError(f"secret_key_file cannot be read: {exc}") from exc
        if not self.secret_key:
            raise ValueError("secret_key or secret_key_file must be configured")
        if len(self.secret_key.encode("utf-8")) < 32:
            raise ValueError("secret_key must be at least 32 bytes long")

        if self.oidc_client_secret is not None and self.oidc_client_secret_file is not None:
            raise ValueError(
                "oidc_client_secret and oidc_client_secret_file are mutually exclusive"
            )
        if self.oidc_client_secret_file is not None:
            try:
                self.oidc_client_secret = self.oidc_client_secret_file.read_text(
                    encoding="utf-8"
                ).strip()
            except OSError as exc:
                raise ValueError(f"oidc_client_secret_file cannot be read: {exc}") from exc
        if self.oidc_enabled:
            missing = [
                name
                for name, value in (
                    ("oidc_issuer_url", self.oidc_issuer_url),
                    ("oidc_client_id", self.oidc_client_id),
                    ("oidc_client_secret", self.oidc_client_secret),
                )
                if not value
            ]
            if missing:
                raise ValueError(
                    "OIDC is enabled but required settings are missing: " + ", ".join(missing)
                )

        if self.digikey_client_secret is not None and self.digikey_client_secret_file is not None:
            raise ValueError(
                "digikey_client_secret and digikey_client_secret_file are mutually exclusive"
            )
        if self.digikey_client_secret_file is not None:
            try:
                self.digikey_client_secret = self.digikey_client_secret_file.read_text(
                    encoding="utf-8"
                ).strip()
            except OSError as exc:
                raise ValueError(f"digikey_client_secret_file cannot be read: {exc}") from exc
        if bool(self.digikey_client_id) != bool(self.digikey_client_secret):
            raise ValueError(
                "digikey_client_id and digikey_client_secret (or _file) must be configured together"
            )

        if self.ai_api_key is not None and self.ai_api_key_file is not None:
            raise ValueError("ai_api_key and ai_api_key_file are mutually exclusive")
        if self.ai_api_key_file is not None:
            try:
                self.ai_api_key = self.ai_api_key_file.read_text(encoding="utf-8").strip()
            except OSError as exc:
                raise ValueError(f"ai_api_key_file cannot be read: {exc}") from exc
        if self.ai_api_base is not None:
            parsed_ai = urlsplit(self.ai_api_base.strip())
            if parsed_ai.scheme not in {"http", "https"} or not parsed_ai.netloc:
                raise ValueError("ai_api_base must be an absolute http(s) URL")
        return self

    @property
    def cookie_secure(self) -> bool:
        return self.base_url.startswith("https://")

    @property
    def oidc_redirect_uri(self) -> str:
        return self.base_url + "/api/v1/auth/oidc/callback"

    @property
    def allowed_extensions(self) -> frozenset[str]:
        values = []
        for raw in re.split(r"[,\s]+", self.upload_allowed_extensions):
            extension = raw.strip().lower()
            if not extension:
                continue
            values.append(extension if extension.startswith(".") else "." + extension)
        return frozenset(values)

    @property
    def trusted_proxies_list(self) -> tuple[str, ...]:
        return tuple(item.strip() for item in self.trusted_proxies.split(",") if item.strip())

    @property
    def digikey_configured(self) -> bool:
        return bool(self.digikey_client_id and self.digikey_client_secret)

    @property
    def ai_configured(self) -> bool:
        return bool(self.ai_api_base and self.ai_model)

    @property
    def webhook_allowed_hosts_list(self) -> tuple[str, ...]:
        return tuple(
            item.strip().lower()
            for item in re.split(r"[,\s]+", self.webhook_allowed_hosts)
            if item.strip()
        )

    @property
    def webhook_allowed_ports_set(self) -> frozenset[int]:
        ports: set[int] = set()
        for raw in re.split(r"[,\s]+", self.webhook_allowed_ports):
            if not raw.strip():
                continue
            try:
                port = int(raw)
            except ValueError:
                continue
            if 1 <= port <= 65535:
                ports.add(port)
        return frozenset(ports)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def clear_settings_cache() -> None:
    get_settings.cache_clear()
