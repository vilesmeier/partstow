from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response, status

from app.api.deps import PageDep, get_service_context, require_permission
from app.core.context import ServiceContext
from app.core.schemas import Page
from app.modules.auth.permissions import PERMISSION_SYSTEM_ADMIN
from app.modules.webhook.schemas import (
    WebhookDeliveryDetail,
    WebhookDeliveryView,
    WebhookEventTypeView,
    WebhookSecretRotateResponse,
    WebhookSubscriptionCreate,
    WebhookSubscriptionCreated,
    WebhookSubscriptionUpdate,
    WebhookSubscriptionView,
    WebhookTestResult,
)
from app.modules.webhook.service import WebhookService

router = APIRouter(
    prefix="/webhooks",
    tags=["webhooks"],
    dependencies=[Depends(require_permission(PERMISSION_SYSTEM_ADMIN))],
)


def _service(request: Request) -> WebhookService:
    return request.app.state.webhook_service


@router.get("/events", response_model=list[WebhookEventTypeView])
def list_webhook_event_types(request: Request) -> list[WebhookEventTypeView]:
    return _service(request).list_event_types()


@router.get("/subscriptions", response_model=list[WebhookSubscriptionView])
def list_webhook_subscriptions(request: Request) -> list[WebhookSubscriptionView]:
    return _service(request).list_subscriptions()


@router.post(
    "/subscriptions",
    response_model=WebhookSubscriptionCreated,
    status_code=status.HTTP_201_CREATED,
)
def create_webhook_subscription(
    payload: WebhookSubscriptionCreate,
    request: Request,
    ctx: Annotated[ServiceContext, Depends(get_service_context)],
) -> WebhookSubscriptionCreated:
    return _service(request).create_subscription(ctx, payload)


@router.get("/subscriptions/{subscription_id}", response_model=WebhookSubscriptionView)
def get_webhook_subscription(subscription_id: str, request: Request) -> WebhookSubscriptionView:
    return _service(request).get_subscription(subscription_id)


@router.patch("/subscriptions/{subscription_id}", response_model=WebhookSubscriptionView)
def update_webhook_subscription(
    subscription_id: str,
    payload: WebhookSubscriptionUpdate,
    request: Request,
    ctx: Annotated[ServiceContext, Depends(get_service_context)],
) -> WebhookSubscriptionView:
    return _service(request).update_subscription(ctx, subscription_id, payload)


@router.delete("/subscriptions/{subscription_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_webhook_subscription(
    subscription_id: str,
    request: Request,
    ctx: Annotated[ServiceContext, Depends(get_service_context)],
) -> Response:
    _service(request).delete_subscription(ctx, subscription_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/subscriptions/{subscription_id}/rotate-secret",
    response_model=WebhookSecretRotateResponse,
)
def rotate_webhook_secret(
    subscription_id: str,
    request: Request,
    ctx: Annotated[ServiceContext, Depends(get_service_context)],
) -> WebhookSecretRotateResponse:
    return _service(request).rotate_secret(ctx, subscription_id)


@router.post("/subscriptions/{subscription_id}/test", response_model=WebhookTestResult)
def test_webhook_subscription(
    subscription_id: str,
    request: Request,
    ctx: Annotated[ServiceContext, Depends(get_service_context)],
) -> WebhookTestResult:
    return _service(request).test_delivery(ctx, subscription_id)


@router.get("/deliveries", response_model=Page[WebhookDeliveryView])
def list_webhook_deliveries(
    request: Request,
    page: PageDep,
    subscription_id: str | None = Query(default=None, max_length=36),
    status_filter: str | None = Query(default=None, alias="status", max_length=16),
    event_type: str | None = Query(default=None, max_length=64),
    sort: str | None = Query(default=None, max_length=40),
) -> Page[WebhookDeliveryView]:
    return _service(request).list_deliveries(
        page=page,
        subscription_id=subscription_id,
        status=status_filter,
        event_type=event_type,
        sort=sort,
    )


@router.get("/deliveries/{delivery_id}", response_model=WebhookDeliveryDetail)
def get_webhook_delivery(delivery_id: str, request: Request) -> WebhookDeliveryDetail:
    return _service(request).get_delivery(delivery_id)


@router.post("/deliveries/{delivery_id}/retry", response_model=WebhookDeliveryView)
def retry_webhook_delivery(
    delivery_id: str,
    request: Request,
    ctx: Annotated[ServiceContext, Depends(get_service_context)],
) -> WebhookDeliveryView:
    return _service(request).retry_delivery(ctx, delivery_id)
