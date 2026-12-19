from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Header, Query, status

from app.api.deps import (
    DatabaseDep,
    PageDep,
    ServiceContextDep,
    make_protected_router,
    require_permission,
)
from app.core.schemas import Page
from app.modules.auth.permissions import PERMISSION_PURCHASE_WRITE
from app.modules.project.schemas import (
    BomPlanConversionRequest,
    BomPlanConversionResult,
)
from app.modules.purchase.receipt import PurchaseReceiptService
from app.modules.purchase.schemas import (
    LowStockGenerateRequest,
    LowStockGenerationResult,
    PurchaseMergePreview,
    PurchaseMergeRequest,
    PurchaseOrderAdjust,
    PurchaseOrderConfirm,
    PurchaseOrderCreate,
    PurchaseOrderDetail,
    PurchaseOrderDraftUpdate,
    PurchaseOrderFromRequestsCreate,
    PurchaseOrderSummary,
    PurchaseReceiptCreate,
    PurchaseReceiptResult,
    PurchaseRequestCreate,
    PurchaseRequestDetail,
    PurchaseRequestUpdate,
    PurchaseRequestView,
)
from app.modules.purchase.service import PurchaseService

purchase_request_read = make_protected_router(prefix="/purchase-requests", tags=["purchase"])
purchase_request_write = APIRouter(
    prefix="/purchase-requests",
    tags=["purchase"],
    dependencies=[Depends(require_permission(PERMISSION_PURCHASE_WRITE))],
)
purchase_order_read = make_protected_router(prefix="/purchase-orders", tags=["purchase"])
purchase_order_write = APIRouter(
    prefix="/purchase-orders",
    tags=["purchase"],
    dependencies=[Depends(require_permission(PERMISSION_PURCHASE_WRITE))],
)


@purchase_request_read.get("", response_model=Page[PurchaseRequestView])
def list_purchase_requests(
    db: DatabaseDep,
    page: PageDep,
    q: str | None = Query(default=None, max_length=200),
    state: str | None = Query(default=None, max_length=16),
    source_type: str | None = Query(default=None, max_length=16),
    project_id: str | None = Query(default=None, max_length=36),
    bom_version_id: str | None = Query(default=None, max_length=36),
    part_id: str | None = Query(default=None, max_length=36),
    sort: str | None = Query(default=None, max_length=40),
) -> Page[PurchaseRequestView]:
    return PurchaseService(db).list_requests(
        page=page,
        q=q,
        state=state,
        source_type=source_type,
        project_id=project_id,
        bom_version_id=bom_version_id,
        part_id=part_id,
        sort=sort,
    )


@purchase_request_read.get("/{request_id}", response_model=PurchaseRequestDetail)
def get_purchase_request(request_id: str, db: DatabaseDep) -> PurchaseRequestDetail:
    return PurchaseService(db).get_request(request_id)


@purchase_request_read.post("/merge-preview", response_model=PurchaseMergePreview)
def merge_preview(payload: PurchaseMergeRequest, db: DatabaseDep) -> PurchaseMergePreview:
    return PurchaseService(db).merge_preview(request_ids=payload.request_ids, basis=payload.basis)


@purchase_request_write.post(
    "", response_model=PurchaseRequestDetail, status_code=status.HTTP_201_CREATED
)
def create_purchase_request(
    payload: PurchaseRequestCreate, db: DatabaseDep, ctx: ServiceContextDep
) -> PurchaseRequestDetail:
    return PurchaseService(db).create_request(ctx, payload)


@purchase_request_write.patch("/{request_id}", response_model=PurchaseRequestDetail)
def update_purchase_request(
    request_id: str,
    payload: PurchaseRequestUpdate,
    db: DatabaseDep,
    ctx: ServiceContextDep,
) -> PurchaseRequestDetail:
    return PurchaseService(db).update_request(ctx, request_id, payload)


@purchase_request_write.post("/{request_id}/confirm", response_model=PurchaseRequestDetail)
def confirm_purchase_request(
    request_id: str, db: DatabaseDep, ctx: ServiceContextDep
) -> PurchaseRequestDetail:
    return PurchaseService(db).confirm_request(ctx, request_id)


@purchase_request_write.post("/{request_id}/cancel", response_model=PurchaseRequestDetail)
def cancel_purchase_request(
    request_id: str, db: DatabaseDep, ctx: ServiceContextDep
) -> PurchaseRequestDetail:
    return PurchaseService(db).cancel_request(ctx, request_id)


