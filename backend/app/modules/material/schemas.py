from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.modules.category.schemas import ParameterValueInput

PartyStatus = Literal["active", "disabled"]
PartStatus = Literal["active", "inactive", "archived"]
PartMutableStatus = Literal["active", "inactive"]


class ManufacturerCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    website: str | None = Field(default=None, max_length=500)
    status: PartyStatus = "active"


class ManufacturerUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    website: str | None = Field(default=None, max_length=500)
    status: PartyStatus | None = None


class ManufacturerView(BaseModel):
    id: str
    name: str
    website: str | None
    status: PartyStatus
    created_at: datetime
    updated_at: datetime


class SupplierCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    website: str | None = Field(default=None, max_length=500)
    status: PartyStatus = "active"


class SupplierUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    website: str | None = Field(default=None, max_length=500)
    status: PartyStatus | None = None


class SupplierView(BaseModel):
    id: str
    name: str
    website: str | None
    status: PartyStatus
    created_at: datetime
    updated_at: datetime


class TagView(BaseModel):
    id: str
    name: str


class SupplierPartCreate(BaseModel):
    supplier_id: str
    sku: str = Field(min_length=1, max_length=128)
    url: str | None = Field(default=None, max_length=2048)
    observed_at: datetime | None = None


class SupplierPartUpdate(BaseModel):
    sku: str | None = Field(default=None, min_length=1, max_length=128)
    url: str | None = Field(default=None, max_length=2048)
    observed_at: datetime | None = None


class SupplierPartView(BaseModel):
    id: str
    part_id: str
    supplier_id: str
    supplier_name: str
    sku: str
    url: str | None
    observed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class AlternativePartCreate(BaseModel):
    alternative_part_id: str = Field(min_length=1, max_length=36)
    note: str | None = Field(default=None, max_length=2000)


class AlternativePartUpdate(BaseModel):
    note: str | None = Field(default=None, max_length=2000)


class AlternativePartTargetView(BaseModel):
    id: str
    internal_code: str
    name: str
    manufacturer_name: str | None
    mpn: str | None
    package: str | None
    base_unit: str
    quantity_scale: int
    status: PartStatus


class AlternativePartView(BaseModel):
    id: str
    part_id: str
    alternative_part_id: str
    alternative: AlternativePartTargetView
    note: str | None
    created_at: datetime
    updated_at: datetime


class PartAiSourceInput(BaseModel):
    job_id: str = Field(min_length=1, max_length=36)
    applied_fields: list[str] = Field(default_factory=list, max_length=200)


