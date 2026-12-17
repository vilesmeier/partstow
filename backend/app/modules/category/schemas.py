from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

CategoryStatus = Literal["active", "disabled"]
ParameterDataType = Literal["text", "number", "boolean", "enum"]


class CategoryCreate(BaseModel):
    parent_id: str | None = None
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=128)
    status: CategoryStatus = "active"
    sort_order: int = Field(default=0, ge=-32768, le=32767)


class CategoryUpdate(BaseModel):
    parent_id: str | None = None
    code: str | None = Field(default=None, min_length=1, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=128)
    status: CategoryStatus | None = None
    sort_order: int | None = Field(default=None, ge=-32768, le=32767)


class CategoryView(BaseModel):
    id: str
    parent_id: str | None
    code: str
    name: str
    status: CategoryStatus
    sort_order: int
    path: list[str]
    path_ids: list[str]
    child_count: int
    part_count: int


class ParameterDefinitionCreate(BaseModel):
    key: str = Field(min_length=1, max_length=64)
    label: str = Field(min_length=1, max_length=128)
    data_type: ParameterDataType
    unit_family: str | None = Field(default=None, max_length=32)
    base_unit: str | None = Field(default=None, max_length=32)
    scale: int | None = Field(default=None, ge=0, le=9)
    required: bool = False
    min_value: str | None = Field(default=None, max_length=64)
    max_value: str | None = Field(default=None, max_length=64)
    options: list[str] | None = None
    description: str | None = Field(default=None, max_length=1000)
    sort_order: int = Field(default=0, ge=-32768, le=32767)


class ParameterDefinitionUpdate(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=128)
    required: bool | None = None
    min_value: str | None = Field(default=None, max_length=64)
    max_value: str | None = Field(default=None, max_length=64)
    options: list[str] | None = None
    description: str | None = Field(default=None, max_length=1000)
    sort_order: int | None = Field(default=None, ge=-32768, le=32767)


class ParameterDefinitionView(BaseModel):
    id: str
    category_id: str
    key: str
    label: str
    data_type: ParameterDataType
    unit_family: str | None
    base_unit: str | None
    scale: int | None
    required: bool
    min_value: str | None
    max_value: str | None
    options: list[str]
    description: str | None
    sort_order: int
    inherited: bool
    source_category_id: str
    source_category_name: str


class ParameterValueInput(BaseModel):
    definition_id: str
    value: str | bool
    unit: str | None = Field(default=None, max_length=32)
