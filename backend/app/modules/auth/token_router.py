from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.api.deps import get_authenticated, get_service_context
from app.core.context import ServiceContext
from app.modules.auth.schemas import ApiTokenCreate, ApiTokenCreated, ApiTokenView
from app.modules.auth.service import AuthContext

router = APIRouter(
    prefix="/api-tokens",
    tags=["api-tokens"],
    dependencies=[Depends(get_authenticated)],
)


def _service(request: Request):  # type: ignore[no-untyped-def]
    return request.app.state.token_service


@router.get("", response_model=list[ApiTokenView])
def list_api_tokens(
    request: Request,
    auth: Annotated[AuthContext, Depends(get_authenticated)],
    all_tokens: bool = Query(default=False, alias="all"),
    user_id: str | None = Query(default=None, max_length=36),
) -> list[ApiTokenView]:
    return _service(request).list_tokens(auth, all_tokens=all_tokens, user_id=user_id)


@router.post("", response_model=ApiTokenCreated)
def create_api_token(
    payload: ApiTokenCreate,
    request: Request,
    auth: Annotated[AuthContext, Depends(get_authenticated)],
    ctx: Annotated[ServiceContext, Depends(get_service_context)],
) -> ApiTokenCreated:
    return _service(request).create_token(ctx, auth, payload)


@router.post("/{token_id}/revoke", response_model=ApiTokenView)
def revoke_api_token(
    token_id: str,
    request: Request,
    auth: Annotated[AuthContext, Depends(get_authenticated)],
    ctx: Annotated[ServiceContext, Depends(get_service_context)],
) -> ApiTokenView:
    return _service(request).revoke_token(ctx, auth, token_id)
