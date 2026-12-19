from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status

from app.api.deps import (
    CurrentAuth,
    PageDep,
    get_authenticated,
    get_service_context,
    require_permission,
)
from app.core.context import ServiceContext
from app.core.schemas import Page
from app.modules.ai.schemas import (
    AiBomDiffSummaryRequest,
    AiBomItemCandidateRequest,
    AiBomShortageSummaryRequest,
    AiBomSummaryResponse,
    AiCompareSummaryRequest,
    AiCompareSummaryResponse,
    AiConnectionTestResult,
    AiDatasheetParseRequest,
    AiExtractionApplyRequest,
    AiExtractionCandidateUpdate,
    AiExtractionCandidateView,
    AiImportSummaryRequest,
    AiJobDetail,
    AiJobView,
    AiPartCandidateRequest,
    AiProviderConfigUpdate,
    AiProviderInfo,
    AiPublicInfo,
    AiSearchRequest,
    AiSearchResponse,
)
from app.modules.ai.service import AiService
from app.modules.auth.permissions import (
    PERMISSION_BOM_WRITE,
    PERMISSION_MATERIAL_EDIT,
    PERMISSION_SYSTEM_ADMIN,
)
from app.modules.material.schemas import PartDetail

router = APIRouter(prefix="/ai", tags=["ai"])


def _service(request: Request) -> AiService:
    return request.app.state.ai_service


def _is_admin(auth: CurrentAuth) -> bool:
    return PERMISSION_SYSTEM_ADMIN in auth.user.permissions


@router.get(
    "/config",
    response_model=AiProviderInfo,
    dependencies=[Depends(require_permission(PERMISSION_SYSTEM_ADMIN))],
)
def get_ai_config(request: Request) -> AiProviderInfo:
    return _service(request).provider_info()


@router.get(
    "/info",
    response_model=AiPublicInfo,
    dependencies=[Depends(get_authenticated)],
)
def get_ai_public_info(request: Request) -> AiPublicInfo:
    return _service(request).public_info()


@router.patch(
    "/config",
    response_model=AiProviderInfo,
    dependencies=[Depends(require_permission(PERMISSION_SYSTEM_ADMIN))],
)
def update_ai_config(
    payload: AiProviderConfigUpdate,
    request: Request,
    ctx: Annotated[ServiceContext, Depends(get_service_context)],
) -> AiProviderInfo:
    return _service(request).update_provider_config(ctx, payload)


@router.post(
    "/config/test",
    response_model=AiConnectionTestResult,
    dependencies=[Depends(require_permission(PERMISSION_SYSTEM_ADMIN))],
)
def test_ai_connection(
    request: Request,
    ctx: Annotated[ServiceContext, Depends(get_service_context)],
) -> AiConnectionTestResult:
    return _service(request).test_connection(ctx)


@router.get("/jobs", response_model=Page[AiJobView])
def list_ai_jobs(
    request: Request,
    auth: CurrentAuth,
    page: PageDep,
    kind: str | None = Query(default=None, max_length=32),
    status_filter: str | None = Query(default=None, alias="status", max_length=16),
) -> Page[AiJobView]:
    return _service(request).list_jobs(
        page=page,
        kind=kind,
        status=status_filter,
        actor_id=auth.user.id,
        is_admin=_is_admin(auth),
    )


@router.get("/jobs/{job_id}", response_model=AiJobDetail)
def get_ai_job(job_id: str, request: Request, auth: CurrentAuth) -> AiJobDetail:
    return _service(request).get_job(job_id, actor_id=auth.user.id, is_admin=_is_admin(auth))


@router.post(
    "/part-candidates",
    response_model=AiJobView,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(require_permission(PERMISSION_MATERIAL_EDIT))],
)
def create_part_candidate_job(
    payload: AiPartCandidateRequest,
    request: Request,
    ctx: Annotated[ServiceContext, Depends(get_service_context)],
) -> AiJobView:
    return _service(request).create_part_candidate_job(ctx, payload)


