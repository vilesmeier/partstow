from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.modules.auth.schemas import RoleName


class SettingsUpdate(BaseModel):
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    oidc_group_role_mappings: dict[str, RoleName] | None = None


class PublicMeta(BaseModel):
    app_name: str
    version: str
    oidc_enabled: bool
    timezone: str
    roles: list[dict[str, str]]
    unit_families: list[dict[str, Any]]
    inventory_unit_suggestions: list[str]
    upload_max_size: int
    allowed_extensions: list[str]
    import_max_rows: int
    api_scopes: list[dict[str, str]]


class SystemStatus(BaseModel):
    version: str
    database_type: str
    schema_revision: str | None
    health: dict[str, Any]
    settings: dict[str, Any]
    config: dict[str, Any]


class AuditLogView(BaseModel):
    id: str
    actor_id: str | None
    action: str
    target_type: str
    target_id: str | None
    result: str
    summary: str | None
    request_id: str | None
    ip_address: str | None
    details: Any
    occurred_at: datetime
