from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from app.api.deps import get_service_context, require_permission
from app.core.context import ServiceContext
from app.core.pagination import PageParams
from app.models import AppSetting
from app.modules.audit.service import AuditService, record_audit
from app.modules.auth.permissions import PERMISSION_SYSTEM_ADMIN
from app.modules.mcp.server import MCP_SETTING_KEY, mcp_is_enabled
from app.modules.system.service import get_setting_value


class McpSettingsUpdate(BaseModel):
    enabled: bool


class McpRecentAudit(BaseModel):
    id: str
    actor_id: str | None
    action: str
    target_id: str | None
    result: str
    summary: str | None
    request_id: str | None
    occurred_at: datetime


class McpStatusView(BaseModel):
    enabled: bool
    environment_default_enabled: bool
    endpoint: str
    transport: str
    authentication: str
    oauth_note: str
    tools: list[dict[str, Any]]
    resources: list[dict[str, Any]]
    prompts: list[dict[str, Any]]
    limits: dict[str, Any]
    recent_audit: list[McpRecentAudit]


router = APIRouter(
    prefix="/mcp",
    tags=["mcp"],
    dependencies=[Depends(require_permission(PERMISSION_SYSTEM_ADMIN))],
)


@router.get("/status", response_model=McpStatusView)
def get_mcp_status(request: Request) -> McpStatusView:
    settings = request.app.state.settings
    database = request.app.state.database
    runtime = request.app.state.mcp_runtime
    audit_page = AuditService(database).list(
        page=PageParams(1, 20),
        target_type="mcp",
    )
    recent = [
        McpRecentAudit(
            id=item["id"],
            actor_id=item["actor_id"],
            action=item["action"],
            target_id=item["target_id"],
            result=item["result"],
            summary=item["summary"],
            request_id=item["request_id"],
            occurred_at=item["occurred_at"],
        )
        for item in audit_page.items
    ]
    return McpStatusView(
        enabled=mcp_is_enabled(database, settings),
        environment_default_enabled=settings.mcp_enabled,
        endpoint=settings.base_url.rstrip("/") + "/mcp",
        transport="Streamable HTTP (stateless JSON response)",
        authentication="Authorization: Bearer <PartStow API Token>",
        oauth_note=(
            "Custom Bearer API Token authentication is supported. A full OAuth authorization "
            "server/discovery flow is not implemented, so OAuth-only MCP clients need a gateway "
            "or future OAuth support. Do not expose this endpoint anonymously. Real Authelia/IdP "
            "client compatibility must be validated in the target environment."
        ),
        tools=runtime.tools,
        resources=runtime.resources,
        prompts=runtime.prompts,
        limits={
            "rate_limit_per_minute": settings.mcp_rate_limit_per_minute,
            "max_concurrency": settings.mcp_max_concurrency,
            "max_request_body_bytes": settings.mcp_max_request_body_bytes,
            "max_page_size": 50,
        },
        recent_audit=recent,
    )


@router.patch("/settings", response_model=McpStatusView)
def update_mcp_settings(
    payload: McpSettingsUpdate,
    request: Request,
    ctx: Annotated[ServiceContext, Depends(get_service_context)],
) -> McpStatusView:
    database = request.app.state.database

    def operation(session) -> None:  # type: ignore[no-untyped-def]
        row = session.get(AppSetting, MCP_SETTING_KEY)
        current = (
            dict(row.value_json) if row is not None and isinstance(row.value_json, dict) else {}
        )
        previous = get_setting_value(session, MCP_SETTING_KEY, {})
        current["enabled"] = payload.enabled
        if row is None:
            session.add(AppSetting(key=MCP_SETTING_KEY, value_json=current))
        else:
            row.value_json = current
        record_audit(
            session,
            ctx,
            action="mcp.settings.update",
            target_type="settings",
            target_id=MCP_SETTING_KEY,
            summary=f"MCP server {'enabled' if payload.enabled else 'disabled'}",
            details={
                "enabled": payload.enabled,
                "previous": previous.get("enabled") if isinstance(previous, dict) else None,
            },
        )

    database.run_write(operation)
    return get_mcp_status(request)
