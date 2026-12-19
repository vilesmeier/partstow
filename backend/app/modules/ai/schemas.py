from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.modules.comparison.schemas import ComparisonCriterion


class AiProviderConfigUpdate(BaseModel):
    enabled: bool | None = None
    task_models: dict[str, str] | None = Field(default=None, max_length=20)
    data_policy: str | None = Field(default=None, max_length=2000)


class AiProviderInfo(BaseModel):
    provider: str
    display_name: str
    configured: bool
    enabled: bool
    available: bool
    api_base: str | None
    api_key_configured: bool
    credential_source: str
    default_model: str | None
    task_models: dict[str, str]
    capabilities: dict[str, bool]
    data_policy: str
    limits: dict[str, Any]
    notes: list[str]


class AiPublicInfo(BaseModel):
    provider: str
    configured: bool
    enabled: bool
    available: bool
    capabilities: dict[str, bool]
    data_policy: str
    limits: dict[str, Any]
    notes: list[str]


class AiConnectionTestResult(BaseModel):
    ok: bool
    job_id: str
    code: str | None = None
    message: str | None = None
    latency_ms: int | None = None
    model: str | None = None
    usage: dict[str, int] | None = None


class AiJobView(BaseModel):
    id: str
    kind: str
    status: str
    provider: str
    model: str | None
    task: str
    part_id: str | None
    attachment_id: str | None
    error_code: str | None
    error_message: str | None
    usage: dict[str, Any] | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class AiJobDetail(AiJobView):
    request_id: str | None
    result: dict[str, Any] | None


class AiPartCandidateRequest(BaseModel):
    mpn: str | None = Field(default=None, max_length=200)
    supplier_sku: str | None = Field(default=None, max_length=128)
    description: str | None = Field(default=None, max_length=5000)
    datasheet_attachment_id: str | None = Field(default=None, max_length=36)
    part_id: str | None = Field(default=None, max_length=36)
    category_id: str | None = Field(default=None, max_length=36)
    instructions: str | None = Field(default=None, max_length=2000)
    confirm_send: bool = False


class AiDatasheetParseRequest(BaseModel):
    part_id: str = Field(min_length=1, max_length=36)
    attachment_id: str = Field(min_length=1, max_length=36)
    instructions: str | None = Field(default=None, max_length=2000)
    confirm_send: bool = False


class AiSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    confirm_send: bool = False
    limit: int = Field(default=20, ge=1, le=50)


class AiCompareSummaryRequest(BaseModel):
    part_ids: list[str] = Field(min_length=2, max_length=10)
    parameter_keys: list[str] | None = Field(default=None, max_length=100)
    criteria: list[ComparisonCriterion] = Field(default_factory=list, max_length=20)
    package: str | None = Field(default=None, max_length=100)
    min_available: str | None = Field(default=None, max_length=64)
    confirm_send: bool = False


class AiCompareSummaryResponse(BaseModel):
    job_id: str
    summary: str
    key_differences: list[str]
    caveats: list[str]
    missing_information: list[str]


class AiExtractionCandidateView(BaseModel):
    id: str
    job_id: str
    part_id: str
    attachment_id: str | None
    parameter_definition_id: str | None
    parameter_key: str
    parameter_label: str
    raw_value: str | None
    min_value: str | None
    typ_value: str | None
    max_value: str | None
    raw_unit: str | None
    normalized_value: str | None
    normalized_unit: str | None
    value_kind: str
    conditions: str | None
    qualification: str | None
    device_variant: str | None
    variant_conflict: bool
    page: int | None
    evidence: str | None
    status: str
    review_note: str | None
    reviewed_by: str | None
    reviewed_at: datetime | None
    applied_at: datetime | None


class AiExtractionCandidateUpdate(BaseModel):
    status: Literal["pending", "approved", "rejected"] | None = None
    normalized_value: str | None = Field(default=None, max_length=100)
    normalized_unit: str | None = Field(default=None, max_length=32)
    raw_unit: str | None = Field(default=None, max_length=64)
    value_kind: Literal["single", "min", "typ", "max"] | None = None
    parameter_definition_id: str | None = Field(default=None, max_length=36)
    variant_confirmed: bool | None = None
    review_note: str | None = Field(default=None, max_length=2000)


class AiExtractionApplyRequest(BaseModel):
    part_id: str = Field(min_length=1, max_length=36)
    candidate_ids: list[str] = Field(min_length=1, max_length=200)
    revision: int = Field(ge=1)


class AiSearchResultView(BaseModel):
    target: str
    items: list[dict[str, Any]]
    total: int
    page: int
    page_size: int
    assumptions: list[str] = Field(default_factory=list)
    resolved: dict[str, Any] = Field(default_factory=dict)


class AiSearchResponse(BaseModel):
    job_id: str
    query: str
    target: str
    conditions: dict[str, Any]
    explanation: str | None
    results: AiSearchResultView


# ------------------------------------------------------------------ AI output contracts


class AiPartOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category_id: str | None = None
    name: str | None = Field(default=None, max_length=200)
    mpn: str | None = Field(default=None, max_length=200)
    manufacturer_name: str | None = Field(default=None, max_length=200)
    package: str | None = Field(default=None, max_length=100)
    description: str | None = Field(default=None, max_length=10000)
    base_unit: str | None = Field(default=None, max_length=32)
    tags: list[str] = Field(default_factory=list, max_length=50)
    parameters: list["AiPartParameterSuggestion"] = Field(default_factory=list, max_length=100)
    warnings: list[str] = Field(default_factory=list, max_length=50)


