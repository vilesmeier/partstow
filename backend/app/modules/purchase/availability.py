"""Shared purchase quantity calculations used by shortage and merge logic."""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Part, PurchaseItem, PurchaseOrder

IN_TRANSIT_ORDER_STATES = ("ordered", "partially_received")


def in_transit_quantities(session: Session, part_ids: Iterable[str]) -> dict[str, int]:
    ids = list(dict.fromkeys(part_ids))
    if not ids:
        return {}
    rows = session.execute(
        select(
            PurchaseItem.part_id,
            func.coalesce(
                func.sum(
                    PurchaseItem.qty_ordered
                    - PurchaseItem.qty_cancelled
                    - PurchaseItem.qty_received
                ),
                0,
            ),
        )
        .join(PurchaseOrder, PurchaseOrder.id == PurchaseItem.purchase_order_id)
        .where(
            PurchaseItem.part_id.in_(ids),
            PurchaseOrder.state.in_(IN_TRANSIT_ORDER_STATES),
        )
        .group_by(PurchaseItem.part_id)
    ).all()
    return {row[0]: int(row[1] or 0) for row in rows}


def in_transit_by_unit(session: Session) -> list[dict[str, str]]:
    rows = session.execute(
        select(
            Part.base_unit,
            Part.quantity_scale,
            PurchaseItem.qty_ordered - PurchaseItem.qty_cancelled - PurchaseItem.qty_received,
        )
        .join(PurchaseOrder, PurchaseOrder.id == PurchaseItem.purchase_order_id)
        .join(Part, Part.id == PurchaseItem.part_id)
        .where(PurchaseOrder.state.in_(IN_TRANSIT_ORDER_STATES))
    ).all()
    totals: dict[str, Decimal] = {}
    for unit, scale, quantity in rows:
        pending = int(quantity or 0)
        if pending <= 0:
            continue
        totals[unit] = totals.get(unit, Decimal(0)) + Decimal(pending).scaleb(-int(scale))
    return [
        {
            "unit": unit,
            "quantity": format(total.normalize(), "f") if total != 0 else "0",
        }
        for unit, total in sorted(totals.items())
    ]
