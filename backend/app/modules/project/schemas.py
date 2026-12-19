from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

ProjectStatus = Literal["active", "archived"]
BomVersionState = Literal["draft", "released", "archived"]
ShortageBasis = Literal["realtime", "projected"]
BomType = Literal["pcb", "board", "module", "system", "generic"]
BomStatus = Literal["active", "archived"]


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
    description: str | None = Field(default=None, max_length=10000)
    bom_type: BomType = "generic"
    design_revision: str | None = Field(default=None, max_length=64)
    pcb_revision: str | None = Field(default=None, max_length=64)
    git_url: str | None = Field(default=None, max_length=2048)
    eda_url: str | None = Field(default=None, max_length=2048)
    doc_url: str | None = Field(default=None, max_length=2048)
    maintainer_id: str | None = Field(default=None, max_length=36)


class BomUpdate(BaseModel):
    code: str | None = Field(default=None, min_length=1, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=10000)
    bom_type: BomType | None = None
    design_revision: str | None = Field(default=None, max_length=64)
    pcb_revision: str | None = Field(default=None, max_length=64)
    git_url: str | None = Field(default=None, max_length=2048)
    eda_url: str | None = Field(default=None, max_length=2048)
    doc_url: str | None = Field(default=None, max_length=2048)
    maintainer_id: str | None = Field(default=None, max_length=36)


class BomCopyRequest(BaseModel):
    project_id: str = Field(min_length=1, max_length=36)
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    source_version_id: str | None = Field(default=None, max_length=36)
    version: str = Field(min_length=1, max_length=32)
    note: str | None = Field(default=None, max_length=1000)
    description: str | None = Field(default=None, max_length=10000)
    bom_type: BomType | None = None
    design_revision: str | None = Field(default=None, max_length=64)
    pcb_revision: str | None = Field(default=None, max_length=64)
    git_url: str | None = Field(default=None, max_length=2048)
    eda_url: str | None = Field(default=None, max_length=2048)
    doc_url: str | None = Field(default=None, max_length=2048)
    maintainer_id: str | None = Field(default=None, max_length=36)
    version_design_revision: str | None = Field(default=None, max_length=64)
    version_doc_url: str | None = Field(default=None, max_length=2048)


class BomVersionCreate(BaseModel):
    version: str = Field(min_length=1, max_length=32)
    copy_from_version_id: str | None = Field(default=None, max_length=36)
    note: str | None = Field(default=None, max_length=1000)
    previous_version_id: str | None = Field(default=None, max_length=36)
    design_revision: str | None = Field(default=None, max_length=64)
    doc_url: str | None = Field(default=None, max_length=2048)


class BomVersionUpdate(BaseModel):
    version: str | None = Field(default=None, min_length=1, max_length=32)
    note: str | None = Field(default=None, max_length=1000)
    design_revision: str | None = Field(default=None, max_length=64)
    doc_url: str | None = Field(default=None, max_length=2048)
    expected_revision: int | None = Field(default=None, ge=1)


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
    note: str | None
    previous_version_id: str | None
    previous_version: str | None
    design_revision: str | None
    doc_url: str | None
    revision: int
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
    description: str | None
    bom_type: BomType
    design_revision: str | None
    pcb_revision: str | None
    git_url: str | None
    eda_url: str | None
    doc_url: str | None
    maintainer_id: str | None
    maintainer_username: str | None
    created_by: str | None
    created_by_username: str | None
    status: BomStatus
    current_version_id: str | None
    current_version: str | None
    version_count: int
    subassembly_count: int = 0
    parent_reference_count: int = 0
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
    raw_description: str | None = Field(default=None, max_length=1000)
    raw_supplier: str | None = Field(default=None, max_length=160)
    raw_supplier_sku: str | None = Field(default=None, max_length=200)
    note: str | None = Field(default=None, max_length=2000)
    source: str | None = Field(default=None, max_length=64)
    line_no: int | None = Field(default=None, ge=0)
    sort_order: int | None = Field(default=None, ge=0)
    dnp: bool = False
    enabled: bool = True
    child_bom_version_id: str | None = Field(default=None, max_length=36)
    expected_revision: int | None = Field(default=None, ge=1)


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
    raw_description: str | None = Field(default=None, max_length=1000)
    raw_supplier: str | None = Field(default=None, max_length=160)
    raw_supplier_sku: str | None = Field(default=None, max_length=200)
    note: str | None = Field(default=None, max_length=2000)
    source: str | None = Field(default=None, max_length=64)
    line_no: int | None = Field(default=None, ge=0)
    sort_order: int | None = Field(default=None, ge=0)
    dnp: bool | None = None
    enabled: bool | None = None
    child_bom_version_id: str | None = Field(default=None, max_length=36)
    expected_revision: int | None = Field(default=None, ge=1)