class AiPartParameterSuggestion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(min_length=1, max_length=64)
    value: str | None = Field(default=None, max_length=200)
    unit: str | None = Field(default=None, max_length=64)
    confidence: float | None = Field(default=None, ge=0, le=1)
    evidence: str | None = Field(default=None, max_length=500)


class AiDatasheetOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    device_variants: list[str] = Field(default_factory=list, max_length=20)
    parameters: list["AiDatasheetParameterSuggestion"] = Field(default_factory=list, max_length=300)
    warnings: list[str] = Field(default_factory=list, max_length=50)


class AiDatasheetParameterSuggestion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(min_length=1, max_length=64)
    label: str | None = Field(default=None, max_length=200)
    value: str | None = Field(default=None, max_length=200)
    min: str | None = Field(default=None, max_length=100)
    typ: str | None = Field(default=None, max_length=100)
    max: str | None = Field(default=None, max_length=100)
    unit: str | None = Field(default=None, max_length=64)
    conditions: str | None = Field(default=None, max_length=500)
    qualification: str | None = Field(default=None, max_length=32)
    page: int | None = Field(default=None, ge=0, le=100000)
    evidence: str | None = Field(default=None, max_length=1000)
    device_variant: str | None = Field(default=None, max_length=200)
    confidence: float | None = Field(default=None, ge=0, le=1)


class AiParameterFilterOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(min_length=1, max_length=64)
    label: str | None = Field(default=None, max_length=200)
    min: str | None = Field(default=None, max_length=64)
    max: str | None = Field(default=None, max_length=64)
    unit: str | None = Field(default=None, max_length=32)


class AiPartsQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    q: str | None = Field(default=None, max_length=200)
    category: str | None = Field(default=None, max_length=200)
    manufacturer: str | None = Field(default=None, max_length=200)
    package: str | None = Field(default=None, max_length=100)
    tag: str | None = Field(default=None, max_length=100)
    status: Literal["active", "inactive", "archived"] | None = None
    stock_status: Literal["in_stock", "low_stock", "out_of_stock"] | None = None
    parameters: list[AiParameterFilterOutput] = Field(default_factory=list, max_length=20)


class AiProjectsQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    q: str | None = Field(default=None, max_length=200)
    status: Literal["active", "archived"] | None = None
    part: str | None = Field(default=None, max_length=200)


class AiShortageQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project: str = Field(min_length=1, max_length=200)
    bom: str | None = Field(default=None, max_length=200)
    version: str | None = Field(default=None, max_length=50)
    planned_quantity: int | None = Field(default=None, ge=1, le=1000000)


class AiPurchaseQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    q: str | None = Field(default=None, max_length=200)
    state: (
        Literal[
            "draft",
            "ordered",
            "partially_received",
            "received",
            "cancelled",
            "closed_partial",
        ]
        | None
    ) = None
    part: str | None = Field(default=None, max_length=200)


class AiPartUsageQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    part: str = Field(min_length=1, max_length=200)
    include_subassemblies: bool = True


class AiBomDiffQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project: str = Field(min_length=1, max_length=200)
    bom: str | None = Field(default=None, max_length=200)
    base_version: str = Field(min_length=1, max_length=50)
    other_version: str = Field(min_length=1, max_length=50)


class AiSearchOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target: Literal[
        "parts",
        "projects",
        "shortage",
        "purchase_orders",
        "part_usage",
        "bom_diff",
    ]
    explanation: str | None = Field(default=None, max_length=1000)
    parts: AiPartsQuery | None = None
    projects: AiProjectsQuery | None = None
    shortage: AiShortageQuery | None = None
    purchase_orders: AiPurchaseQuery | None = None
    part_usage: AiPartUsageQuery | None = None
    bom_diff: AiBomDiffQuery | None = None


class AiCompareSummaryOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    summary: str = Field(min_length=1, max_length=4000)
    key_differences: list[str] = Field(default_factory=list, max_length=50)
    caveats: list[str] = Field(default_factory=list, max_length=50)
    missing_information: list[str] = Field(default_factory=list, max_length=50)


AiPartOutput.model_rebuild()
AiDatasheetOutput.model_rebuild()


class AiBomDiffSummaryRequest(BaseModel):
    base_version_id: str = Field(min_length=1, max_length=36)
    other_version_id: str = Field(min_length=1, max_length=36)
    planned_quantity: int = Field(default=1, ge=1, le=2_147_483_647)
    confirm_send: bool = False


class AiBomShortageSummaryRequest(BaseModel):
    bom_version_id: str = Field(min_length=1, max_length=36)
    planned_quantity: int = Field(default=1, ge=1, le=2_147_483_647)
    confirm_send: bool = False


class AiImportSummaryRequest(BaseModel):
    import_job_id: str = Field(min_length=1, max_length=36)
    confirm_send: bool = False


class AiBomSummaryOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    summary: str = Field(min_length=1, max_length=4000)
    key_changes: list[str] = Field(default_factory=list, max_length=50)
    risks: list[str] = Field(default_factory=list, max_length=50)
    caveats: list[str] = Field(default_factory=list, max_length=50)
    missing_information: list[str] = Field(default_factory=list, max_length=50)


class AiBomSummaryResponse(BaseModel):
    job_id: str
    summary: str
    key_changes: list[str]
    risks: list[str]
    caveats: list[str]
    missing_information: list[str]


class AiBomItemCandidateRequest(BaseModel):
    bom_item_id: str = Field(min_length=1, max_length=36)
    category_id: str | None = Field(default=None, max_length=36)
    instructions: str | None = Field(default=None, max_length=2000)
    confirm_send: bool = False
