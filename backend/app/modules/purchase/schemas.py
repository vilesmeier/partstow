from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.modules.project.schemas import ShortageBasis

PurchaseRequestSourceType = Literal["manual", "shortage", "low_stock"]
PurchaseRequestState = Literal["open", "confirmed", "cancelled"]
PurchaseOrderState = Literal[
    "draft",
    "ordered",
    "partially_received",
    "received",
    "cancelled",
    "closed_partial",
]
ReceiptDisposition = Literal["qualified", "quarantine", "rejected"]


class PurchaseRequestCreate(BaseModel):
    part_id: str = Field(min_length=1, max_length=36)
    quantity: str = Field(min_length=1, max_length=64)
    notes: str | None = Field(default=None, max_length=2000)


class PurchaseRequestUpdate(BaseModel):
    quantity: str | None = Field(default=None, min_length=1, max_length=64)
    notes: str | None = Field(default=None, max_length=2000)


class PurchaseRequestView(BaseModel):
    id: str
    part_id: str
    part_internal_code: str
    part_name: str
    part_base_unit: str
    part_quantity_scale: int
    source_type: PurchaseRequestSourceType
    state: PurchaseRequestState
    project_id: str | None
    project_code: str | None
    project_name: str | None
    bom_version_id: str | None
    bom_version: str | None
    bom_code: str | None
    bom_name: str | None
    planned_quantity: int | None
    basis: ShortageBasis | None
    source_demand_qty: str
    requested_qty: str
    allocated_qty: str
    remaining_qty: str
    source_ref: dict[str, Any] | None
    notes: str | None
    confirmed_at: datetime | None
    cancelled_at: datetime | None
    created_at: datetime
    updated_at: datetime


class PurchaseRequestAllocationView(BaseModel):
    id: str
    purchase_order_id: str
    order_no: str | None
    supplier_id: str
    supplier_name: str
    purchase_item_id: str
    order_state: PurchaseOrderState
    allocated_qty: str
    created_at: datetime


class PurchaseRequestDetail(PurchaseRequestView):
    allocations: list[PurchaseRequestAllocationView]


class PurchaseMergeRequest(BaseModel):
    request_ids: list[str] = Field(min_length=1, max_length=500)
    basis: ShortageBasis


class PurchaseMergeAllocationView(BaseModel):
    purchase_request_id: str
    quantity: str


class PurchaseMergeSourceView(BaseModel):
    request_id: str
    source_type: PurchaseRequestSourceType
    state: PurchaseRequestState
    project_id: str | None
    project_code: str | None
    project_name: str | None
    bom_version_id: str | None
    bom_version: str | None
    bom_code: str | None
    bom_name: str | None
    planned_quantity: int | None
    basis: ShortageBasis | None
    requested_qty: str
    allocated_qty: str
    remaining_qty: str
    source_demand_qty: str


class PurchaseMergePartView(BaseModel):
    part_id: str
    part_internal_code: str
    part_name: str
    part_manufacturer_name: str | None
    part_mpn: str | None
    part_package: str | None
    part_base_unit: str
    part_quantity_scale: int
    part_status: str
    source_demand_qty: str
    before_qty: str
    after_qty: str
    realtime_shortage: str
    projected_shortage: str
    available_qty: str
    in_transit_qty: str
    order_qty: str
    uncovered_qty: str
    sources: list[PurchaseMergeSourceView]
    allocations: list[PurchaseMergeAllocationView]


class PurchaseMergePreview(BaseModel):
    request_ids: list[str]
    basis: ShortageBasis
    calculated_at: datetime
    parts: list[PurchaseMergePartView]


class LowStockGenerateRequest(BaseModel):
    part_ids: list[str] | None = Field(default=None, max_length=500)
    notes: str | None = Field(default=None, max_length=2000)


class LowStockSkippedView(BaseModel):
    part_id: str
    internal_code: str | None
    reason: str
    message: str


class LowStockGenerationResult(BaseModel):
    created: list[PurchaseRequestView]
    skipped: list[LowStockSkippedView]


class LowStockSuggestionView(BaseModel):
    part_id: str
    internal_code: str
    name: str
    base_unit: str
    quantity_scale: int
    available_stock: str
    min_stock: str
    suggested_qty: str
    existing_request_id: str | None


class PurchaseOrderItemInput(BaseModel):
    part_id: str = Field(min_length=1, max_length=36)
    quantity: str = Field(min_length=1, max_length=64)
    supplier_part_id: str | None = Field(default=None, max_length=36)
    url: str | None = Field(default=None, max_length=2048)


