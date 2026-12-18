from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.modules.material.schemas import (
    DuplicateCandidateView,
    PartCreate,
    PartDetail,
    PartExternalSourceView,
)

CompareFieldName = Literal["name", "manufacturer", "mpn", "package", "description"]
ParameterMappingStatus = Literal[
    "ready",
    "not_mapped",
    "unit_unknown",
    "unit_incompatible",
    "type_mismatch",
    "precision_overflow",
    "value_not_allowed",
    "empty_external_value",
]


class CandidateParameter(BaseModel):
    """A normalized technical parameter from a provider.

    ``value`` is only populated when the provider text could be parsed as an
    unambiguous decimal quantity together with a recognized unit. Otherwise
    the raw text is kept and no conversion is attempted.
    """

    key: str = Field(min_length=1, max_length=64)
    label: str = Field(min_length=1, max_length=200)
    raw_value: str = Field(min_length=1, max_length=1000)
    value: str | None = Field(default=None, max_length=100)
    unit: str | None = Field(default=None, max_length=32)
    data_type: Literal["number", "text"] = "text"


class ExternalCandidate(BaseModel):
    provider: str
    external_id: str
    mpn: str | None = None
    name: str | None = None
    manufacturer: str | None = None
    description: str | None = None
    package: str | None = None
    category: str | None = None
    parameters: list[CandidateParameter] = Field(default_factory=list)
    datasheet_url: str | None = None
    product_url: str | None = None
    image_url: str | None = None
    supplier_sku: str | None = None
    supplier_skus: list[str] = Field(default_factory=list)
    source: str | None = None
    queried_at: datetime
    warnings: list[str] = Field(default_factory=list)
    snapshot_id: str | None = None


class ProviderInfo(BaseModel):
    key: str
    name: str
    description: str
    enabled: bool
    configured: bool
    available: bool
    credential_source: str | None
    required_configuration: list[str]
    connect_timeout_seconds: float
    timeout_seconds: float
    rate_limit_per_minute: int
    cache_ttl_seconds: int
    capabilities: list[str]
    last_success_at: datetime | None = None
    last_error_at: datetime | None = None
    last_error_code: str | None = None
    last_error_message: str | None = None


class ProviderConfigUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool | None = None
    timeout_seconds: float | None = Field(default=None, ge=1, le=60)
    rate_limit_per_minute: int | None = Field(default=None, ge=1, le=600)
    cache_ttl_seconds: int | None = Field(default=None, ge=0, le=86400)


class ProviderTestResult(BaseModel):
    provider: str
    ok: bool
    code: str | None = None
    message: str
    latency_ms: int
    checked_at: datetime
    candidates_found: int | None = None


class ExternalSearchResponse(BaseModel):
    provider: str
    page: int
    page_size: int
    total: int | None
    items: list[ExternalCandidate]
    queried_at: datetime
    cached: bool


class ParameterMapping(BaseModel):
    candidate_index: int
    candidate_key: str
    candidate_label: str
    raw_value: str
    external_value: str | None
    external_unit: str | None
    external_data_type: str
    definition_id: str | None
    definition_key: str | None
    definition_label: str | None
    local_data_type: str | None
    local_value: str | None
    local_unit: str | None
    status: ParameterMappingStatus
    selectable: bool
    converted_value: str | None = None
    unit: str | None = None
    equal: bool | None = None
    reason: str | None = None


class ExternalMapResponse(BaseModel):
    snapshot_id: str
    provider: str
    external_id: str
    category_id: str
    parameters: list[ParameterMapping]


class ExternalMapRequest(BaseModel):
    snapshot_id: str = Field(min_length=1, max_length=64)
    category_id: str = Field(min_length=1, max_length=36)


class ExternalCompareRequest(BaseModel):
    part_id: str = Field(min_length=1, max_length=36)
    snapshot_id: str = Field(min_length=1, max_length=64)


class CompareField(BaseModel):
    field: str
    label: str
    local_value: str | None
    external_value: str | None
    different: bool
    selectable: bool
    requires_explicit_confirmation: bool
    external_blank: bool
    reason: str | None = None


class ExternalCompareResponse(BaseModel):
    part_id: str
    snapshot_id: str
    provider: str
    external_id: str
    source_url: str | None
    queried_at: datetime
    revision: int
    fields: list[CompareField]
    parameters: list[ParameterMapping]
    duplicate_candidates: list[DuplicateCandidateView]
    candidate: ExternalCandidate
    suggested_manufacturer_id: str | None = None


class ExternalApplyRequest(BaseModel):
    part_id: str = Field(min_length=1, max_length=36)
    snapshot_id: str = Field(min_length=1, max_length=64)
    revision: int = Field(ge=1)
    fields: list[CompareFieldName] = Field(default_factory=list)
    parameter_indexes: list[int] = Field(default_factory=list)
    manufacturer_id: str | None = Field(default=None, max_length=36)


class ExternalApplyResponse(BaseModel):
    part: PartDetail
    source: PartExternalSourceView


class ExternalPartCreateRequest(BaseModel):
    snapshot_id: str = Field(min_length=1, max_length=64)
    part: PartCreate
    applied_fields: list[str] = Field(default_factory=list, max_length=100)


class ExternalSourceRecordInput(BaseModel):
    """Internal record written inside the part create/update transaction."""

    provider: str = Field(min_length=1, max_length=32)
    external_id: str = Field(min_length=1, max_length=200)
    source_url: str | None = Field(default=None, max_length=2048)
    queried_at: datetime
    action: Literal["create", "update"]
    applied_fields: list[str] = Field(default_factory=list)
