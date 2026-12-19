"""Transactional outbox event emission for webhooks.

Business services call :func:`publish_event` inside their own database
transaction. The event row and one delivery row per matching active
subscription are committed or rolled back with the business change. No HTTP
delivery happens on this path.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.webhook.models import (
    WebhookDelivery,
    WebhookEvent,
    WebhookSubscription,
)

SCHEMA_VERSION = "1.0"

SUPPORTED_EVENT_TYPES: dict[str, str] = {
    "material.created": "物料建档成功",
    "material.updated": "物料更新成功",
    "inventory.received": "库存入库成功",
    "inventory.issued": "库存出库成功",
    "inventory.low_stock": "正常可用库存首次低于最低库存阈值",
    "inventory.stock_recovered": "库存从低库存状态恢复",
    "bom.published": "BOM 版本发布成功",
    "bom.version.created": "BOM 新版本创建成功",
    "bom.version.archived": "BOM 版本归档成功",
    "bom.items.changed": "BOM 明细批量编辑成功",
    "purchase.ordered": "采购订单确认下单",
    "purchase.received": "采购订单成功收货",
    "purchase.closed": "采购订单完成、取消或关闭",
}


def _event_types(subscription: WebhookSubscription) -> set[str]:
    return {str(item) for item in (subscription.event_types_json or [])}


def event_is_subscribed(
    session: Session,
    event_type: str,
    *,
    context: dict[str, Any] | None = None,
) -> bool:
    for subscription in session.scalars(
        select(WebhookSubscription).where(WebhookSubscription.enabled.is_(True))
    ).all():
        types = _event_types(subscription)
        if "*" not in types and event_type not in types:
            continue
        if _matches_filter(subscription, context or {}):
            return True
    return False


def _matches_filter(subscription: WebhookSubscription, context: dict[str, Any]) -> bool:
    filter_data = subscription.filter_json or {}
    if not isinstance(filter_data, dict):
        return False
    for key in ("category_id", "manufacturer_id", "part_id", "project_id"):
        expected = filter_data.get(key)
        if expected:
            if str(context.get(key) or "") != str(expected):
                return False
    return True


def publish_event(
    session: Session,
    *,
    event_type: str,
    object_type: str,
    object_id: str,
    data: dict[str, Any],
    context: dict[str, Any] | None = None,
    request_id: str | None = None,
    enabled: bool = True,
) -> str | None:
    """Record an outbox event and matching deliveries in the current transaction.

    Returns the event id when at least one active subscription matched,
    otherwise ``None`` and no rows are written.
    """
    if not enabled or event_type not in SUPPORTED_EVENT_TYPES:
        return None
    merged_context: dict[str, Any] = {**data, **(context or {})}
    if object_type == "part":
        merged_context.setdefault("part_id", object_id)
    if object_type == "project":
        merged_context.setdefault("project_id", object_id)
    subscriptions = [
        subscription
        for subscription in session.scalars(
            select(WebhookSubscription).where(WebhookSubscription.enabled.is_(True))
        ).all()
        if ("*" in _event_types(subscription) or event_type in _event_types(subscription))
        and _matches_filter(subscription, merged_context)
    ]
    if not subscriptions:
        return None
    event_id = str(uuid4())
    occurred_at = datetime.now(UTC)
    envelope = {
        "event_id": event_id,
        "event_type": event_type,
        "schema_version": SCHEMA_VERSION,
        "occurred_at": occurred_at.isoformat(),
        "object_type": object_type,
        "object_id": object_id,
        "request_id": request_id,
        "data": data,
    }
    event = WebhookEvent(
        id=event_id,
        event_type=event_type,
        schema_version=SCHEMA_VERSION,
        occurred_at=occurred_at,
        object_type=object_type,
        object_id=object_id,
        request_id=request_id,
        payload_json=envelope,
    )
    session.add(event)
    for subscription in subscriptions:
        session.add(
            WebhookDelivery(
                event_id=event_id,
                subscription_id=subscription.id,
                status="pending",
                attempt_count=0,
                next_attempt_at=occurred_at,
            )
        )
    return event_id
