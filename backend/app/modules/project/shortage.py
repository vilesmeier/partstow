"""BOM shortage calculation with explicit unit conversion and pending rows."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.errors import NotFoundError
from app.core.types import utcnow
from app.core.units import (
    MAX_SCALED,
    convert_inventory_decimal,
    format_scaled,
    parse_scaled,
)
from app.models import Bom, BomItem, BomVersion, Location, Part, StockItem, StockLot
from app.modules.inventory.service import part_stock_quantities
from app.modules.project.schemas import (
    ShortagePartView,
    ShortagePendingItemView,
    ShortageView,
    StockLocationQuantityView,
)
from app.modules.purchase.availability import in_transit_quantities


def load_version_for_shortage(session: Session, version_id: str) -> BomVersion:
    version = session.scalar(
        select(BomVersion)
        .options(
            joinedload(BomVersion.bom).joinedload(Bom.project),
            selectinload(BomVersion.items).joinedload(BomItem.part).joinedload(Part.manufacturer),
        )
        .where(BomVersion.id == version_id)
        .execution_options(populate_existing=True)
    )
    if version is None:
        raise NotFoundError("BOM version not found", code="bom_version_not_found")
    return version


def _pending_item(
    item: BomItem,
    *,
    reason: str,
    message: str,
) -> ShortagePendingItemView:
    part = item.part
    return ShortagePendingItemView(
        bom_item_id=item.id,
        sort_order=item.sort_order,
        designators=item.designators,
        quantity=format_scaled(item.quantity, item.quantity_scale),
        quantity_scale=item.quantity_scale,
        unit=item.unit,
        raw_internal_code=item.raw_internal_code,
        raw_manufacturer=item.raw_manufacturer,
        raw_mpn=item.raw_mpn,
        raw_name=item.raw_name,
        raw_package=item.raw_package,
        part_id=item.part_id,
        part_internal_code=part.internal_code if part else None,
        part_name=part.name if part else None,
        part_base_unit=part.base_unit if part else None,
        part_quantity_scale=part.quantity_scale if part else None,
        reason=reason,
        message=message,
    )


def _convert_item_quantity(item: BomItem, part: Part) -> tuple[int, str | None]:
    quantity = Decimal(item.quantity).scaleb(-item.quantity_scale)
    try:
        converted = convert_inventory_decimal(quantity, item.unit, part.base_unit)
    except ValueError:
        return 0, "unit_incompatible"
    try:
        scaled = parse_scaled(converted, part.quantity_scale, "quantity")
    except ValueError:
        return 0, "quantity_precision"
    return scaled, None


def bom_item_pending_reason(item: BomItem) -> str | None:
    if item.part is None:
        return "unmatched_part"
    converted, issue = _convert_item_quantity(item, item.part)
    if issue is not None:
        return issue
    if converted <= 0:
        return "quantity_precision"
    return None


def _location_quantities(
    session: Session, part_ids: list[str]
) -> dict[str, list[StockLocationQuantityView]]:
    if not part_ids:
        return {}
    rows = session.execute(
        select(
            StockLot.part_id,
            Location.id,
            Location.code,
            Location.name,
            Location.availability,
            Part.quantity_scale,
            func.sum(StockItem.quantity),
        )
        .select_from(StockItem)
        .join(StockLot, StockLot.id == StockItem.lot_id)
        .join(Location, Location.id == StockItem.location_id)
        .join(Part, Part.id == StockLot.part_id)
        .where(
            StockLot.part_id.in_(part_ids),
            StockItem.quantity > 0,
        )
        .group_by(
            StockLot.part_id,
            Location.id,
            Location.code,
            Location.name,
            Location.availability,
            Part.quantity_scale,
        )
        .order_by(Location.code, Location.name, Location.id)
    ).all()
    result: dict[str, list[StockLocationQuantityView]] = {}
    for part_id, location_id, code, name, availability, scale, quantity in rows:
        result.setdefault(part_id, []).append(
            StockLocationQuantityView(
                location_id=location_id,
                location_code=code,
                location_name=name,
                availability=availability,
                quantity=format_scaled(int(quantity or 0), int(scale)),
            )
        )
    return result


def analyze_shortage(session: Session, version: BomVersion, planned_quantity: int) -> ShortageView:
    if planned_quantity < 1:
        raise ValueError("planned_quantity must be positive")
    pending: list[ShortagePendingItemView] = []
    contributions: dict[str, dict[str, Any]] = {}

    ordered_items = sorted(version.items, key=lambda row: (row.sort_order, row.created_at, row.id))
    for item in ordered_items:
        if item.part is None:
            pending.append(
                _pending_item(
                    item,
                    reason="unmatched_part",
                    message="No part is matched to this BOM row",
                )
            )
            continue
        converted, issue = _convert_item_quantity(item, item.part)
        if issue == "unit_incompatible":
            pending.append(
                _pending_item(
                    item,
                    reason=issue,
                    message=(
                        f"BOM unit {item.unit} cannot be converted to part base unit "
                        f"{item.part.base_unit}"
                    ),
                )
            )
            continue
        if issue == "quantity_precision":
            pending.append(
                _pending_item(
                    item,
                    reason=issue,
                    message=(
                        "Converted quantity cannot be represented exactly at the part's "
                        "fixed precision"
                    ),
                )
            )
            continue
        if converted <= 0:
            pending.append(
                _pending_item(
                    item,
                    reason="quantity_precision",
                    message="Converted quantity must be positive",
                )
            )
            continue
        entry = contributions.setdefault(
            item.part_id,
            {
                "part": item.part,
                "per_unit": 0,
                "items": [],
            },
        )
        entry["per_unit"] += converted
        entry["items"].append(item)

    part_ids: list[str] = []
    for part_id, entry in list(contributions.items()):
        per_unit = int(entry["per_unit"])
        if per_unit > MAX_SCALED // planned_quantity:
            for item in entry["items"]:
                pending.append(
                    _pending_item(
                        item,
                        reason="quantity_overflow",
                        message="Calculated requirement exceeds the fixed-precision limit",
                    )
                )
            contributions.pop(part_id)
            continue
        part_ids.append(part_id)

    stock = part_stock_quantities(session, part_ids)
    transit = in_transit_quantities(session, part_ids)
    locations = _location_quantities(session, part_ids)

    parts: list[ShortagePartView] = []
    for part_id in part_ids:
        entry = contributions[part_id]
        part: Part = entry["part"]
        scale = part.quantity_scale
        per_unit = int(entry["per_unit"])
        requirement = per_unit * planned_quantity
        available, physical = stock.get(part_id, (0, 0))
        in_transit = transit.get(part_id, 0)
        items: list[BomItem] = entry["items"]
        parts.append(
            ShortagePartView(
                part_id=part.id,
                internal_code=part.internal_code,
                name=part.name,
                manufacturer_name=part.manufacturer.name if part.manufacturer else None,
                mpn=part.mpn,
                package=part.package,
                base_unit=part.base_unit,
                quantity_scale=scale,
                per_unit_quantity=format_scaled(per_unit, scale),
                requirement=format_scaled(requirement, scale),
                physical_stock=format_scaled(physical, scale),
                available_stock=format_scaled(available, scale),
                in_transit=format_scaled(in_transit, scale),
                realtime_shortage=format_scaled(max(0, requirement - available), scale),
                projected_shortage=format_scaled(
                    max(0, requirement - available - in_transit), scale
                ),
                stock_locations=locations.get(part_id, []),
                bom_item_ids=[item.id for item in items],
                designators=[item.designators for item in items if item.designators],
            )
        )
    parts.sort(key=lambda view: (view.internal_code, view.part_id))
    pending.sort(key=lambda view: (view.sort_order, view.bom_item_id))
    bom = version.bom
    project = bom.project
    return ShortageView(
        bom_version_id=version.id,
        bom_id=bom.id,
        project_id=project.id,
        project_code=project.code,
        project_name=project.name,
        bom_code=bom.code,
        bom_name=bom.name,
        version=version.version,
        state=version.state,
        planned_quantity=planned_quantity,
        calculated_at=utcnow(),
        parts=parts,
        pending=pending,
    )
