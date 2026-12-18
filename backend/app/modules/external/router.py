from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.api.deps import (
    get_service_context,
    make_protected_router,
    require_permission,
)
from app.core.context import ServiceContext
from app.modules.auth.permissions import PERMISSION_MATERIAL_EDIT, PERMISSION_SYSTEM_ADMIN
from app.modules.external.providers import ProviderQuery
from app.modules.external.schemas import (
    ExternalApplyRequest,
    ExternalApplyResponse,
    ExternalCandidate,
    ExternalCompareRequest,
    ExternalCompareResponse,
    ExternalMapRequest,
    ExternalMapResponse,
    ExternalPartCreateRequest,
    ExternalSearchResponse,
    ProviderConfigUpdate,
    ProviderInfo,
    ProviderTestResult,
)
from app.modules.external.service import ExternalService

read_router = make_protected_router(prefix="/external", tags=["external"])
write_router = APIRouter(
    prefix="/external",
    tags=["external"],
    dependencies=[Depends(require_permission(PERMISSION_MATERIAL_EDIT))],
)
admin_router = APIRouter(
    prefix="/external",
    tags=["external"],
    dependencies=[Depends(require_permission(PERMISSION_SYSTEM_ADMIN))],
)


def _service(request: Request) -> ExternalService:
    return request.app.state.external_service


@read_router.get("/providers", response_model=list[ProviderInfo])
def list_providers(request: Request) -> list[ProviderInfo]:
    return _service(request).list_providers()


@read_router.get("/search", response_model=ExternalSearchResponse)
def search_external(
    request: Request,
    provider: str = Query(min_length=1, max_length=32),
    mpn: str | None = Query(default=None, max_length=200),
    sku: str | None = Query(default=None, max_length=128),
    keyword: str | None = Query(default=None, max_length=200),
    manufacturer: str | None = Query(default=None, max_length=160),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> ExternalSearchResponse:
    return _service(request).search(
        provider,
        ProviderQuery(
            mpn=mpn,
            sku=sku,
            keyword=keyword,
            manufacturer=manufacturer,
            page=page,
            page_size=page_size,
        ),
    )


@read_router.get("/{provider}/items/{external_id}", response_model=ExternalCandidate)
def external_detail(
    provider: str,
    external_id: str,
    request: Request,
) -> ExternalCandidate:
    return _service(request).detail(provider, external_id)


@read_router.post("/map", response_model=ExternalMapResponse)
def map_external_parameters(
    payload: ExternalMapRequest,
    request: Request,
) -> ExternalMapResponse:
    return _service(request).map_parameters(payload.snapshot_id, payload.category_id)


@read_router.post("/compare", response_model=ExternalCompareResponse)
def compare_external_candidate(
    payload: ExternalCompareRequest,
    request: Request,
) -> ExternalCompareResponse:
    return _service(request).compare(payload.part_id, payload.snapshot_id)


@write_router.post("/apply", response_model=ExternalApplyResponse)
def apply_external_candidate(
    payload: ExternalApplyRequest,
    request: Request,
    ctx: Annotated[ServiceContext, Depends(get_service_context)],
) -> ExternalApplyResponse:
    return _service(request).apply(ctx, payload.part_id, payload)


@write_router.post("/parts", response_model=ExternalApplyResponse)
def create_part_from_external(
    payload: ExternalPartCreateRequest,
    request: Request,
    ctx: Annotated[ServiceContext, Depends(get_service_context)],
) -> ExternalApplyResponse:
    return _service(request).create_part_from_candidate(ctx, payload)


@admin_router.patch("/providers/{provider}", response_model=ProviderInfo)
def update_provider_config(
    provider: str,
    payload: ProviderConfigUpdate,
    request: Request,
    ctx: Annotated[ServiceContext, Depends(get_service_context)],
) -> ProviderInfo:
    return _service(request).update_provider(ctx, provider, payload)


@admin_router.post("/providers/{provider}/test", response_model=ProviderTestResult)
def test_provider_connection(
    provider: str,
    request: Request,
    ctx: Annotated[ServiceContext, Depends(get_service_context)],
) -> ProviderTestResult:
    return _service(request).test_provider(ctx, provider)