@router.post(
    "/datasheets/parse",
    response_model=AiJobView,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(require_permission(PERMISSION_MATERIAL_EDIT))],
)
def create_datasheet_job(
    payload: AiDatasheetParseRequest,
    request: Request,
    ctx: Annotated[ServiceContext, Depends(get_service_context)],
) -> AiJobView:
    return _service(request).create_datasheet_job(ctx, payload)


@router.get("/extractions", response_model=Page[AiExtractionCandidateView])
def list_extraction_candidates(
    request: Request,
    page: PageDep,
    part_id: str | None = Query(default=None, max_length=36),
    job_id: str | None = Query(default=None, max_length=36),
    status_filter: str | None = Query(default=None, alias="status", max_length=16),
) -> Page[AiExtractionCandidateView]:
    return _service(request).list_candidates(
        page=page, part_id=part_id, job_id=job_id, status=status_filter
    )


@router.patch(
    "/extractions/{candidate_id}",
    response_model=AiExtractionCandidateView,
    dependencies=[Depends(require_permission(PERMISSION_MATERIAL_EDIT))],
)
def update_extraction_candidate(
    candidate_id: str,
    payload: AiExtractionCandidateUpdate,
    request: Request,
    ctx: Annotated[ServiceContext, Depends(get_service_context)],
) -> AiExtractionCandidateView:
    return _service(request).update_candidate(ctx, candidate_id, payload)


@router.post(
    "/extractions/apply",
    response_model=PartDetail,
    dependencies=[Depends(require_permission(PERMISSION_MATERIAL_EDIT))],
)
def apply_extraction_candidates(
    payload: AiExtractionApplyRequest,
    request: Request,
    ctx: Annotated[ServiceContext, Depends(get_service_context)],
) -> PartDetail:
    return _service(request).apply_candidates(ctx, payload)


@router.post("/search", response_model=AiSearchResponse)
def natural_language_search(
    payload: AiSearchRequest,
    request: Request,
    auth: CurrentAuth,
    ctx: Annotated[ServiceContext, Depends(get_service_context)],
) -> AiSearchResponse:
    return _service(request).nl_search(
        ctx,
        payload,
        token_scopes=auth.token_scopes if auth.auth_method == "token" else None,
    )


@router.post("/compare-summary", response_model=AiCompareSummaryResponse)
def compare_summary(
    payload: AiCompareSummaryRequest,
    request: Request,
    ctx: Annotated[ServiceContext, Depends(get_service_context)],
) -> AiCompareSummaryResponse:
    return _service(request).compare_summary(ctx, payload)


@router.post("/bom-diff-summary", response_model=AiBomSummaryResponse)
def bom_diff_summary(
    payload: AiBomDiffSummaryRequest,
    request: Request,
    ctx: Annotated[ServiceContext, Depends(get_service_context)],
) -> AiBomSummaryResponse:
    return _service(request).bom_diff_summary(ctx, payload)


@router.post("/bom-shortage-summary", response_model=AiBomSummaryResponse)
def bom_shortage_summary(
    payload: AiBomShortageSummaryRequest,
    request: Request,
    ctx: Annotated[ServiceContext, Depends(get_service_context)],
) -> AiBomSummaryResponse:
    return _service(request).bom_shortage_summary(ctx, payload)


@router.post("/import-summary", response_model=AiBomSummaryResponse)
def import_summary(
    payload: AiImportSummaryRequest,
    request: Request,
    ctx: Annotated[ServiceContext, Depends(get_service_context)],
) -> AiBomSummaryResponse:
    return _service(request).import_summary(ctx, payload)


@router.post(
    "/bom-item-candidates",
    dependencies=[Depends(require_permission(PERMISSION_BOM_WRITE))],
)
def create_bom_item_candidate_job(
    payload: AiBomItemCandidateRequest,
    request: Request,
    ctx: Annotated[ServiceContext, Depends(get_service_context)],
) -> AiJobView:
    return _service(request).bom_item_candidate_job(ctx, payload)
