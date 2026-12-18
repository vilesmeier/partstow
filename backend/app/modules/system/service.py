from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app import __version__
from app.core.config import Settings
from app.core.context import ServiceContext
from app.core.db import Database
from app.core.errors import DomainValidationError, ServiceUnavailableError
from app.core.units import (
    INVENTORY_UNIT_SUGGESTIONS,
    unit_families,
)
from app.models import AppSetting
from app.modules.audit.service import record_audit
from app.modules.auth.models import ROLE_NAMES
from app.modules.auth.permissions import ROLE_DESCRIPTIONS
from app.modules.auth.scopes import API_SCOPE_DESCRIPTIONS
from app.modules.system.schemas import PublicMeta, SettingsUpdate, SystemStatus

SETTING_TIMEZONE = "timezone"
SETTING_OIDC_GROUP_ROLE_MAPPINGS = "oidc_group_role_mappings"


def get_setting_value(session: Session, key: str, default: Any) -> Any:
    row = session.get(AppSetting, key)
    return default if row is None else row.value_json


def get_effective_timezone(session: Session, settings: Settings) -> str:
    value = get_setting_value(session, SETTING_TIMEZONE, settings.timezone)
    return value if isinstance(value, str) and value else settings.timezone


def get_oidc_role_mappings(session: Session) -> dict[str, str]:
    value = get_setting_value(session, SETTING_OIDC_GROUP_ROLE_MAPPINGS, {})
    if not isinstance(value, dict):
        return {}
    return {str(group): str(role) for group, role in value.items() if str(role) in ROLE_NAMES}


class SystemService:
    def __init__(self, db: Database, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    def public_meta(self) -> PublicMeta:
        with self.db.session() as session:
            timezone = get_effective_timezone(session, self.settings)
        families = [
            {
                "name": family.name,
                "canonical_unit": family.canonical_unit,
                "units": sorted(family.factors, key=lambda unit: family.factors[unit]),
            }
            for family in unit_families()
        ]
        return PublicMeta(
            app_name="PartStow",
            version=__version__,
            oidc_enabled=self.settings.oidc_enabled,
            timezone=timezone,
            roles=[{"name": name, "description": ROLE_DESCRIPTIONS[name]} for name in ROLE_NAMES],
            unit_families=families,
            inventory_unit_suggestions=sorted(
                set(INVENTORY_UNIT_SUGGESTIONS)
                | {unit for family in unit_families() for unit in family.factors}
            ),
            upload_max_size=self.settings.upload_max_size,
            allowed_extensions=sorted(self.settings.allowed_extensions),
            import_max_rows=self.settings.import_max_rows,
            api_scopes=[
                {"name": name, "description": description}
                for name, description in API_SCOPE_DESCRIPTIONS.items()
            ],
        )

    def check_ready(self) -> dict[str, str]:
        checks = {"database": "error", "storage": "error"}
        try:
            self.db.ping()
            checks["database"] = "ok"
        except Exception as exc:
            raise ServiceUnavailableError("Database is not ready", code="not_ready") from exc
        try:
            self.settings.data_dir.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                dir=self.settings.data_dir, prefix=".ready-", delete=True
            ) as handle:
                handle.write(b"ok")
            checks["storage"] = "ok"
        except OSError as exc:
            raise ServiceUnavailableError(
                "Data directory is not writable", code="not_ready"
            ) from exc
        return checks

    def admin_status(self) -> SystemStatus:
        with self.db.session() as session:
            schema_revision = None
            try:
                with session.begin_nested():
                    schema_revision = session.scalar(
                        text("SELECT version_num FROM alembic_version LIMIT 1")
                    )
            except SQLAlchemyError:
                schema_revision = None
            settings_values = {
                "timezone": get_effective_timezone(session, self.settings),
                "oidc_group_role_mappings": get_oidc_role_mappings(session),
            }
        try:
            health = {
                "status": "ok",
                "checks": self.check_ready(),
            }
        except ServiceUnavailableError:
            health = {
                "status": "error",
                "checks": {"database": "error", "storage": "error"},
            }
        return SystemStatus(
            version=__version__,
            database_type=self.db.dialect_name,
            schema_revision=schema_revision,
            health=health,
            settings=settings_values,
            config={
                "base_url": self.settings.base_url,
                "oidc_enabled": self.settings.oidc_enabled,
                "oidc_issuer_url": self.settings.oidc_issuer_url,
                "oidc_group_claim": self.settings.oidc_group_claim,
                "upload_max_size": self.settings.upload_max_size,
                "allowed_extensions": sorted(self.settings.allowed_extensions),
                "import_max_rows": self.settings.import_max_rows,
                "session_ttl_hours": self.settings.session_ttl_hours,
            },
        )

    def update_settings(self, ctx: ServiceContext, payload: SettingsUpdate) -> SystemStatus:
        fields = payload.model_fields_set
        if not fields:
            return self.admin_status()
        values: dict[str, Any] = {}
        if "timezone" in fields:
            if payload.timezone is None:
                raise DomainValidationError("timezone must not be null")
            try:
                ZoneInfo(payload.timezone)
            except (ZoneInfoNotFoundError, ValueError) as exc:
                raise DomainValidationError(
                    "timezone must be a valid IANA time zone", code="invalid_timezone"
                ) from exc
            values[SETTING_TIMEZONE] = payload.timezone
        if "oidc_group_role_mappings" in fields:
            if payload.oidc_group_role_mappings is None:
                raise DomainValidationError("oidc_group_role_mappings must not be null")
            cleaned: dict[str, str] = {}
            for group, role in payload.oidc_group_role_mappings.items():
                group_name = group.strip()
                if not group_name or len(group_name) > 255:
                    raise DomainValidationError(
                        "OIDC group names must be 1-255 characters",
                        code="invalid_oidc_group_mapping",
                    )
                if role not in ROLE_NAMES:
                    raise DomainValidationError(
                        f"Unknown role {role!r}", code="invalid_oidc_group_mapping"
                    )
                cleaned[group_name] = role
            values[SETTING_OIDC_GROUP_ROLE_MAPPINGS] = cleaned

        def operation(session: Session) -> None:
            for key, value in values.items():
                row = session.get(AppSetting, key)
                if row is None:
                    session.add(AppSetting(key=key, value_json=value))
                else:
                    row.value_json = value
            record_audit(
                session,
                ctx,
                action="settings.update",
                target_type="settings",
                summary="Updated system settings",
                details={"keys": sorted(values)},
            )

        self.db.run_write(operation)
        return self.admin_status()

    def data_path(self, *parts: str) -> Path:
        return self.settings.data_dir.joinpath(*parts)