class BomChildVersionRef(BaseModel):
    bom_version_id: str
    bom_id: str
    bom_code: str
    bom_name: str
    project_id: str
    project_code: str
    project_name: str
    version: str
    state: BomVersionState


class BomSubassemblySnapshot(BaseModel):
    captured_at: datetime
    child_project_id: str
    child_project_code: str
    child_project_name: str
    child_bom_id: str
    child_bom_code: str
    child_bom_name: str
    child_bom_version_id: str
    version: str
    state: str
    item_count: int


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
    raw_description: str | None
    raw_supplier: str | None
    raw_supplier_sku: str | None
    note: str | None
    source: str | None
    line_no: int | None
    dnp: bool
    enabled: bool
    origin_item_id: str | None
    designator_list: list[str]
    designator_count: int
    child_bom_version_id: str | None
    child_version: BomChildVersionRef | None
    part: PartReferenceView | None
    candidates: list[PartReferenceView]
    snapshot: BomItemSnapshot | None
    child_snapshot: BomSubassemblySnapshot | None
    warnings: list[str] = Field(default_factory=list)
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
    note: str | None
    previous_version_id: str | None
    previous_version: str | None
    design_revision: str | None
    doc_url: str | None
    revision: int
    items: list[BomItemView]
    created_at: datetime
    updated_at: datetime


class BomItemBatchUpdate(BomItemUpdate):
    item_id: str = Field(min_length=1, max_length=36)


class BomItemBatchRequest(BaseModel):
    creates: list[BomItemCreate] = Field(default_factory=list, max_length=500)
    updates: list[BomItemBatchUpdate] = Field(default_factory=list, max_length=500)
    deletes: list[str] = Field(default_factory=list, max_length=500)
    expected_revision: int | None = Field(default=None, ge=1)

    def operation_count(self) -> int:
        return len(self.creates) + len(self.updates) + len(self.deletes)


class BomItemBatchResult(BaseModel):
    created: int
    updated: int
    deleted: int
    version: BomVersionDetail


class BomVersionDiffSummary(BaseModel):
    added: int
    removed: int
    changed: int
    unchanged: int


class BomVersionDiffChange(BaseModel):
    change_type: Literal["added", "removed", "changed"]
    changed_fields: list[str] = Field(default_factory=list)
    base: BomItemView | None
    other: BomItemView | None


class BomDiffParentReferenceView(BaseModel):
    parent_bom_version_id: str
    parent_bom_version: str
    parent_bom_state: BomVersionState
    parent_bom_id: str
    parent_bom_code: str
    parent_bom_name: str
    project_id: str
    project_code: str
    project_name: str
    bom_item_id: str
    designators: str | None
    quantity: str
    quantity_scale: int
    unit: str
    dnp: bool
    enabled: bool
    referenced_version_id: str
    referenced_version: str


class BomDiffPurchaseRequestView(BaseModel):
    request_id: str
    part_id: str
    part_internal_code: str
    part_name: str
    state: str
    source_type: str
    project_id: str | None
    project_code: str | None
    bom_version_id: str | None
    bom_version: str | None
    planned_quantity: int | None
    basis: str | None
    requested_qty: str
    allocated_qty: str
    remaining_qty: str


class BomDiffImpactPartView(BaseModel):
    part_id: str
    internal_code: str
    name: str
    manufacturer_name: str | None
    mpn: str | None
    package: str | None
    base_unit: str
    quantity_scale: int
    change: Literal["added", "removed", "changed", "unchanged"]
    base_per_unit_quantity: str
    other_per_unit_quantity: str
    base_requirement: str
    other_requirement: str
    delta_requirement: str
    available_stock: str
    in_transit: str
    base_realtime_shortage: str
    other_realtime_shortage: str
    base_projected_shortage: str
    other_projected_shortage: str
    new_shortage: bool


