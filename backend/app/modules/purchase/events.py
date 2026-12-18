"""Purchase order webhook event helpers."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core.context import ServiceContext
from app.core.units import format_scaled
from app.models import PurchaseOrder
from app.modules.webhook.events import publish_event


def publish_purchase_order_event(
    session: Session,
    ctx: ServiceContext,
    *,
    event_type: str,
    order: PurchaseOrder,
    enabled: bool,
    extra: dict[str, Any] | None = None,
) -> None:
    items: list[dict[str, Any]] = []
    context: dict[str, Any] = {}
    for item in order.items:
        part = item.part
        if part is None:
            continue
        items.append(
            {
                "part_id": part.id,
                "internal_code": part.internal_code,
                "quantity": format_scaled(item.qty_ordered, part.quantity_scale),
                "qty_received": format_scaled(item.qty_received, part.quantity_scale),
                "qty_cancelled": format_scaled(item.qty_cancelled, part.quantity_scale),
                "base_unit": part.base_unit,
                "quantity_scale": part.quantity_scale,
            }
        )
    if len(items) == 1:
        item = order.items[0]
        part = item.part
        if part is not None:
            context = {
                "part_id": part.id,
                "category_id": part.category_id,
                "manufacturer_id": part.manufacturer_id,
            }
    publish_event(
        session,
        event_type=event_type,
        object_type="purchase_order",
        object_id=order.id,
        data={
            "order_id": order.id,
            "order_no": order.order_no,
            "supplier_id": order.supplier_id,
            "state": order.state,
            "items": items,
            **(extra or {}),
        },
        context=context,
        request_id=ctx.request_id,
        enabled=enabled,
    )
