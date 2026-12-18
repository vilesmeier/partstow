from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

LocationStatus = Literal["active", "disabled"]
LocationAvailability = Literal["normal", "quarantine"]


class LocationCreate(BaseModel):
    parent_id: str | None = None
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=128)
    status: LocationStatus = "active"
    availability: LocationAvailability = "normal"
    sort_order: int = Field(default=0, ge=-32768, le=32767)


class LocationUpdate(BaseModel):
    parent_id: str | None = None
    code: str | None = Field(default=None, min_length=1, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=128)
    status: LocationStatus | None = None
    availability: LocationAvailability | None = None
    sort_order: int | None = Field(default=None, ge=-32768, le=32767)


class LocationView(BaseModel):
    id: str
    parent_id: str | None
    code: str
    name: str
    status: LocationStatus
    availability: LocationAvailability
    sort_order: int
    path: list[str]
    path_ids: list[str]
    child_count: int
    has_stock: bool


class LotView(BaseModel):
    id: str
    part_id: str
    part_internal_code: str
    part_name: str
    base_unit: str
    quantity_scale: int
    lot_code: str
    external_lot: str | None
    source: str | None
    received_at: datetime
    mfg_date: date | None
    expiry_date: date | None
    note: str | None
    status: str
    total_quantity: str
    updated_at: datetime


class StockItemView(BaseModel):
    id: str
    revision: int
    quantity: str
    quantity_scale: int
    base_unit: str
    part_id: str
    part_internal_code: str
    part_name: str
    lot_id: str
    lot_code: str
    external_lot: str | None
    location_id: str
    location_code: str
    location_name: str
    location_availability: LocationAvailability
    updated_at: datetime


class MovementView(BaseModel):
    id: str
    type: str
    delta_qty: str
    before_qty: str
    after_qty: str
    quantity_scale: int
    base_unit: str
    stock_item_id: str
    part_id: str
    part_internal_code: str
    part_name: str
    lot_id: str
    lot_code: str
    location_id: str
    location_code: str
    location_name: str
    location_availability: LocationAvailability
    group_id: str
    reversal_of_id: str | None
    actor_id: str | None
    actor_username: str | None
    reason: str | None
    occurred_at: datetime
    import_job_id: str | None
    import_row_number: int | None
    project_id: str | None
    project_code: str | None
    project_name: str | None
    bom_version_id: str | None
    bom_version: str | None
    bom_id: str | None
    bom_code: str | None
    bom_name: str | None
    receipt_item_id: str | None


class ReceiveRequest(BaseModel):
    part_id: str
    location_id: str
    lot_code: str = Field(min_length=1, max_length=128)
    quantity: str = Field(min_length=1, max_length=64)
    external_lot: str | None = Field(default=None, max_length=128)
    source: str | None = Field(default=None, max_length=200)
    received_at: datetime | None = None
    mfg_date: date | None = None
    expiry_date: date | None = None
    note: str | None = Field(default=None, max_length=2000)
    reason: str | None = Field(default=None, max_length=500)


class IssueRequest(BaseModel):
    stock_item_id: str
    quantity: str = Field(min_length=1, max_length=64)
    reason: str | None = Field(default=None, max_length=500)
    project_id: str | None = Field(default=None, max_length=36)
    bom_version_id: str | None = Field(default=None, max_length=36)


class TransferRequest(BaseModel):
    stock_item_id: str
    location_id: str
    quantity: str = Field(min_length=1, max_length=64)
    reason: str | None = Field(default=None, max_length=500)


class AdjustRequest(BaseModel):
    stock_item_id: str
    counted_quantity: str = Field(min_length=1, max_length=64)
    expected_revision: int = Field(ge=1)
    reason: str | None = Field(default=None, max_length=500)


class ReverseRequest(BaseModel):
    movement_id: str
    reason: str = Field(min_length=1, max_length=500)


class ReceiveResponse(BaseModel):
    stock_item: StockItemView
    lot: LotView
    movement: MovementView


class IssueResponse(BaseModel):
    stock_item: StockItemView
    movement: MovementView


class TransferResponse(BaseModel):
    source: StockItemView
    target: StockItemView
    movements: list[MovementView]


class AdjustResponse(BaseModel):
    changed: bool
    stock_item: StockItemView
    movement: MovementView | None


class ReverseResponse(BaseModel):
    movements: list[MovementView]
