from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class ComparisonCriterion(BaseModel):
    key: str = Field(min_length=1, max_length=64)
    min: str | None = Field(default=None, max_length=64)
    max: str | None = Field(default=None, max_length=64)
    unit: str | None = Field(default=None, max_length=32)


class ComparisonRequest(BaseModel):
    part_ids: list[str] = Field(min_length=2, max_length=10)
    parameter_keys: list[str] | None = Field(default=None, max_length=100)
    criteria: list[ComparisonCriterion] = Field(default_factory=list, max_length=20)
    package: str | None = Field(default=None, max_length=100)
    min_available: str | None = Field(default=None, max_length=64)


class ComparisonValue(BaseModel):
    value: str | bool | None
    unit: str | None
    conditions: str | None = None
    criteria_met: bool | None = None


class ComparisonParameterRow(BaseModel):
    key: str
    label: str
    data_type: str
    unit_family: str | None
    base_unit: str | None
    comparable: bool
    reason: str | None
    values: dict[str, ComparisonValue]


class ComparisonDatasheetLink(BaseModel):
    id: str
    title: str
    kind: str
    url: str | None
    filename: str | None
    doc_type: str | None
    previewable: bool


class ComparisonCriterionResult(BaseModel):
    key: str
    label: str
    met: bool
    reason: str | None = None


class ComparisonPart(BaseModel):
    id: str
    internal_code: str
    name: str
    mpn: str | None
    manufacturer_id: str | None
    manufacturer_name: str | None
    package: str | None
    category_id: str
    category_name: str
    base_unit: str
    quantity_scale: int
    status: str
    available_stock: str
    physical_stock: str
    in_transit: str
    stock_status: str
    datasheet_links: list[ComparisonDatasheetLink]
    criteria_results: list[ComparisonCriterionResult]
    meets_all_criteria: bool


class ComparisonResult(BaseModel):
    parts: list[ComparisonPart]
    parameters: list[ComparisonParameterRow]
    criteria: list[ComparisonCriterion]
    package: str | None
    min_available: str | None
    generated_at: datetime