class PurchaseOrderCreate(BaseModel):
    supplier_id: str = Field(min_length=1, max_length=36)
    order_no: str | None = Field(default=None, max_length=128)
    notes: str | None = Field(default=None, max_length=4000)
    items: list[PurchaseOrderItemInput] = Field(min_length=1, max_length=500)


class PurchaseOrderDraftUpdate(BaseModel):
    supplier_id: str | None = Field(default=None, max_length=36)
    order_no: str | None = Field(default=None, max_length=128)
    notes: str | None = Field(default=None, max_length=4000)
    items: list[PurchaseOrderItemInput] | None = Field(default=None, min_length=1, max_length=500)


class PurchaseOrderConfirm(BaseModel):
    ordered_at: datetime | None = None


class PurchaseOrderAdjustItem(BaseModel):
    purchase_item_id: str = Field(min_length=1, max_length=36)
    quantity: str = Field(min_length=1, max_length=64)


class PurchaseOrderAdjust(BaseModel):
    items: list[PurchaseOrderAdjustItem] = Field(min_length=1, max_length=500)
    reason: str = Field(min_length=1, max_length=500)


class PurchaseOrderChannelSelection(BaseModel):
    part_id: str = Field(min_length=1, max_length=36)
    supplier_part_id: str | None = Field(default=None, max_length=36)
    url: str | None = Field(default=None, max_length=2048)


class PurchaseOrderFromRequestsCreate(BaseModel):
    supplier_id: str = Field(min_length=1, max_length=36)
    order_no: str | None = Field(default=None, max_length=128)
    ordered_at: datetime | None = None
    notes: str | None = Field(default=None, max_length=4000)
    request_ids: list[str] = Field(min_length=1, max_length=500)
    basis: ShortageBasis
    channels: list[PurchaseOrderChannelSelection] = Field(default_factory=list, max_length=500)


class PurchaseAllocationView(BaseModel):
    id: str
    purchase_request_id: str
    allocated_qty: str
    source_type: PurchaseRequestSourceType
    project_code: str | None
    bom_version: str | None


class PurchaseOrderItemView(BaseModel):
    id: str
    part_id: str
    part_internal_code: str
    part_name: str
    part_manufacturer_name: str | None
    part_mpn: str | None
    part_package: str | None
    part_base_unit: str
    part_quantity_scale: int
    supplier_part_id: str | None
    supplier_sku: str | None
    url: str | None
    qty_ordered: str
    qty_received: str
    qty_cancelled: str
    qty_pending: str
    sort_order: int
    allocations: list[PurchaseAllocationView]
    created_at: datetime
    updated_at: datetime


class ReceiptItemView(BaseModel):
    id: str
    purchase_item_id: str
    part_id: str
    part_internal_code: str
    part_name: str
    disposition: ReceiptDisposition
    quantity: str
    unit: str
    reason: str | None
    lot_id: str | None
    lot_code: str | None
    location_id: str | None
    location_code: str | None
    location_name: str | None
    created_at: datetime


class ReceiptView(BaseModel):
    id: str
    purchase_order_id: str
    state: str
    confirmed_by: str
    confirmed_by_username: str
    confirmed_at: datetime
    notes: str | None
    items: list[ReceiptItemView]
    created_at: datetime


class PurchaseOrderSummary(BaseModel):
    id: str
    supplier_id: str
    supplier_name: str
    order_no: str | None
    state: PurchaseOrderState
    ordered_at: datetime | None
    closed_at: datetime | None
    cancelled_at: datetime | None
    notes: str | None
    item_count: int
    created_at: datetime
    updated_at: datetime


class PurchaseOrderDetail(PurchaseOrderSummary):
    items: list[PurchaseOrderItemView]
    receipts: list[ReceiptView]


class PurchaseReceiptItemInput(BaseModel):
    purchase_item_id: str = Field(min_length=1, max_length=36)
    disposition: ReceiptDisposition
    quantity: str = Field(min_length=1, max_length=64)
    location_id: str | None = Field(default=None, max_length=36)
    lot_code: str | None = Field(default=None, max_length=128)
    external_lot: str | None = Field(default=None, max_length=128)
    mfg_date: date | None = None
    expiry_date: date | None = None
    reason: str | None = Field(default=None, max_length=500)


class PurchaseReceiptCreate(BaseModel):
    items: list[PurchaseReceiptItemInput] = Field(min_length=1, max_length=500)
    notes: str | None = Field(default=None, max_length=4000)


class PurchaseReceiptResult(BaseModel):
    receipt: ReceiptView
    order: PurchaseOrderDetail
