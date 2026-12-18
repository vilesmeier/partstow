"""FastAPI dependencies shared by routers."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Query, Request

from app.core.config import Settings
from app.core.context import ServiceContext, get_request_id
from app.core.db import Database
from app.core.errors import ForbiddenError
from app.core.pagination import MAX_PAGE_SIZE, PageParams
from app.core.security import SESSION_COOKIE_NAME
from app.modules.auth.schemas import UserView
from app.modules.auth.scopes import (
    additional_required_token_scopes,
    required_token_scopes,
    token_can_use_permission,
)
from app.modules.auth.service import AuthContext, AuthService

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def get_database(request: Request) -> Database:
    return request.app.state.database


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_auth_service(request: Request) -> AuthService:
    return request.app.state.auth_service


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def build_service_context(request: Request, actor_id: str | None = None) -> ServiceContext:
    return ServiceContext(
        actor_id=actor_id,
        request_id=get_request_id(),
        ip_address=client_ip(request),
    )


def get_auth_context(
    request: Request,
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> AuthContext:
    authorization = request.headers.get("authorization")
    if authorization is not None:
        token_service = request.app.state.token_service
        return token_service.resolve_authorization(authorization)
    cookie = request.cookies.get(SESSION_COOKIE_NAME)
    return auth_service.resolve_session(cookie)


def get_authenticated(
    request: Request,
    auth: Annotated[AuthContext, Depends(get_auth_context)],
) -> AuthContext:
    if auth.auth_method == "token":
        allowed = required_token_scopes(request.method, request.url.path)
        if allowed is None:
            raise ForbiddenError(
                "token_scope_not_allowed",
                "API tokens cannot access this endpoint",
            )
        if allowed and not (auth.token_scopes & allowed):
            raise ForbiddenError(
                "insufficient_scope",
                "API token lacks the required scope",
                details={"required_scopes": sorted(allowed)},
            )
        additional = additional_required_token_scopes(request.method, request.url.path)
        missing_additional = additional - auth.token_scopes
        if missing_additional:
            raise ForbiddenError(
                "insufficient_scope",
                "API token lacks the required scope",
                details={"required_scopes": sorted(missing_additional)},
            )
        return auth
    if request.method in UNSAFE_METHODS:
        csrf = request.headers.get("x-csrf-token")
        if not csrf or csrf != auth.csrf_token:
            raise ForbiddenError("csrf_failed", "Missing or invalid CSRF token")
    return auth


def require_permission(permission: str):
    def dependency(
        auth: Annotated[AuthContext, Depends(get_authenticated)],
    ) -> AuthContext:
        if permission not in auth.user.permissions:
            raise ForbiddenError(
                "permission_denied",
                "You do not have permission to perform this action",
                details={"required_permission": permission},
            )
        if auth.token_id is not None and not token_can_use_permission(
            auth.token_scopes, permission
        ):
            raise ForbiddenError(
                "insufficient_scope",
                "API token lacks the required scope for this permission",
                details={"required_permission": permission},
            )
        return auth

    return dependency


def get_service_context(
    request: Request,
    auth: Annotated[AuthContext, Depends(get_authenticated)],
) -> ServiceContext:
    return build_service_context(request, auth.user.id)


def pagination_params(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=MAX_PAGE_SIZE),
) -> PageParams:
    return PageParams(page=page, page_size=page_size)


def make_protected_router(*, prefix: str, tags: list[str]):
    from fastapi import APIRouter

    return APIRouter(
        prefix=prefix,
        tags=tags,
        dependencies=[Depends(get_authenticated)],
    )


CurrentAuth = Annotated[AuthContext, Depends(get_authenticated)]
CurrentUser = UserView
DatabaseDep = Annotated[Database, Depends(get_database)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
ServiceContextDep = Annotated[ServiceContext, Depends(get_service_context)]
PageDep = Annotated[PageParams, Depends(pagination_params)]
