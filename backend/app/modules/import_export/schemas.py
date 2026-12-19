from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

ImportType = Literal["parts", "opening_stock", "bom"]
ImportMode = Literal["create", "update"]
ImportMatchField = Literal["internal_code", "manufacturer_mpn"]
ImportEncoding = Literal["utf-8-sig", "utf-8", "gb18030"]
BomImportStrategy = Literal["append", "update", "replace"]


class ImportOptions(BaseModel):
    field_mapping: dict[str, str] = Field(default_factory=dict)
    mode: ImportMode = "create"
    match_field: ImportMatchField = "internal_code"
    update_fields: list[str] = Field(default_factory=list)
    bom_version_id: str | None = Field(default=None, max_length=36)
    bom_strategy: BomImportStrategy = "append"
    template_id: str | None = Field(default=None, max_length=80)
    sheet_name: str | None = Field(default=None, max_length=100)
    encoding: ImportEncoding = "utf-8-sig"
    bom_target_revision: int | None = Field(default=None, ge=1)


class ImportRowView(BaseModel):
    row_number: int
    action: Literal["create", "update", "error"]
    can_commit: bool
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    data: dict[str, Any] = Field(default_factory=dict)


class BomImportExistingItemView(BaseModel):
    item_id: str
    designators: str | None
    part_id: str | None
    part_internal_code: str | None
    quantity: str
    unit: str
    dnp: bool
    enabled: bool
    note: str | None


class BomImportDiffView(BaseModel):
    strategy: BomImportStrategy
    creates: int
    updates: int
    deletes: int
    unchanged: int
    conflicts: int
    errors: int
    removed_items: list[BomImportExistingItemView] = Field(default_factory=list)
    unchanged_items: list[BomImportExistingItemView] = Field(default_factory=list)


class ImportPreviewResponse(BaseModel):
    job_id: str
    import_type: ImportType
    columns: list[str]
    field_mapping: dict[str, str]
    unmapped_columns: list[str]
    required_fields: list[str]
    mode: ImportMode
    match_field: ImportMatchField
    update_fields: list[str]
    total_rows: int
    valid_rows: int
    invalid_rows: int
    duplicate_file_warning: bool = False
    rows: list[ImportRowView]
    available_sheets: list[str] = Field(default_factory=list)
    selected_sheet: str | None = None
    template_id: str | None = None
    template_name: str | None = None
    matched_rows: int = 0
    unmatched_rows: int = 0
    conflict_rows: int = 0
    error_rows: int = 0
    bom_diff: BomImportDiffView | None = None


class ImportCommitRequest(BaseModel):
    selected_rows: list[int] | None = None


class ImportRowResult(BaseModel):
    row_number: int
    status: Literal["created", "updated", "failed"]
    ref_id: str | None = None
    message: str | None = None


class ImportCommitResponse(BaseModel):
    job_id: str
    import_type: ImportType
    status: Literal["committed", "failed"]
    applied_rows: int
    failed_rows: int
    deleted_rows: int = 0
    rows: list[ImportRowResult]


class ImportJobView(BaseModel):
    id: str
    type: ImportType
    status: str
    source_hash: str
    original_filename: str
    policy_json: dict[str, Any]
    result_json: dict[str, Any] | None
    actor_id: str
    created_at: datetime
    updated_at: datetime
    committed_at: datetime | None


class ImportTemplateCreate(BaseModel):
    import_type: Literal["bom"] = "bom"
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    field_mapping: dict[str, str] = Field(min_length=1, max_length=200)


class ImportTemplateView(BaseModel):
    id: str
    import_type: str
    name: str
    description: str | None
    mapping: dict[str, str]
    builtin: bool
    created_by: str | None
    created_at: datetime | None
    updated_at: datetime | None
