from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

ImportType = Literal["parts", "opening_stock", "bom"]
ImportMode = Literal["create", "update"]
ImportMatchField = Literal["internal_code", "manufacturer_mpn"]


class ImportOptions(BaseModel):
    field_mapping: dict[str, str] = Field(default_factory=dict)
    mode: ImportMode = "create"
    match_field: ImportMatchField = "internal_code"
    update_fields: list[str] = Field(default_factory=list)
    bom_version_id: str | None = Field(default=None, max_length=36)


class ImportRowView(BaseModel):
    row_number: int
    action: Literal["create", "update", "error"]
    can_commit: bool
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    data: dict[str, Any] = Field(default_factory=dict)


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
