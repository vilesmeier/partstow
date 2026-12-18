from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.responses import RedirectResponse

from app.api.deps import (
    build_service_context,
    client_ip,
    get_auth_service,
    get_authenticated,
    get_service_context,
    make_protected_router,
)
from app.core.context import ServiceContext, get_request_id
from app.core.errors import NotFoundError
from app.core.security import OIDC_STATE_COOKIE_NAME, SESSION_COOKIE_NAME
from app.modules.auth.oidc import OidcFlowError, OidcService
from app.modules.auth.schemas import AuthMe, LoginRequest, LoginResult, PasswordChange
from app.modules.auth.service import AuthContext, AuthService, SessionIssue

logger = logging.getLogger("partstow.auth")

public_router = APIRouter(prefix="/auth", tags=["auth"])
protected_router = make_protected_router(prefix="/auth", tags=["auth"])


def _set_session_cookie(response: Response, issue: SessionIssue, request: Request) -> None:
    settings = request.app.state.settings
    max_age = max(1, int((issue.expires_at - datetime.now(UTC)).total_seconds()))
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=issue.cookie_value,
        max_age=max_age,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def _clear_session_cookie(response: Response, request: Request) -> None:
    settings = request.app.state.settings
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        secure=settings.cookie_secure,
        httponly=True,
        samesite="lax",
    )


def _set_oidc_state_cookie(response: Response, value: str, request: Request) -> None:
    response.set_cookie(
        key=OIDC_STATE_COOKIE_NAME,
        value=value,
        max_age=600,
        httponly=True,
        secure=request.app.state.settings.cookie_secure,
        samesite="lax",
        path="/api/v1/auth/oidc",
    )


def _clear_oidc_state_cookie(response: Response, request: Request) -> None:
    response.delete_cookie(
        key=OIDC_STATE_COOKIE_NAME,
        path="/api/v1/auth/oidc",
        secure=request.app.state.settings.cookie_secure,
        httponly=True,
        samesite="lax",
    )


@public_router.post("/local/login", response_model=LoginResult)
def local_login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> LoginResult:
    result, issue = auth_service.login_local(
        payload.username,
        payload.password,
        ip_address=client_ip(request),
        request_id=get_request_id(),
    )
    _set_session_cookie(response, issue, request)
    return result


@public_router.get("/oidc/start", include_in_schema=True)
def oidc_start(request: Request) -> RedirectResponse:
    oidc_service: OidcService = request.app.state.oidc_service
    if not oidc_service.enabled:
        raise NotFoundError("OIDC is not enabled", code="oidc_disabled")
    try:
        result = oidc_service.begin_login()
    except OidcFlowError as exc:
        logger.warning("oidc_start_failed", extra={"code": exc.code})
        raise NotFoundError("OIDC is not available", code=exc.code) from exc
    response = RedirectResponse(result.authorization_url, status_code=302)
    _set_oidc_state_cookie(response, result.state_cookie_value, request)
    return response


@public_router.get("/oidc/callback")
def oidc_callback(
    request: Request,
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
) -> RedirectResponse:
    oidc_service: OidcService = request.app.state.oidc_service
    if not oidc_service.enabled:
        raise NotFoundError("OIDC is not enabled", code="oidc_disabled")
    login_url = request.app.state.settings.base_url + "/login"
    if error:
        response = RedirectResponse(
            login_url + "?" + urlencode({"oidc_error": "oidc_authorization_denied"}),
            status_code=302,
        )
        _clear_oidc_state_cookie(response, request)
        return response
    try:
        result = oidc_service.handle_callback(
            code=code,
            state=state,
            state_cookie=request.cookies.get(OIDC_STATE_COOKIE_NAME),
            ip_address=client_ip(request),
            request_id=get_request_id(),
        )
    except OidcFlowError as exc:
        logger.warning(
            "oidc_callback_failed",
            extra={"code": exc.code},
        )
        response = RedirectResponse(
            login_url + "?" + urlencode({"oidc_error": exc.code}),
            status_code=302,
        )
        _clear_oidc_state_cookie(response, request)
        return response
    response = RedirectResponse(request.app.state.settings.base_url + "/", status_code=302)
    _set_session_cookie(response, result.issue, request)
    _clear_oidc_state_cookie(response, request)
    return response


@protected_router.get("/me", response_model=AuthMe)
def me(auth: Annotated[AuthContext, Depends(get_authenticated)]) -> AuthMe:
    return AuthMe(
        user=auth.user,
        csrf_token=auth.csrf_token,
        auth_method=auth.auth_method,
        token_scopes=sorted(auth.token_scopes) if auth.token_id else None,
    )


@protected_router.post("/logout")
def logout(
    request: Request,
    response: Response,
    auth: Annotated[AuthContext, Depends(get_authenticated)],
) -> dict[str, str | None]:
    auth_service: AuthService = request.app.state.auth_service
    context = build_service_context(request, auth.user.id)
    auth_service.logout(auth, context)
    _clear_session_cookie(response, request)
    logout_url = None
    if auth.auth_method == "oidc":
        logout_url = request.app.state.oidc_service.end_session_url()
    return {"logout_url": logout_url}


@protected_router.post("/password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    payload: PasswordChange,
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
    auth: Annotated[AuthContext, Depends(get_authenticated)],
    ctx: Annotated[ServiceContext, Depends(get_service_context)],
) -> Response:
    auth_service.change_password(auth, ctx, payload)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
