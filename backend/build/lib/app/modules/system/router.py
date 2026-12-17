from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status

from app.api.deps import (
    PageDep,
    get_auth_service,
    get_database,
    get_service_context,
    require_permission,
)
from app.core.context import ServiceContext
from app.core.db import Database
from app.core.schemas import Page
from app.modules.audit.service import AuditService
from app.modules.auth.permissions import PERMISSION_SYSTEM_ADMIN
from app.modules.auth.schemas import UserCreate, UserUpdate, UserView
from app.modules.auth.service import AuthService
from app.modules.system.schemas import (
    AuditLogView,
    PublicMeta,
    SettingsUpdate,
    SystemStatus,
)
from app.modules.system.service import SystemService

public_router = APIRouter(tags=["system"])
admin_router = APIRouter(
    tags=["system"],
    dependencies=[Depends(require_permission(PERMISSION_SYSTEM_ADMIN))],
)


@public_router.get("/health/live")
def health_live() -> dict[str, str]:
    return {"status": "ok"}


@public_router.get("/health/ready")
def health_ready(request: Request) -> dict[str, object]:
    service = SystemService(request.app.state.database, request.app.state.settings)
    return {"status": "ok", "checks": service.check_ready()}


@public_router.get("/meta", response_model=PublicMeta)
def public_meta(request: Request) -> PublicMeta:
    service = SystemService(request.app.state.database, request.app.state.settings)
    return service.public_meta()


@admin_router.get("/settings", response_model=SystemStatus)
def get_settings_status(request: Request) -> SystemStatus:
    service = SystemService(request.app.state.database, request.app.state.settings)
    return service.admin_status()


@admin_router.patch("/settings", response_model=SystemStatus)
def patch_settings(
    payload: SettingsUpdate,
    request: Request,
    ctx: Annotated[ServiceContext, Depends(get_service_context)],
) -> SystemStatus:
    service = SystemService(request.app.state.database, request.app.state.settings)
    return service.update_settings(ctx, payload)


@admin_router.get("/users", response_model=Page[UserView])
def list_users(
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
    page: PageDep,
    q: str | None = Query(default=None, max_length=120),
    status_filter: str | None = Query(default=None, alias="status"),
    sort: str | None = Query(default=None, max_length=40),
) -> Page[UserView]:
    return auth_service.list_users(page=page, q=q, status=status_filter, sort=sort)


@admin_router.post("/users", response_model=UserView, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate,
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
    ctx: Annotated[ServiceContext, Depends(get_service_context)],
) -> UserView:
    return auth_service.create_local_user(ctx, payload)


@admin_router.patch("/users/{user_id}", response_model=UserView)
def update_user(
    user_id: str,
    payload: UserUpdate,
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
    ctx: Annotated[ServiceContext, Depends(get_service_context)],
) -> UserView:
    return auth_service.update_user(ctx, user_id, payload)


@admin_router.get("/audit-logs", response_model=Page[AuditLogView])
def list_audit_logs(
    db: Annotated[Database, Depends(get_database)],
    page: PageDep,
    action: str | None = Query(default=None, max_length=100),
    actor_id: str | None = Query(default=None, max_length=36),
    target_type: str | None = Query(default=None, max_length=64),
    target_id: str | None = Query(default=None, max_length=64),
    result: str | None = Query(default=None, pattern="^(success|failure)$"),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    sort: str | None = Query(default=None, max_length=40),
) -> Page[AuditLogView]:
    return AuditService(db).list(
        page=page,
        action=action,
        actor_id=actor_id,
        target_type=target_type,
        target_id=target_id,
        result=result,
        date_from=date_from,
        date_to=date_to,
        sort=sort,
    )