class BomVersionDiffImpactView(BaseModel):
    planned_quantity: int
    calculated_at: datetime
    parts: list[BomDiffImpactPartView]
    new_shortage_part_ids: list[str]
    parent_references: list[BomDiffParentReferenceView]
    purchase_requests: list[BomDiffPurchaseRequestView]
    base_pending_count: int
    other_pending_count: int
    base_excluded_count: int
    other_excluded_count: int


class BomVersionDiffView(BaseModel):
    base_version_id: str
    base_version: str
    other_version_id: str
    other_version: str
    bom_id: str
    bom_code: str
    bom_name: str
    project_id: str
    project_code: str
    project_name: str
    base_bom_id: str
    base_bom_code: str
    base_bom_name: str
    base_project_id: str
    base_project_code: str
    base_project_name: str
    other_bom_id: str
    other_bom_code: str
    other_bom_name: str
    other_project_id: str
    other_project_code: str
    other_project_name: str
    planned_quantity: int = 1
    compared_at: datetime
    summary: BomVersionDiffSummary
    changes: list[BomVersionDiffChange]
    impact: BomVersionDiffImpactView | None = None


class BomPathStepView(BaseModel):
    project_id: str
    project_code: str
    project_name: str
    bom_id: str
    bom_code: str
    bom_name: str
    bom_version_id: str
    version: str
    state: BomVersionState
    bom_item_id: str
    designators: str | None
    quantity: str
    quantity_scale: int
    unit: str
    dnp: bool
    enabled: bool = True
    child_bom_version_id: str | None


class ShortageSourceView(BaseModel):
    path: list[BomPathStepView]
    level: int
    leaf_bom_item_id: str
    root_multiplier: str = "1"
    per_unit_quantity: str


class ShortageExcludedItemView(BaseModel):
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
    reason: str
    message: str
    path: list[BomPathStepView]


class WhereUsedView(BaseModel):
    part_id: str
    internal_code: str
    name: str
    base_unit: str
    quantity_scale: int
    project_id: str
    project_code: str
    project_name: str
    bom_id: str
    bom_code: str
    bom_name: str
    bom_type: BomType
    bom_version_id: str
    version: str
    state: BomVersionState
    is_current_version: bool
    bom_item_id: str
    designators: str | None
    designator_list: list[str]
    quantity: str
    unit: str
    dnp: bool
    enabled: bool
    direct: bool
    level: int
    per_root_quantity: str | None
    quantity_issue: str | None
    path: list[BomPathStepView]


class StockLocationQuantityView(BaseModel):
    location_id: str
    location_code: str
    location_name: str
    availability: str
    quantity: str


class StockLotQuantityView(BaseModel):
    lot_id: str
    lot_code: str
    external_lot: str | None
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
    stock_lots: list[StockLotQuantityView] = Field(default_factory=list)
    bom_item_ids: list[str]
    designators: list[str]
    sources: list[ShortageSourceView] = Field(default_factory=list)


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
    path: list[BomPathStepView] = Field(default_factory=list)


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
    is_multi_level: bool = False
    ready_now: bool = False
    ready_projected: bool = False
    parts: list[ShortagePartView]
    pending: list[ShortagePendingItemView]
    excluded: list[ShortageExcludedItemView] = Field(default_factory=list)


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
    dnp: bool = False
    candidates: list[BomImportCandidateView] = Field(default_factory=list)


class BomImportRowPayload(BaseModel):
    data: dict[str, Any]


class BomValidationIssueView(BaseModel):
    severity: Literal["error", "warning"]
    code: str
    message: str
    bom_item_id: str | None = None
    designators: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class BomVersionValidationView(BaseModel):
    bom_version_id: str
    state: BomVersionState
    ok: bool
    checked_at: datetime
    errors: list[BomValidationIssueView]
    warnings: list[BomValidationIssueView]


class BomTreeItemView(BaseModel):
    id: str
    sort_order: int
    designators: str | None
    designator_list: list[str]
    designator_count: int
    dnp: bool
    enabled: bool
    note: str | None
    quantity: str
    quantity_scale: int
    unit: str
    raw_internal_code: str | None
    raw_manufacturer: str | None
    raw_mpn: str | None
    raw_name: str | None
    raw_package: str | None
    raw_description: str | None
    raw_supplier: str | None
    raw_supplier_sku: str | None
    part: PartReferenceView | None
    child_version: BomChildVersionRef | None
    root_multiplier: str
    per_root_quantity: str | None
    unit_issue: str | None
    warnings: list[str] = Field(default_factory=list)
    child: BomTreeNodeView | None = None


