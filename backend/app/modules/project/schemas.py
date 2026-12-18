from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

ProjectStatus = Literal["active", "archived"]
BomVersionState = Literal["draft", "released", "archived"]
ShortageBasis = Literal["realtime", "projected"]


class ProjectCreate(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=10000)
    owner_id: str | None = Field(default=None, max_length=36)
    external_url: str | None = Field(default=None, max_length=2048)
    code_url: str | None = Field(default=None, max_length=2048)
    eda_url: str | None = Field(default=None, max_length=2048)


class ProjectUpdate(BaseModel):
    code: str | None = Field(default=None, min_length=1, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=10000)
    owner_id: str | None = Field(default=None, max_length=36)
    external_url: str | None = Field(default=None, max_length=2048)
    code_url: str | None = Field(default=None, max_length=2048)
    eda_url: str | None = Field(default=None, max_length=2048)


class ProjectOwnerOptionView(BaseModel):
    id: str
    username: str
    display_name: str


class BomCreate(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=200)


class BomUpdate(BaseModel):
    code: str | None = Field(default=None, min_length=1, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=200)


class BomVersionCreate(BaseModel):
    version: str = Field(min_length=1, max_length=32)
    copy_from_version_id: str | None = Field(default=None, max_length=36)


class BomVersionSummary(BaseModel):
    id: str
    bom_id: str
    version: str
    state: BomVersionState
    created_by: str
    created_by_username: str
    released_by: str | None
    released_by_username: str | None
    released_at: datetime | None
    archived_at: datetime | None
    item_count: int
    created_at: datetime
    updated_at: datetime


class BomView(BaseModel):
    id: str
    project_id: str
    project_code: str
    project_name: str
    code: str
    name: str
    version_count: int
    versions: list[BomVersionSummary]
    created_at: datetime
    updated_at: datetime


class ProjectView(BaseModel):
    id: str
    code: str
    name: str
    description: str | None
    status: ProjectStatus
    owner_id: str | None
    owner_username: str | None
    owner_display_name: str | None
    external_url: str | None
    code_url: str | None
    eda_url: str | None
    bom_count: int
    created_at: datetime
    updated_at: datetime


class ProjectDetail(ProjectView):
    boms: list[BomView]


class PartReferenceView(BaseModel):
    id: str
    internal_code: str
    name: str
    manufacturer_id: str | None
    manufacturer_name: str | None
    mpn: str | None
    package: str | None
    base_unit: str
    quantity_scale: int
    status: str


class BomSnapshotPart(BaseModel):
    id: str
    internal_code: str
    name: str
    category_id: str
    category_name: str
    manufacturer_id: str | None
    manufacturer_name: str | None
    mpn: str | None
    package: str | None
    description: str | None
    base_unit: str
    quantity_scale: int
    status: str
    tags: list[str]


class BomSnapshotParameter(BaseModel):
    definition_id: str
    key: str
    label: str
    data_type: str
    unit_family: str | None
    base_unit: str | None
    scale: int | None
    value: str | bool | None
    value_unit: str | None
    inherited: bool
    source_category_name: str


class BomItemSnapshot(BaseModel):
    captured_at: datetime
    part: BomSnapshotPart
    parameters: list[BomSnapshotParameter]


class BomItemCreate(BaseModel):
    part_id: str | None = Field(default=None, max_length=36)
    designators: str | None = Field(default=None, max_length=1000)
    quantity: str = Field(min_length=1, max_length=64)
    quantity_scale: int | None = Field(default=None, ge=0, le=9)
    unit: str | None = Field(default=None, max_length=32)
    raw_internal_code: str | None = Field(default=None, max_length=64)
    raw_manufacturer: str | None = Field(default=None, max_length=160)
    raw_mpn: str | None = Field(default=None, max_length=200)
    raw_name: str | None = Field(default=None, max_length=500)
    raw_package: str | None = Field(default=None, max_length=200)
    sort_order: int | None = Field(default=None, ge=0)


