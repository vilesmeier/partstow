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


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def clear_settings_cache() -> None:
    get_settings.cache_clear()
