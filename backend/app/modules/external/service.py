"""External material provider orchestration.

This service owns provider configuration (non-secret), short-lived candidate
snapshots, local rate limiting, response caching, error degradation, candidate
mapping and the human-confirmed apply/create workflows. HTTP calls are always
made outside database transactions; local business data is never modified
implicitly by a provider query.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import uuid4

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.context import ServiceContext, get_request_id
from app.core.db import Database
from app.core.errors import (
    AppError,
    ConflictError,
    DomainValidationError,
    NotFoundError,
)
from app.core.units import (
    convert_decimal,
    format_scaled,
    get_unit_family,
    parse_scaled,
)
from app.models import (
    AppSetting,
    Category,
    Manufacturer,
    User,
)
from app.modules.audit.service import record_audit
from app.modules.category.schemas import ParameterValueInput
from app.modules.category.service import EffectiveDefinition, get_effective_definitions
from app.modules.external.models import ExternalDataRecord
from app.modules.external.normalize import normalize_label
from app.modules.external.providers import (
    ExternalProvider,
    ProviderError,
    ProviderQuery,
    ProviderSearchResult,
    build_providers,
)
from app.modules.external.schemas import (
    CandidateParameter,
    CompareField,
    ExternalApplyRequest,
    ExternalApplyResponse,
    ExternalCandidate,
    ExternalCompareResponse,
    ExternalMapResponse,
    ExternalPartCreateRequest,
    ExternalSearchResponse,
    ExternalSourceRecordInput,
    ParameterMapping,
    ProviderConfigUpdate,
    ProviderInfo,
    ProviderTestResult,
)
from app.modules.material.part_service import PartService
from app.modules.material.schemas import (
    PartDetail,
    PartExternalSourceView,
    PartParameterValueView,
    PartUpdate,
)

logger = logging.getLogger("partstow.external")

PROVIDER_CONFIG_KEY = "external_provider_config"
PROVIDER_STATUS_KEY = "external_provider_status"
SNAPSHOT_MIN_TTL_SECONDS = 1800
MAX_SNAPSHOTS = 5000
SUCCESS_STATUS_WRITE_INTERVAL = 60.0


@dataclass
class _Snapshot:
    snapshot_id: str
    provider: str
    candidate: ExternalCandidate
    expires_at: float


@dataclass
class _CachedSearch:
    response: ExternalSearchResponse
    expires_at: float


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _parse_datetime(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed


def _normalize_manufacturer_name(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value)
    return " ".join(normalized.split()).casefold()


def _compare_text(local: str | None, external: str | None) -> bool:
    def clean(value: str | None) -> str:
        return " ".join((value or "").split())

    return clean(local) != clean(external)


def _compare_manufacturer(local: str | None, external: str | None) -> bool:
    if not local and not external:
        return False
    return _normalize_manufacturer_name(local or "") != _normalize_manufacturer_name(external or "")


def _compare_fields(part: PartDetail, candidate: ExternalCandidate) -> list[CompareField]:
    specs = [
        ("name", "名称", part.name, candidate.name, False, False),
        (
            "manufacturer",
            "制造商",
            part.manufacturer_name,
            candidate.manufacturer,
            True,
            True,
        ),
        ("mpn", "制造商型号（MPN）", part.mpn, candidate.mpn, False, True),
        ("package", "封装", part.package, candidate.package, False, True),
        ("description", "描述", part.description, candidate.description, False, False),
    ]
    fields: list[CompareField] = []
    for name, label, local, external, manufacturer, critical in specs:
        clean_local = (local or "").strip() or None
        clean_external = (external or "").strip() or None
        if manufacturer:
            different = _compare_manufacturer(clean_local, clean_external)
        else:
            different = _compare_text(clean_local, clean_external)
        external_blank = clean_external is None
        fields.append(
            CompareField(
                field=name,
                label=label,
                local_value=clean_local,
                external_value=clean_external,
                different=different,
                selectable=not external_blank,
                requires_explicit_confirmation=critical,
                external_blank=external_blank,
                reason="外部数据为空，不会覆盖本地字段" if external_blank else None,
            )
        )
    return fields


def _find_definition(
    definitions: list[EffectiveDefinition],
    by_key: dict[str, EffectiveDefinition],
    by_label: dict[str, EffectiveDefinition],
    param: CandidateParameter,
) -> EffectiveDefinition | None:
    key_norm = normalize_label(param.key)
    label_norm = normalize_label(param.label)
    return (
        by_key.get(key_norm)
        or by_label.get(label_norm)
        or by_key.get(label_norm)
        or by_label.get(key_norm)
    )


def _map_candidate_parameters(
    candidate: ExternalCandidate,
    definitions: list[EffectiveDefinition],
    local_values: dict[str, PartParameterValueView] | None = None,
) -> list[ParameterMapping]:
    by_key: dict[str, EffectiveDefinition] = {}
    by_label: dict[str, EffectiveDefinition] = {}
    for item in definitions:
        key_norm = normalize_label(item.definition.key)
        label_norm = normalize_label(item.definition.label)
        if key_norm:
            by_key.setdefault(key_norm, item)
        if label_norm:
            by_label.setdefault(label_norm, item)
    local_values = local_values or {}
    mappings: list[ParameterMapping] = []
    for index, param in enumerate(candidate.parameters):
        effective = _find_definition(definitions, by_key, by_label, param)
        definition = effective.definition if effective is not None else None
        local = local_values.get(definition.id) if definition is not None else None
        local_value = None
        local_unit = None
        if local is not None and local.value is not None:
            local_value = str(local.value)
            local_unit = local.value_unit
        base = ParameterMapping(
            candidate_index=index,
            candidate_key=param.key,
            candidate_label=param.label,
            raw_value=param.raw_value,
            external_value=param.value,
            external_unit=param.unit,
            external_data_type=param.data_type,
            definition_id=definition.id if definition is not None else None,
            definition_key=definition.key if definition is not None else None,
            definition_label=definition.label if definition is not None else None,
            local_data_type=definition.data_type if definition is not None else None,
            local_value=local_value,
            local_unit=local_unit,
            status="not_mapped",
            selectable=False,
            reason=None,
        )
        if definition is None:
            base.reason = "当前分类没有匹配的参数定义；不会自动创建参数模板"
            mappings.append(base)
            continue
        if not param.raw_value.strip():
            base.status = "empty_external_value"
            base.reason = "外部参数值为空"
            mappings.append(base)
            continue
        if definition.data_type == "number":
            if param.data_type != "number" or param.value is None:
                base.status = "type_mismatch"
                base.reason = "外部值不是可解析的数值与单位"
                mappings.append(base)
                continue
            if definition.scale is None:
                base.status = "type_mismatch"
                base.reason = "本地参数缺少小数位配置"
                mappings.append(base)
                continue
            try:
                decimal_value = Decimal(param.value)
            except Exception:  # pragma: no cover - provider normalization guarantees Decimal
                base.status = "type_mismatch"
                base.reason = "外部值不是有效小数"
                mappings.append(base)
                continue
            try:
                if definition.unit_family:
                    if param.unit is None:
                        base.status = "unit_unknown"
                        base.reason = "外部值未提供单位，无法安全换算"
                        mappings.append(base)
                        continue
                    family = get_unit_family(definition.unit_family)
                    target_unit = definition.base_unit or family.canonical_unit
                    converted = convert_decimal(
                        decimal_value,
                        param.unit,
                        target_unit,
                        definition.unit_family,
                    )
                    base.unit = target_unit
                else:
                    if param.unit is not None:
                        base.status = "unit_incompatible"
                        base.reason = "本地参数未配置单位族，外部值带单位，不能自动换算"
                        mappings.append(base)
                        continue
                    converted = decimal_value
            except ValueError:
                base.status = "unit_incompatible"
                base.reason = (
                    f"外部单位 {param.unit!r} 与本地单位族 {definition.unit_family!r} 不兼容"
                )
                mappings.append(base)
                continue
            try:
                scaled = parse_scaled(converted, definition.scale, definition.label)
            except ValueError:
                base.status = "precision_overflow"
                base.reason = "换算后的数值超出本地参数的小数位精度"
                mappings.append(base)
                continue
            if definition.min_value is not None and scaled < definition.min_value:
                base.status = "value_not_allowed"
                base.reason = "外部值低于本地参数允许的最小值"
                mappings.append(base)
                continue
            if definition.max_value is not None and scaled > definition.max_value:
                base.status = "value_not_allowed"
                base.reason = "外部值高于本地参数允许的最大值"
                mappings.append(base)
                continue
            base.converted_value = format_scaled(scaled, definition.scale)
            base.status = "ready"
            base.selectable = True
            base.equal = (
                Decimal(local_value) == Decimal(base.converted_value)
                if local_value is not None
                else None
            )
            base.unit = base.unit if definition.unit_family else None
        elif definition.data_type == "boolean":
            lowered = param.raw_value.strip().casefold()
            if lowered in {"true", "1", "yes", "是"}:
                base.converted_value = "true"
            elif lowered in {"false", "0", "no", "否"}:
                base.converted_value = "false"
            else:
                base.status = "value_not_allowed"
                base.reason = "外部值不是可识别的布尔值"
                mappings.append(base)
                continue
            base.status = "ready"
            base.selectable = True
            base.equal = (local_value == base.converted_value) if local_value is not None else None
        elif definition.data_type == "enum":
            options = definition.options_json or []
            matched = next(
                (
                    option
                    for option in options
                    if option.strip().casefold() == param.raw_value.strip().casefold()
                ),
                None,
            )
            if matched is None:
                base.status = "value_not_allowed"
                base.reason = "外部值不在本地枚举选项内"
                mappings.append(base)
                continue
            base.converted_value = matched
            base.status = "ready"
            base.selectable = True
            base.equal = (local_value == matched) if local_value is not None else None
        else:
            base.converted_value = param.raw_value.strip()
            base.status = "ready"
            base.selectable = True
            base.equal = (local_value == base.converted_value) if local_value is not None else None
        mappings.append(base)
    return mappings


def _app_error_for(provider_key: str, exc: ProviderError) -> AppError:
    mapping: dict[str, tuple[str, str, int]] = {
        "not_configured": (
            "provider_not_configured",
            "外部物料 Provider 尚未配置凭据",
            503,
        ),
        "auth_failed": (
            "provider_auth_failed",
            "外部物料 Provider 认证失败，请检查服务端凭据配置",
            502,
        ),
        "rate_limited": (
            "provider_rate_limited",
            "外部物料 Provider 触发限流，请稍后重试",
            429,
        ),
        "timeout": ("provider_timeout", "外部物料 Provider 请求超时，请稍后重试", 504),
        "dns_error": (
            "provider_unreachable",
            "外部物料 Provider 主机无法解析，请稍后重试",
            502,
        ),
        "network_error": (
            "provider_unreachable",
            "无法连接外部物料 Provider，请稍后重试",
            502,
        ),
        "upstream_error": (
            "provider_upstream_error",
            "外部物料 Provider 服务异常，请稍后重试",
            502,
        ),
        "invalid_response": (
            "provider_invalid_response",
            "外部物料 Provider 返回了无法识别的数据",
            502,
        ),
        "not_found": ("provider_not_found", "未找到对应的外部物料", 404),
        "request_error": (
            "provider_request_failed",
            "外部物料 Provider 拒绝了查询请求",
            502,
        ),
        "invalid_query": ("provider_invalid_query", "外部物料查询参数无效", 422),
    }
    code, message, status = mapping.get(
        exc.code,
        ("provider_error", "外部物料 Provider 请求失败，请稍后重试", 502),
    )
    details: dict[str, Any] = {"provider": provider_key, "error_type": exc.code}
    headers: dict[str, str] = {}
    if exc.retry_after is not None:
        details["retry_after"] = exc.retry_after
        headers["Retry-After"] = str(exc.retry_after)
    if exc.upstream_request_id:
        details["upstream_request_id"] = exc.upstream_request_id
    return AppError(code, message, status_code=status, details=details, headers=headers)


class ExternalService:
    def __init__(
        self,
        db: Database,
        settings: Settings,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self._providers: dict[str, ExternalProvider] = build_providers(settings)
        self._lock = threading.Lock()
        self._snapshots: dict[str, _Snapshot] = {}
        self._search_cache: dict[str, dict[str, _CachedSearch]] = {}
        self._rate_events: dict[str, list[float]] = {}
        self._rate_locks: dict[str, threading.Lock] = {}
        self._last_success_write: dict[str, float] = {}
        self.set_transport(transport)

    # ------------------------------------------------------------------ transport
    @property
    def transport(self) -> httpx.BaseTransport | None:
        return self._transport

    @transport.setter
    def transport(self, value: httpx.BaseTransport | None) -> None:
        self._transport = value
        for provider in self._providers.values():
            provider.transport = value

    def set_transport(self, value: httpx.BaseTransport | None) -> None:
        self.transport = value

    # ------------------------------------------------------------------ configuration
    def _provider(self, provider_key: str) -> ExternalProvider:
        provider = self._providers.get(provider_key)
        if provider is None:
            raise NotFoundError("External provider is not available", code="provider_not_found")
        return provider

    def _default_config(self, provider: ExternalProvider) -> dict[str, Any]:
        return {
            "enabled": provider.credentials_configured(),
            "timeout_seconds": self.settings.external_api_request_timeout_seconds,
            "rate_limit_per_minute": self.settings.external_api_rate_limit_per_minute,
            "cache_ttl_seconds": self.settings.external_api_cache_ttl_seconds,
        }

    def _sanitize_config(self, provider: ExternalProvider, raw: object) -> dict[str, Any]:
        config = self._default_config(provider)
        if not isinstance(raw, dict):
            return config
        enabled = raw.get("enabled")
        if isinstance(enabled, bool):
            config["enabled"] = enabled
        timeout = raw.get("timeout_seconds")
        if isinstance(timeout, (int, float)) and not isinstance(timeout, bool):
            config["timeout_seconds"] = min(60.0, max(1.0, float(timeout)))
        rate = raw.get("rate_limit_per_minute")
        if isinstance(rate, int) and not isinstance(rate, bool):
            config["rate_limit_per_minute"] = min(600, max(1, rate))
        cache_ttl = raw.get("cache_ttl_seconds")
        if isinstance(cache_ttl, int) and not isinstance(cache_ttl, bool):
            config["cache_ttl_seconds"] = min(86400, max(0, cache_ttl))
        return config

    def _read_config(self, session: Session, provider: ExternalProvider) -> dict[str, Any]:
        row = session.get(AppSetting, f"{PROVIDER_CONFIG_KEY}:{provider.key}")
        return self._sanitize_config(provider, row.value_json if row is not None else None)

    def _read_status(self, session: Session, provider_key: str) -> dict[str, Any]:
        row = session.get(AppSetting, f"{PROVIDER_STATUS_KEY}:{provider_key}")
        value = row.value_json if row is not None else None
        return value if isinstance(value, dict) else {}

    def _provider_info(
        self,
        provider: ExternalProvider,
        config: dict[str, Any],
        status: dict[str, Any],
    ) -> ProviderInfo:
        configured = provider.credentials_configured()
        return ProviderInfo(
            key=provider.key,
            name=provider.display_name,
            description=provider.description,
            enabled=bool(config["enabled"]),
            configured=configured,
            available=bool(config["enabled"]) and configured,
            credential_source=provider.credential_source(),
            required_configuration=list(provider.required_configuration),
            connect_timeout_seconds=min(
                self.settings.external_api_connect_timeout_seconds,
                float(config["timeout_seconds"]),
            ),
            timeout_seconds=float(config["timeout_seconds"]),
            rate_limit_per_minute=int(config["rate_limit_per_minute"]),
            cache_ttl_seconds=int(config["cache_ttl_seconds"]),
            capabilities=list(provider.capabilities),
            last_success_at=_parse_datetime(status.get("last_success_at")),
            last_error_at=_parse_datetime(status.get("last_error_at")),
            last_error_code=status.get("last_error_code")
            if isinstance(status.get("last_error_code"), str)
            else None,
            last_error_message=status.get("last_error_message")
            if isinstance(status.get("last_error_message"), str)
            else None,
        )

    def list_providers(self) -> list[ProviderInfo]:
        with self.db.session() as session:
            return [
                self._provider_info(
                    provider,
                    self._read_config(session, provider),
                    self._read_status(session, provider.key),
                )
                for provider in self._providers.values()
            ]

    def provider_info(self, provider_key: str) -> ProviderInfo:
        provider = self._provider(provider_key)
        with self.db.session() as session:
            return self._provider_info(
                provider,
                self._read_config(session, provider),
                self._read_status(session, provider.key),
            )

    def update_provider(
        self, ctx: ServiceContext, provider_key: str, payload: ProviderConfigUpdate
    ) -> ProviderInfo:
        provider = self._provider(provider_key)
        fields = payload.model_fields_set
        with self.db.session() as session:
            config = self._read_config(session, provider)
        if fields:
            if payload.enabled is True and not provider.credentials_configured():
                raise DomainValidationError(
                    "Configure provider credentials on the server before enabling this provider",
                    code="provider_credentials_missing",
                    details={"provider": provider.key},
                )
            if "enabled" in fields and payload.enabled is not None:
                config["enabled"] = payload.enabled
            if "timeout_seconds" in fields and payload.timeout_seconds is not None:
                config["timeout_seconds"] = float(payload.timeout_seconds)
            if "rate_limit_per_minute" in fields and payload.rate_limit_per_minute is not None:
                config["rate_limit_per_minute"] = payload.rate_limit_per_minute
            if "cache_ttl_seconds" in fields and payload.cache_ttl_seconds is not None:
                config["cache_ttl_seconds"] = payload.cache_ttl_seconds
            with self.db.session() as session:
                row = session.get(AppSetting, f"{PROVIDER_CONFIG_KEY}:{provider.key}")
                if row is None:
                    session.add(
                        AppSetting(
                            key=f"{PROVIDER_CONFIG_KEY}:{provider.key}",
                            value_json=config,
                        )
                    )
                else:
                    row.value_json = config
                record_audit(
                    session,
                    ctx,
                    action="external_provider.update",
                    target_type="external_provider",
                    target_id=provider.key,
                    summary=f"Updated external provider configuration for {provider.key}",
                    details={"provider": provider.key, "changed": sorted(fields)},
                )
                session.commit()
            with self._lock:
                self._search_cache.pop(provider.key, None)
            self._invalidate_provider_tokens(provider)
        return self.provider_info(provider_key)

    def _invalidate_provider_tokens(self, provider: ExternalProvider) -> None:
        invalidate = getattr(provider, "_invalidate_token", None)
        if callable(invalidate):
            invalidate()

    def _log_provider_error(
        self,
        provider_key: str,
        exc: ProviderError,
        duration_ms: float | None = None,
    ) -> None:
        logger.warning(
            "external_provider_error",
            extra={
                "provider": provider_key,
                "error_type": exc.code,
                "request_id": get_request_id(),
                "upstream_status": exc.status_code,
                "upstream_request_id": exc.upstream_request_id,
                "duration_ms": duration_ms,
            },
        )

    def _record_status(
        self,
        provider_key: str,
        *,
        success: bool,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> None:
        now = time.monotonic()
        if success:
            with self._lock:
                last = self._last_success_write.get(provider_key, 0.0)
                if now - last < SUCCESS_STATUS_WRITE_INTERVAL:
                    return
        with self._lock:
            if success:
                self._last_success_write[provider_key] = now
        try:
            with self.db.session() as session:
                key = f"{PROVIDER_STATUS_KEY}:{provider_key}"
                row = session.get(AppSetting, key)
                status = dict(row.value_json) if row is not None else {}
                if success:
                    status["last_success_at"] = datetime.now(UTC).isoformat()
                else:
                    status["last_error_at"] = datetime.now(UTC).isoformat()
                    status["last_error_code"] = error_code
                    status["last_error_message"] = (error_message or "")[:300]
                if row is None:
                    session.add(AppSetting(key=key, value_json=status))
                else:
                    row.value_json = status
                session.commit()
        except Exception as exc:  # pragma: no cover - status write must not mask result
            logger.warning(
                "external_provider_status_write_failed",
                extra={
                    "provider": provider_key,
                    "error_type": type(exc).__name__,
                    "request_id": get_request_id(),
                },
            )

    def _handle_provider_error(
        self, provider_key: str, exc: ProviderError, duration_ms: float | None = None
    ) -> AppError:
        self._log_provider_error(provider_key, exc, duration_ms)
        self._record_status(
            provider_key,
            success=False,
            error_code=exc.code,
            error_message=exc.message,
        )
        return _app_error_for(provider_key, exc)

    def _available_config(self, provider_key: str) -> tuple[ExternalProvider, dict[str, Any]]:
        provider = self._provider(provider_key)
        with self.db.session() as session:
            config = self._read_config(session, provider)
        if not provider.credentials_configured():
            raise AppError(
                "provider_not_configured",
                "外部物料 Provider 尚未配置凭据",
                status_code=503,
                details={"provider": provider_key, "error_type": "not_configured"},
            )
        if not config["enabled"]:
            raise AppError(
                "provider_disabled",
                "外部物料 Provider 已被管理员禁用",
                status_code=503,
                details={"provider": provider_key, "error_type": "disabled"},
            )
        return provider, config

    # ------------------------------------------------------------------ rate limit & cache
    def _consume_rate(self, provider_key: str, limit: int) -> None:
        with self._lock:
            lock = self._rate_locks.setdefault(provider_key, threading.Lock())
        with lock:
            now = time.monotonic()
            events = self._rate_events.setdefault(provider_key, [])
            cutoff = now - 60.0
            while events and events[0] < cutoff:
                events.pop(0)
            if len(events) >= limit:
                retry_after = max(1, int(60.0 - (now - events[0])) + 1)
                raise AppError(
                    "provider_rate_limited",
                    "本实例的外部 Provider 请求频率已达上限，请稍后重试",
                    status_code=429,
                    headers={"Retry-After": str(retry_after)},
                    details={
                        "provider": provider_key,
                        "error_type": "local_rate_limit",
                        "retry_after": retry_after,
                    },
                )
            events.append(now)

    def _cache_key(self, provider_key: str, query: ProviderQuery) -> str:
        return json.dumps(
            {
                "provider": provider_key,
                "mpn": query.mpn,
                "sku": query.sku,
                "keyword": query.keyword,
                "manufacturer": query.manufacturer,
                "page": query.page,
                "page_size": query.page_size,
            },
            sort_keys=True,
        )

    def _get_cached(self, provider_key: str, cache_key: str) -> ExternalSearchResponse | None:
        now = time.monotonic()
        with self._lock:
            entry = self._search_cache.get(provider_key, {}).get(cache_key)
            if entry is None or entry.expires_at <= now:
                return None
            for item in entry.response.items:
                if item.snapshot_id:
                    snapshot = self._snapshots.get(item.snapshot_id)
                    if snapshot is None or snapshot.expires_at <= now:
                        return None
            cached = entry.response.model_copy(deep=True)
        cached.cached = True
        return cached

    def _put_cache(
        self,
        provider_key: str,
        cache_key: str,
        response: ExternalSearchResponse,
        ttl_seconds: int,
    ) -> None:
        if ttl_seconds <= 0:
            return
        with self._lock:
            self._search_cache.setdefault(provider_key, {})[cache_key] = _CachedSearch(
                response=response.model_copy(deep=True),
                expires_at=time.monotonic() + ttl_seconds,
            )

    def _store_snapshots(
        self,
        items: list[ExternalCandidate],
        provider_key: str,
        cache_ttl_seconds: int,
    ) -> list[ExternalCandidate]:
        ttl = max(SNAPSHOT_MIN_TTL_SECONDS, int(cache_ttl_seconds))
        expires_at = time.monotonic() + ttl
        stored: list[ExternalCandidate] = []
        now = time.monotonic()
        with self._lock:
            expired = [
                snapshot_id
                for snapshot_id, snapshot in self._snapshots.items()
                if snapshot.expires_at <= now
            ]
            for snapshot_id in expired:
                self._snapshots.pop(snapshot_id, None)
            if len(self._snapshots) + len(items) > MAX_SNAPSHOTS:
                oldest = sorted(self._snapshots.items(), key=lambda entry: entry[1].expires_at)[
                    : max(0, len(self._snapshots) + len(items) - MAX_SNAPSHOTS)
                ]
                for snapshot_id, _snapshot in oldest:
                    self._snapshots.pop(snapshot_id, None)
            for item in items:
                candidate = item.model_copy(deep=True)
                snapshot_id = uuid4().hex
                candidate.snapshot_id = snapshot_id
                self._snapshots[snapshot_id] = _Snapshot(
                    snapshot_id=snapshot_id,
                    provider=provider_key,
                    candidate=candidate.model_copy(deep=True),
                    expires_at=expires_at,
                )
                stored.append(candidate)
        return stored

    def _get_snapshot(self, snapshot_id: str) -> _Snapshot:
        now = time.monotonic()
        with self._lock:
            snapshot = self._snapshots.get(snapshot_id)
            if snapshot is None or snapshot.expires_at <= now:
                self._snapshots.pop(snapshot_id, None)
                raise NotFoundError(
                    "外部候选数据已过期或不存在，请重新查询 Provider",
                    code="external_snapshot_expired",
                )
            return _Snapshot(
                snapshot_id=snapshot.snapshot_id,
                provider=snapshot.provider,
                candidate=snapshot.candidate.model_copy(deep=True),
                expires_at=snapshot.expires_at,
            )

    # ------------------------------------------------------------------ search / detail
    def _validate_query(self, query: ProviderQuery) -> ProviderQuery:
        mpn = (query.mpn or "").strip() or None
        sku = (query.sku or "").strip() or None
        keyword = (query.keyword or "").strip() or None
        manufacturer = (query.manufacturer or "").strip() or None
        if mpn is None and sku is None and keyword is None:
            raise DomainValidationError(
                "Provide mpn, sku, or keyword", code="external_query_required"
            )
        if mpn is not None and len(mpn) > 200:
            raise DomainValidationError("mpn must be at most 200 characters")
        if sku is not None and len(sku) > 128:
            raise DomainValidationError("sku must be at most 128 characters")
        if keyword is not None and len(keyword) > 200:
            raise DomainValidationError("keyword must be at most 200 characters")
        if manufacturer is not None and len(manufacturer) > 160:
            raise DomainValidationError("manufacturer must be at most 160 characters")
        if query.page < 1:
            raise DomainValidationError("page must be at least 1")
        max_page_size = self.settings.external_api_max_page_size
        if query.page_size < 1 or query.page_size > max_page_size:
            raise DomainValidationError(
                f"page_size must be between 1 and {max_page_size}",
                code="invalid_page_size",
            )
        return ProviderQuery(
            mpn=mpn,
            sku=sku,
            keyword=keyword,
            manufacturer=manufacturer,
            page=query.page,
            page_size=query.page_size,
        )

    def search(self, provider_key: str, query: ProviderQuery) -> ExternalSearchResponse:
        query = self._validate_query(query)
        provider, config = self._available_config(provider_key)
        cache_key = self._cache_key(provider_key, query)
        cached = self._get_cached(provider_key, cache_key)
        if cached is not None:
            return cached
        self._consume_rate(provider_key, int(config["rate_limit_per_minute"]))
        started = time.perf_counter()
        try:
            result: ProviderSearchResult = provider.search(
                query, timeout_seconds=float(config["timeout_seconds"])
            )
        except ProviderError as exc:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            raise self._handle_provider_error(provider_key, exc, duration_ms) from exc
        except Exception as exc:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            logger.error(
                "external_provider_unexpected_error",
                extra={
                    "provider": provider_key,
                    "error_type": type(exc).__name__,
                    "request_id": get_request_id(),
                    "duration_ms": duration_ms,
                },
            )
            self._record_status(
                provider_key,
                success=False,
                error_code="unexpected_error",
                error_message="Unexpected provider failure",
            )
            raise AppError(
                "provider_error",
                "外部物料 Provider 请求失败，请稍后重试",
                status_code=502,
                details={"provider": provider_key, "error_type": "unexpected_error"},
            ) from exc
        items = self._store_snapshots(result.items, provider.key, int(config["cache_ttl_seconds"]))
        now = datetime.now(UTC)
        queried_at = items[0].queried_at if items else now
        response = ExternalSearchResponse(
            provider=provider.key,
            page=query.page,
            page_size=query.page_size,
            total=result.total,
            items=items,
            queried_at=queried_at,
            cached=False,
        )
        self._put_cache(provider_key, cache_key, response, int(config["cache_ttl_seconds"]))
        self._record_status(provider_key, success=True)
        logger.info(
            "external_provider_search",
            extra={
                "provider": provider_key,
                "request_id": get_request_id(),
                "result_count": len(items),
                "duration_ms": round((time.perf_counter() - started) * 1000, 2),
            },
        )
        return response

    def detail(self, provider_key: str, external_id: str) -> ExternalCandidate:
        identifier = external_id.strip()
        if not identifier or len(identifier) > 200 or any(ord(char) < 32 for char in identifier):
            raise DomainValidationError("Invalid external material id")
        provider, config = self._available_config(provider_key)
        self._consume_rate(provider_key, int(config["rate_limit_per_minute"]))
        started = time.perf_counter()
        try:
            candidate = provider.detail(
                identifier, timeout_seconds=float(config["timeout_seconds"])
            )
        except ProviderError as exc:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            raise self._handle_provider_error(provider_key, exc, duration_ms) from exc
        except Exception as exc:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            logger.error(
                "external_provider_unexpected_error",
                extra={
                    "provider": provider_key,
                    "error_type": type(exc).__name__,
                    "request_id": get_request_id(),
                    "duration_ms": duration_ms,
                },
            )
            self._record_status(
                provider_key,
                success=False,
                error_code="unexpected_error",
                error_message="Unexpected provider failure",
            )
            raise AppError(
                "provider_error",
                "外部物料 Provider 请求失败，请稍后重试",
                status_code=502,
                details={"provider": provider_key, "error_type": "unexpected_error"},
            ) from exc
        stored = self._store_snapshots([candidate], provider.key, int(config["cache_ttl_seconds"]))
        self._record_status(provider_key, success=True)
        return stored[0]

    def test_provider(self, ctx: ServiceContext, provider_key: str) -> ProviderTestResult:
        provider = self._provider(provider_key)
        with self.db.session() as session:
            config = self._read_config(session, provider)
        started = time.perf_counter()
        now = datetime.now(UTC)
        if not provider.credentials_configured():
            result = ProviderTestResult(
                provider=provider.key,
                ok=False,
                code="not_configured",
                message="服务端尚未配置该 Provider 的凭据",
                latency_ms=0,
                checked_at=now,
            )
        else:
            try:
                self._consume_rate(provider_key, int(config["rate_limit_per_minute"]))
                search_result = provider.search(
                    provider.test_query(),
                    timeout_seconds=float(config["timeout_seconds"]),
                )
            except ProviderError as exc:
                self._log_provider_error(
                    provider_key,
                    exc,
                    round((time.perf_counter() - started) * 1000, 2),
                )
                self._record_status(
                    provider_key,
                    success=False,
                    error_code=exc.code,
                    error_message=exc.message,
                )
                result = ProviderTestResult(
                    provider=provider.key,
                    ok=False,
                    code=exc.code,
                    message="连接测试失败，请检查服务端配置或稍后重试",
                    latency_ms=round((time.perf_counter() - started) * 1000),
                    checked_at=now,
                )
            except AppError as exc:
                result = ProviderTestResult(
                    provider=provider.key,
                    ok=False,
                    code=exc.code,
                    message=exc.message,
                    latency_ms=round((time.perf_counter() - started) * 1000),
                    checked_at=now,
                )
            except Exception as exc:
                logger.error(
                    "external_provider_unexpected_error",
                    extra={
                        "provider": provider_key,
                        "error_type": type(exc).__name__,
                        "request_id": get_request_id(),
                    },
                )
                self._record_status(
                    provider_key,
                    success=False,
                    error_code="unexpected_error",
                    error_message="Unexpected provider failure",
                )
                result = ProviderTestResult(
                    provider=provider.key,
                    ok=False,
                    code="unexpected_error",
                    message="连接测试失败",
                    latency_ms=round((time.perf_counter() - started) * 1000),
                    checked_at=now,
                )
            else:
                self._record_status(provider_key, success=True)
                result = ProviderTestResult(
                    provider=provider.key,
                    ok=True,
                    code=None,
                    message="连接成功",
                    latency_ms=round((time.perf_counter() - started) * 1000),
                    checked_at=now,
                    candidates_found=len(search_result.items),
                )
        with self.db.session() as session:
            record_audit(
                session,
                ctx,
                action="external_provider.test",
                target_type="external_provider",
                target_id=provider.key,
                result="success" if result.ok else "failure",
                summary=f"Connection test for external provider {provider.key}",
                details={"provider": provider.key, "code": result.code},
            )
            session.commit()
        return result

    # ------------------------------------------------------------------ mapping
    @staticmethod
    def _effective_definitions(session: Session, category_id: str) -> list[EffectiveDefinition]:
        category = session.get(Category, category_id)
        if category is None:
            raise NotFoundError("Category not found", code="category_not_found")
        return get_effective_definitions(session, category.id)

    def map_parameters(self, snapshot_id: str, category_id: str) -> ExternalMapResponse:
        snapshot = self._get_snapshot(snapshot_id)
        with self.db.session() as session:
            category = session.get(Category, category_id)
            if category is None:
                raise NotFoundError("Category not found", code="category_not_found")
            if category.status != "active":
                raise ConflictError("category_disabled", "Parts must use an active category")
            definitions = get_effective_definitions(session, category.id)
            mappings = _map_candidate_parameters(snapshot.candidate, definitions)
        return ExternalMapResponse(
            snapshot_id=snapshot.snapshot_id,
            provider=snapshot.provider,
            external_id=snapshot.candidate.external_id,
            category_id=category_id,
            parameters=mappings,
        )

    def _resolve_manufacturer(self, manufacturer_id: str | None, external_name: str | None) -> str:
        if manufacturer_id:
            with self.db.session() as session:
                manufacturer = session.get(Manufacturer, manufacturer_id)
                if manufacturer is None:
                    raise NotFoundError("Manufacturer not found", code="manufacturer_not_found")
                if manufacturer.status != "active":
                    raise ConflictError(
                        "manufacturer_disabled", "Parts must use an active manufacturer"
                    )
                return manufacturer.id
        if not external_name:
            raise DomainValidationError(
                "The external candidate has no manufacturer", code="external_field_empty"
            )
        normalized = _normalize_manufacturer_name(external_name)
        with self.db.session() as session:
            manufacturer = session.scalar(
                select(Manufacturer).where(Manufacturer.normalized_name == normalized)
            )
            if manufacturer is None:
                raise DomainValidationError(
                    "Create or select a local manufacturer before applying the external "
                    "manufacturer",
                    code="manufacturer_required",
                    details={"external_manufacturer": external_name},
                )
            if manufacturer.status != "active":
                raise ConflictError(
                    "manufacturer_disabled", "Parts must use an active manufacturer"
                )
            return manufacturer.id

    def _suggested_manufacturer_id(self, external_name: str | None) -> str | None:
        if not external_name:
            return None
        normalized = _normalize_manufacturer_name(external_name)
        with self.db.session() as session:
            return session.scalar(
                select(Manufacturer.id).where(
                    Manufacturer.normalized_name == normalized,
                    Manufacturer.status == "active",
                )
            )

    def compare(self, part_id: str, snapshot_id: str) -> ExternalCompareResponse:
        snapshot = self._get_snapshot(snapshot_id)
        candidate = snapshot.candidate
        part = PartService(self.db).get_part(part_id)
        with self.db.session() as session:
            definitions = self._effective_definitions(session, part.category_id)
            local_values = {param.definition_id: param for param in part.parameters}
            mappings = _map_candidate_parameters(candidate, definitions, local_values)
            suggested_manufacturer_id = None
            if candidate.manufacturer:
                normalized = _normalize_manufacturer_name(candidate.manufacturer)
                suggested_manufacturer_id = session.scalar(
                    select(Manufacturer.id).where(
                        Manufacturer.normalized_name == normalized,
                        Manufacturer.status == "active",
                    )
                )
        fields = _compare_fields(part, candidate)
        duplicates = []
        if suggested_manufacturer_id and candidate.mpn:
            duplicates = PartService(self.db).duplicate_candidates(
                manufacturer_id=suggested_manufacturer_id,
                mpn=candidate.mpn,
                exclude_part_id=part.id,
            )
        return ExternalCompareResponse(
            part_id=part.id,
            snapshot_id=snapshot.snapshot_id,
            provider=candidate.provider,
            external_id=candidate.external_id,
            source_url=candidate.product_url,
            queried_at=candidate.queried_at,
            revision=part.revision,
            fields=fields,
            parameters=mappings,
            duplicate_candidates=duplicates,
            candidate=candidate,
            suggested_manufacturer_id=suggested_manufacturer_id,
        )

    def apply(
        self, ctx: ServiceContext, part_id: str, payload: ExternalApplyRequest
    ) -> ExternalApplyResponse:
        snapshot = self._get_snapshot(payload.snapshot_id)
        candidate = snapshot.candidate
        part = PartService(self.db).get_part(part_id)
        with self.db.session() as session:
            definitions = self._effective_definitions(session, part.category_id)
            local_values = {param.definition_id: param for param in part.parameters}
            mappings = _map_candidate_parameters(candidate, definitions, local_values)
        fields = {item.field: item for item in _compare_fields(part, candidate)}
        selected_fields = list(dict.fromkeys(payload.fields))
        update_kwargs: dict[str, Any] = {"revision": payload.revision}
        applied_fields: list[str] = []
        for field_name in selected_fields:
            info = fields.get(field_name)
            if info is None:
                raise DomainValidationError(
                    f"Field {field_name!r} cannot be updated from external data",
                    code="external_field_not_allowed",
                )
            if not info.selectable:
                raise DomainValidationError(
                    "The external value for this field is empty; local data is not overwritten "
                    "with blank values",
                    code="external_field_empty",
                    details={"field": field_name},
                )
            if field_name == "name":
                update_kwargs["name"] = candidate.name
            elif field_name == "manufacturer":
                update_kwargs["manufacturer_id"] = self._resolve_manufacturer(
                    payload.manufacturer_id, candidate.manufacturer
                )
            elif field_name == "mpn":
                update_kwargs["mpn"] = candidate.mpn
            elif field_name == "package":
                update_kwargs["package"] = candidate.package
            elif field_name == "description":
                update_kwargs["description"] = candidate.description
            applied_fields.append(field_name)

        parameter_indexes = list(dict.fromkeys(payload.parameter_indexes))
        if parameter_indexes:
            merged: dict[str, ParameterValueInput] = {}
            for param in part.parameters:
                if param.value is None:
                    continue
                if param.data_type == "number":
                    merged[param.definition_id] = ParameterValueInput(
                        definition_id=param.definition_id,
                        value=str(param.value),
                        unit=param.base_unit if param.unit_family else None,
                    )
                elif param.data_type == "boolean":
                    merged[param.definition_id] = ParameterValueInput(
                        definition_id=param.definition_id,
                        value=bool(param.value),
                    )
                else:
                    merged[param.definition_id] = ParameterValueInput(
                        definition_id=param.definition_id, value=str(param.value)
                    )
            for index in parameter_indexes:
                if index < 0 or index >= len(mappings):
                    raise DomainValidationError(
                        "Invalid external parameter selection",
                        code="external_parameter_invalid",
                        details={"candidate_index": index},
                    )
                mapping = mappings[index]
                if mapping.definition_id is None:
                    raise DomainValidationError(
                        "The selected external parameter does not map to a parameter template",
                        code="external_parameter_not_mapped",
                        details={"candidate_index": index},
                    )
                if not mapping.selectable:
                    raise DomainValidationError(
                        mapping.reason or "The selected external parameter cannot be applied",
                        code="external_parameter_not_applicable",
                        details={
                            "candidate_index": index,
                            "status": mapping.status,
                        },
                    )
                if mapping.local_data_type == "boolean":
                    value_input = ParameterValueInput(
                        definition_id=mapping.definition_id,
                        value=mapping.converted_value == "true",
                    )
                else:
                    value_input = ParameterValueInput(
                        definition_id=mapping.definition_id,
                        value=mapping.converted_value or "",
                        unit=mapping.unit if mapping.local_data_type == "number" else None,
                    )
                merged[mapping.definition_id] = value_input
                applied_fields.append(f"parameters:{mapping.candidate_key}")

        if not selected_fields and not parameter_indexes:
            raise DomainValidationError(
                "Select at least one field or parameter to apply",
                code="external_nothing_selected",
            )
        if parameter_indexes:
            update_kwargs["parameters"] = list(merged.values())
        update = PartUpdate(**update_kwargs)
        source = ExternalSourceRecordInput(
            provider=candidate.provider,
            external_id=candidate.external_id,
            source_url=candidate.product_url,
            queried_at=candidate.queried_at,
            action="update",
            applied_fields=applied_fields,
        )
        detail = PartService(self.db).update_part(ctx, part_id, update, external_source=source)
        record = self._latest_source(part_id, candidate.provider, candidate.external_id)
        return ExternalApplyResponse(part=detail, source=record)

    def create_part_from_candidate(
        self, ctx: ServiceContext, payload: ExternalPartCreateRequest
    ) -> ExternalApplyResponse:
        snapshot = self._get_snapshot(payload.snapshot_id)
        candidate = snapshot.candidate
        applied_fields = self._validate_applied_fields(payload.applied_fields)
        source = ExternalSourceRecordInput(
            provider=candidate.provider,
            external_id=candidate.external_id,
            source_url=candidate.product_url,
            queried_at=candidate.queried_at,
            action="create",
            applied_fields=applied_fields,
        )
        detail = PartService(self.db).create_part(ctx, payload.part, external_source=source)
        record = self._latest_source(
            detail.id, candidate.provider, candidate.external_id, action="create"
        )
        return ExternalApplyResponse(part=detail, source=record)

    @staticmethod
    def _validate_applied_fields(fields: list[str]) -> list[str]:
        cleaned: list[str] = []
        for field in fields:
            value = field.strip()
            if not value or len(value) > 100 or any(ord(char) < 32 for char in value):
                raise DomainValidationError(
                    "Invalid applied_fields entry", code="invalid_applied_fields"
                )
            cleaned.append(value)
        if len(cleaned) > 100:
            raise DomainValidationError(
                "Too many applied_fields entries", code="invalid_applied_fields"
            )
        return list(dict.fromkeys(cleaned))

    def _latest_source(
        self,
        part_id: str,
        provider: str,
        external_id: str,
        *,
        action: str | None = None,
    ) -> PartExternalSourceView:
        with self.db.session() as session:
            statement = select(ExternalDataRecord).where(
                ExternalDataRecord.part_id == part_id,
                ExternalDataRecord.provider == provider,
                ExternalDataRecord.external_id == external_id,
            )
            if action is not None:
                statement = statement.where(ExternalDataRecord.action == action)
            record = session.scalar(
                statement.order_by(
                    ExternalDataRecord.applied_at.desc(), ExternalDataRecord.id.desc()
                ).limit(1)
            )
            if record is None:
                raise NotFoundError("External source record not found")
            username = (
                session.scalar(select(User.username).where(User.id == record.applied_by))
                if record.applied_by
                else None
            )
            return PartExternalSourceView(
                id=record.id,
                part_id=record.part_id,
                provider=record.provider,
                external_id=record.external_id,
                source_url=record.source_url,
                queried_at=record.queried_at,
                applied_at=record.applied_at,
                applied_by=record.applied_by,
                applied_by_username=username,
                action=record.action,
                applied_fields=list(record.applied_fields_json or []),
            )
