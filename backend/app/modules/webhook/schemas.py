from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class WebhookFilter(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category_id: str | None = Field(default=None, max_length=36)
    manufacturer_id: str | None = Field(default=None, max_length=36)
    part_id: str | None = Field(default=None, max_length=36)
    project_id: str | None = Field(default=None, max_length=36)


class WebhookSubscriptionCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    url: str = Field(min_length=1, max_length=2048)
    event_types: list[str] = Field(min_length=1, max_length=50)
    filter: WebhookFilter | None = None
    secret: str | None = Field(default=None, min_length=8, max_length=200)
    timeout_seconds: int = Field(default=10, ge=1, le=60)
    max_attempts: int = Field(default=5, ge=1, le=20)
    retry_backoff_seconds: int = Field(default=30, ge=0, le=3600)
    enabled: bool = True


class WebhookSubscriptionUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    url: str | None = Field(default=None, min_length=1, max_length=2048)
    event_types: list[str] | None = Field(default=None, min_length=1, max_length=50)
    filter: WebhookFilter | None = None
    secret: str | None = Field(default=None, min_length=8, max_length=200)
    timeout_seconds: int | None = Field(default=None, ge=1, le=60)
    max_attempts: int | None = Field(default=None, ge=1, le=20)
    retry_backoff_seconds: int | None = Field(default=None, ge=0, le=3600)
    enabled: bool | None = None


class WebhookSubscriptionView(BaseModel):
    id: str
    name: str
    url: str
    event_types: list[str]
    filter: WebhookFilter
    has_secret: bool
    timeout_seconds: int
    max_attempts: int
    retry_backoff_seconds: int
    enabled: bool
    created_by: str | None
    created_by_username: str | None
    created_at: datetime
    updated_at: datetime


class WebhookSubscriptionCreated(WebhookSubscriptionView):
    secret: str
    warning: str = "签名密钥只在此响应中返回一次；请立即配置到接收端。之后列表和查询不会返回密钥。"


class WebhookSecretRotateResponse(BaseModel):
    subscription: WebhookSubscriptionView
    secret: str
    warning: str = "签名密钥只在此响应中返回一次；请立即更新接收端。"


class WebhookEventTypeView(BaseModel):
    name: str
    description: str


class WebhookDeliveryView(BaseModel):
    id: str
    event_id: str
    event_type: str
    object_type: str
    object_id: str
    subscription_id: str
    subscription_name: str
    status: str
    attempt_count: int
    last_status_code: int | None
    last_error: str | None
    next_attempt_at: datetime | None
    last_attempt_at: datetime | None
    delivered_at: datetime | None
    created_at: datetime
    updated_at: datetime


class WebhookDeliveryDetail(WebhookDeliveryView):
    payload: dict


class WebhookTestResult(BaseModel):
    ok: bool
    status_code: int | None
    error: str | None
    latency_ms: int
    event_id: str
    delivery: WebhookDeliveryView