class BomItemUpdate(BaseModel):
    part_id: str | None = Field(default=None, max_length=36)
    designators: str | None = Field(default=None, max_length=1000)
    quantity: str | None = Field(default=None, min_length=1, max_length=64)
    quantity_scale: int | None = Field(default=None, ge=0, le=9)
    unit: str | None = Field(default=None, max_length=32)
    raw_internal_code: str | None = Field(default=None, max_length=64)
    raw_manufacturer: str | None = Field(default=None, max_length=160)
    raw_mpn: str | None = Field(default=None, max_length=200)
    raw_name: str | None = Field(default=None, max_length=500)
    raw_package: str | None = Field(default=None, max_length=200)
    sort_order: int | None = Field(default=None, ge=0)


class BomItemView(BaseModel):
    id: str
    bom_version_id: str
    sort_order: int
    designators: str | None
    quantity: str
    quantity_scale: int
    unit: str
    raw_internal_code: str | None
    raw_manufacturer: str | None
    raw_mpn: str | None
    raw_name: str | None
    raw_package: str | None
    part: PartReferenceView | None
    candidates: list[PartReferenceView]
    snapshot: BomItemSnapshot | None
    created_at: datetime
    updated_at: datetime


class BomVersionDetail(BaseModel):
    id: str
    bom_id: str
    project_id: str
    project_code: str
    project_name: str
    bom_code: str
    bom_name: str
    version: str
    state: BomVersionState
    created_by: str
    created_by_username: str
    released_by: str | None
    released_by_username: str | None
    released_at: datetime | None
    archived_at: datetime | None
    items: list[BomItemView]
    created_at: datetime
    updated_at: datetime


class StockLocationQuantityView(BaseModel):
    location_id: str
    location_code: str
    location_name: str
    availability: str
    quantity: str


class ShortagePartView(BaseModel):
    part_id: str
    internal_code: str
    name: str
    manufacturer_name: str | None
    mpn: str | None
    package: str | None
    base_unit: str
    quantity_scale: int
    per_unit_quantity: str
    requirement: str
    physical_stock: str
    available_stock: str
    in_transit: str
    realtime_shortage: str
    projected_shortage: str
    stock_locations: list[StockLocationQuantityView]
    bom_item_ids: list[str]
    designators: list[str]


class ShortagePendingItemView(BaseModel):
    bom_item_id: str
    sort_order: int
    designators: str | None
    quantity: str
    quantity_scale: int
    unit: str
    raw_internal_code: str | None
    raw_manufacturer: str | None
    raw_mpn: str | None
    raw_name: str | None
    raw_package: str | None
    part_id: str | None
    part_internal_code: str | None
    part_name: str | None
    part_base_unit: str | None
    part_quantity_scale: int | None
    reason: str
    message: str


class ShortageView(BaseModel):
    bom_version_id: str
    bom_id: str
    project_id: str
    project_code: str
    project_name: str
    bom_code: str
    bom_name: str
    version: str
    state: BomVersionState
    planned_quantity: int
    calculated_at: datetime
    parts: list[ShortagePartView]
    pending: list[ShortagePendingItemView]


class ShortageConversionItem(BaseModel):
    part_id: str
    quantity: str


class ShortageConversionRequest(BaseModel):
    planned_quantity: int = Field(ge=1, le=2_147_483_647)
    basis: ShortageBasis
    items: list[ShortageConversionItem] | None = None
    notes: str | None = Field(default=None, max_length=2000)


class BomVersionConversionCreatedItem(BaseModel):
    purchase_request_id: str
    part_id: str
    requested_qty: str


class ShortageConversionResult(BaseModel):
    planned_quantity: int
    basis: ShortageBasis
    created: list[BomVersionConversionCreatedItem]


class BomImportCandidateView(BaseModel):
    part_id: str
    internal_code: str
    name: str
    manufacturer_name: str | None
    mpn: str | None
    package: str | None
    base_unit: str
    status: str


class BomRowData(BaseModel):
    part_id: str | None = None
    designators: str | None = None
    quantity: str
    quantity_scale: int
    unit: str
    raw_internal_code: str | None = None
    raw_manufacturer: str | None = None
    raw_mpn: str | None = None
    raw_name: str | None = None
    raw_package: str | None = None
    candidates: list[BomImportCandidateView] = Field(default_factory=list)


class BomImportRowPayload(BaseModel):
    data: dict[str, Any]