@purchase_request_write.post(
    "/from-low-stock",
    response_model=LowStockGenerationResult,
    status_code=status.HTTP_201_CREATED,
)
def create_low_stock_requests(
    payload: LowStockGenerateRequest,
    db: DatabaseDep,
    ctx: ServiceContextDep,
) -> LowStockGenerationResult:
    return PurchaseService(db).generate_low_stock_requests(ctx, payload)


@purchase_request_write.post(
    "/from-shortage-plan",
    response_model=BomPlanConversionResult,
    status_code=status.HTTP_201_CREATED,
)
def create_plan_shortage_requests(
    payload: BomPlanConversionRequest,
    db: DatabaseDep,
    ctx: ServiceContextDep,
) -> BomPlanConversionResult:
    return PurchaseService(db).create_requests_from_plan(ctx, payload)


@purchase_order_read.get("", response_model=Page[PurchaseOrderSummary])
def list_purchase_orders(
    db: DatabaseDep,
    page: PageDep,
    q: str | None = Query(default=None, max_length=200),
    state: str | None = Query(default=None, max_length=32),
    supplier_id: str | None = Query(default=None, max_length=36),
    part_id: str | None = Query(default=None, max_length=36),
    ordered_from: datetime | None = Query(default=None),
    ordered_to: datetime | None = Query(default=None),
    sort: str | None = Query(default=None, max_length=40),
) -> Page[PurchaseOrderSummary]:
    return PurchaseService(db).list_orders(
        page=page,
        q=q,
        state=state,
        supplier_id=supplier_id,
        part_id=part_id,
        ordered_from=ordered_from,
        ordered_to=ordered_to,
        sort=sort,
    )


@purchase_order_read.get("/{order_id}", response_model=PurchaseOrderDetail)
def get_purchase_order(order_id: str, db: DatabaseDep) -> PurchaseOrderDetail:
    return PurchaseService(db).get_order(order_id)


@purchase_order_write.post(
    "", response_model=PurchaseOrderDetail, status_code=status.HTTP_201_CREATED
)
def create_purchase_order(
    payload: PurchaseOrderCreate, db: DatabaseDep, ctx: ServiceContextDep
) -> PurchaseOrderDetail:
    return PurchaseService(db).create_order_draft(ctx, payload)


@purchase_order_write.post(
    "/from-requests",
    response_model=PurchaseOrderDetail,
    status_code=status.HTTP_201_CREATED,
)
def create_purchase_order_from_requests(
    payload: PurchaseOrderFromRequestsCreate,
    db: DatabaseDep,
    ctx: ServiceContextDep,
) -> PurchaseOrderDetail:
    return PurchaseService(db).create_order_from_requests(ctx, payload)


@purchase_order_write.patch("/{order_id}", response_model=PurchaseOrderDetail)
def update_purchase_order(
    order_id: str,
    payload: PurchaseOrderDraftUpdate,
    db: DatabaseDep,
    ctx: ServiceContextDep,
) -> PurchaseOrderDetail:
    return PurchaseService(db).update_draft_order(ctx, order_id, payload)


@purchase_order_write.post("/{order_id}/confirm", response_model=PurchaseOrderDetail)
def confirm_purchase_order(
    order_id: str,
    payload: PurchaseOrderConfirm,
    db: DatabaseDep,
    ctx: ServiceContextDep,
) -> PurchaseOrderDetail:
    return PurchaseService(db).confirm_order(ctx, order_id, payload)


@purchase_order_write.post("/{order_id}/cancel", response_model=PurchaseOrderDetail)
def cancel_purchase_order(
    order_id: str, db: DatabaseDep, ctx: ServiceContextDep
) -> PurchaseOrderDetail:
    return PurchaseService(db).cancel_order(ctx, order_id)


@purchase_order_write.post("/{order_id}/close", response_model=PurchaseOrderDetail)
def close_purchase_order(
    order_id: str, db: DatabaseDep, ctx: ServiceContextDep
) -> PurchaseOrderDetail:
    return PurchaseService(db).close_order(ctx, order_id)


@purchase_order_write.post("/{order_id}/adjust", response_model=PurchaseOrderDetail)
def adjust_purchase_order(
    order_id: str,
    payload: PurchaseOrderAdjust,
    db: DatabaseDep,
    ctx: ServiceContextDep,
) -> PurchaseOrderDetail:
    return PurchaseService(db).adjust_order(ctx, order_id, payload)


@purchase_order_write.post("/{order_id}/receipts", response_model=PurchaseReceiptResult)
def confirm_purchase_receipt(
    order_id: str,
    payload: PurchaseReceiptCreate,
    db: DatabaseDep,
    ctx: ServiceContextDep,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=200),
) -> PurchaseReceiptResult:
    return PurchaseReceiptService(db).confirm_receipt(
        ctx, order_id, payload, idempotency_key=idempotency_key
    )