class BomTreeNodeView(BaseModel):
    bom_version_id: str
    bom_id: str
    bom_code: str
    bom_name: str
    bom_type: BomType
    project_id: str
    project_code: str
    project_name: str
    version: str
    state: BomVersionState
    depth: int
    items: list[BomTreeItemView]


class BomTreeIssueView(BaseModel):
    code: str
    message: str
    bom_version_id: str | None = None
    path: list[BomPathStepView] = Field(default_factory=list)


class BomTreeView(BaseModel):
    root: BomTreeNodeView
    planned_quantity: int | None = None
    node_count: int
    max_depth: int
    truncated: bool = False
    issues: list[BomTreeIssueView] = Field(default_factory=list)
    calculated_at: datetime


class SubBomUsageView(BaseModel):
    target_bom_id: str
    target_bom_code: str
    target_bom_name: str
    target_version_id: str | None
    target_version: str | None
    referenced_version_id: str
    referenced_version: str
    latest_version_id: str | None
    latest_version: str | None
    outdated: bool
    project_id: str
    project_code: str
    project_name: str
    bom_id: str
    bom_code: str
    bom_name: str
    bom_type: BomType
    bom_version_id: str
    version: str
    state: BomVersionState
    bom_item_id: str
    designators: str | None
    quantity: str
    quantity_scale: int
    unit: str
    dnp: bool
    enabled: bool
    direct: bool
    level: int
    path: list[BomPathStepView]


class SubassemblyUpgradeCandidateView(BaseModel):
    bom_version_id: str
    version: str
    state: BomVersionState
    created_at: datetime
    released_at: datetime | None
    diff_summary: BomVersionDiffSummary


class SubassemblyUpgradeView(BaseModel):
    bom_item_id: str
    designators: str | None
    quantity: str
    quantity_scale: int
    unit: str
    dnp: bool
    enabled: bool
    current_child: BomChildVersionRef
    candidates: list[SubassemblyUpgradeCandidateView]


class BomPlanRootInput(BaseModel):
    bom_version_id: str = Field(min_length=1, max_length=36)
    planned_quantity: int = Field(ge=1, le=2_147_483_647)


class BomPlanRequest(BaseModel):
    roots: list[BomPlanRootInput] = Field(min_length=1, max_length=20)
    confirm_overlap: bool = False


class BomPlanConversionRequest(BomPlanRequest):
    basis: ShortageBasis
    items: list[ShortageConversionItem] | None = None
    notes: str | None = Field(default=None, max_length=2000)


class BomPlanRootView(BaseModel):
    bom_version_id: str
    bom_id: str
    bom_code: str
    bom_name: str
    project_id: str
    project_code: str
    project_name: str
    version: str
    state: BomVersionState
    planned_quantity: int


class BomPlanOverlapWarningView(BaseModel):
    root_bom_version_id: str
    other_root_bom_version_id: str
    root_label: str
    other_root_label: str
    relationship: Literal["same_version", "ancestor", "descendant"]
    message: str


class BomPlanRootRequirementView(BaseModel):
    bom_version_id: str
    requirement: str


class BomPlanPartView(BaseModel):
    part_id: str
    internal_code: str
    name: str
    manufacturer_name: str | None
    mpn: str | None
    package: str | None
    base_unit: str
    quantity_scale: int
    requirement: str
    physical_stock: str
    available_stock: str
    in_transit: str
    realtime_shortage: str
    projected_shortage: str
    stock_locations: list[StockLocationQuantityView]
    stock_lots: list[StockLotQuantityView] = Field(default_factory=list)
    bom_item_ids: list[str]
    designators: list[str]
    sources: list[ShortageSourceView]
    root_requirements: list[BomPlanRootRequirementView]


class BomPlanAnalysisView(BaseModel):
    calculated_at: datetime
    roots: list[BomPlanRootView]
    parts: list[BomPlanPartView]
    pending: list[ShortagePendingItemView]
    excluded: list[ShortageExcludedItemView]
    overlap_warnings: list[BomPlanOverlapWarningView]
    is_multi_level: bool = False
    ready_now: bool = False
    ready_projected: bool = False


class BomPlanConversionResult(BaseModel):
    basis: ShortageBasis
    roots: list[BomPlanRootView]
    created: list[BomVersionConversionCreatedItem]


BomTreeItemView.model_rebuild()
BomTreeNodeView.model_rebuild()