class PartCreate(BaseModel):
    internal_code: str | None = Field(default=None, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    category_id: str
    manufacturer_id: str | None = None
    mpn: str | None = Field(default=None, max_length=200)
    package: str | None = Field(default=None, max_length=100)
    description: str | None = Field(default=None, max_length=10000)
    base_unit: str = Field(min_length=1, max_length=32)
    quantity_scale: int = Field(default=0, ge=0, le=9)
    min_stock: str | None = Field(default=None, max_length=64)
    tags: list[str] = Field(default_factory=list)
    parameters: list[ParameterValueInput] = Field(default_factory=list)
    status: PartMutableStatus = "active"
    ai_source: PartAiSourceInput | None = None


class PartUpdate(BaseModel):
    revision: int = Field(ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    category_id: str | None = None
    manufacturer_id: str | None = None
    mpn: str | None = Field(default=None, max_length=200)
    package: str | None = Field(default=None, max_length=100)
    description: str | None = Field(default=None, max_length=10000)
    base_unit: str | None = Field(default=None, min_length=1, max_length=32)
    quantity_scale: int | None = Field(default=None, ge=0, le=9)
    min_stock: str | None = Field(default=None, max_length=64)
    tags: list[str] | None = None
    parameters: list[ParameterValueInput] | None = None
    status: PartMutableStatus | None = None
    ai_source: PartAiSourceInput | None = None


class PartRevisionRequest(BaseModel):
    revision: int = Field(ge=1)


class PartParameterValueView(BaseModel):
    definition_id: str
    key: str
    label: str
    data_type: str
    unit_family: str | None
    base_unit: str | None
    scale: int | None
    required: bool
    min_value: str | None
    max_value: str | None
    options: list[str]
    inherited: bool
    source_category_id: str
    source_category_name: str
    value: str | bool | None
    value_unit: str | None


class DuplicateCandidateView(BaseModel):
    id: str
    internal_code: str
    name: str
    mpn: str | None
    manufacturer_id: str | None
    manufacturer_name: str | None
    status: str


class PartRead(BaseModel):
    id: str
    internal_code: str
    name: str
    category_id: str
    category_name: str
    category_path: list[str]
    manufacturer_id: str | None
    manufacturer_name: str | None
    mpn: str | None
    package: str | None
    base_unit: str
    quantity_scale: int
    min_stock: str | None
    status: PartStatus
    revision: int
    tags: list[str]
    available_stock: str
    physical_stock: str
    in_transit: str
    stock_status: str
    created_at: datetime
    updated_at: datetime


class PartProjectReferenceView(BaseModel):
    project_id: str
    project_code: str
    project_name: str
    bom_id: str
    bom_code: str
    bom_name: str
    bom_version_id: str
    version: str
    state: str
    bom_item_id: str
    designators: str | None
    quantity: str
    quantity_scale: int
    unit: str
    sort_order: int
    dnp: bool = False


class PartPurchaseHistoryView(BaseModel):
    order_id: str
    order_no: str | None
    supplier_id: str
    supplier_name: str
    order_state: str
    ordered_at: datetime | None
    closed_at: datetime | None
    cancelled_at: datetime | None
    item_id: str
    supplier_part_id: str | None
    supplier_sku: str | None
    url: str | None
    qty_ordered: str
    qty_received: str
    qty_cancelled: str
    qty_pending: str
    unit: str
    quantity_scale: int
    created_at: datetime


class PartExternalSourceView(BaseModel):
    id: str
    part_id: str
    provider: str
    external_id: str
    source_url: str | None
    queried_at: datetime
    applied_at: datetime
    applied_by: str | None
    applied_by_username: str | None = None
    action: str
    applied_fields: list[str]


class PartDetail(PartRead):
    description: str | None
    parameters: list[PartParameterValueView]
    supplier_parts: list[SupplierPartView]
    duplicate_candidates: list[DuplicateCandidateView]
    project_references: list[PartProjectReferenceView]
    purchase_history: list[PartPurchaseHistoryView]
    external_sources: list[PartExternalSourceView] = Field(default_factory=list)


class BulkEditTarget(BaseModel):
    part_id: str
    revision: int = Field(ge=1)


class BulkEditChanges(BaseModel):
    category_id: str | None = None
    manufacturer_id: str | None = None
    package: str | None = Field(default=None, max_length=100)
    status: PartMutableStatus | None = None


class BulkEditRequest(BaseModel):
    items: list[BulkEditTarget] = Field(min_length=1)
    changes: BulkEditChanges


class BulkEditItemView(BaseModel):
    part_id: str
    internal_code: str
    name: str
    revision: int
    can_apply: bool
    errors: list[str]
    before: dict[str, Any]
    after: dict[str, Any]


class BulkEditPreview(BaseModel):
    items: list[BulkEditItemView]
    valid_count: int
    invalid_count: int


class BulkEditCommitResult(BulkEditPreview):
    applied_count: int


class TagNames(BaseModel):
    tags: list[str] = Field(default_factory=list)


class ParameterFilter(BaseModel):
    key: str = Field(min_length=1, max_length=64)
    min: str | None = Field(default=None, max_length=64)
    max: str | None = Field(default=None, max_length=64)
    unit: str | None = Field(default=None, max_length=32)
