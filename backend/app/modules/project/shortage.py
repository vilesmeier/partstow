"""BOM shortage calculation with multi-level explosion, DNP and pending rows."""

from __future__ import annotations

import time
from decimal import Decimal, localcontext
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.errors import ConflictError, NotFoundError
from app.core.types import utcnow
from app.core.units import (
    MAX_SCALED,
    convert_inventory_decimal,
    format_scaled,
    normalize_unit,
    parse_scaled,
)
from app.models import Bom, BomItem, BomVersion, Location, Part, StockItem, StockLot
from app.modules.inventory.service import part_stock_quantities
from app.modules.project.matching import (
    CHILD_BOM_COUNT_UNITS,
    MAX_BOM_DEPTH,
    MAX_BOM_EXPANSION_NODES,
    MAX_BOM_EXPANSION_SECONDS,
)
from app.modules.project.schemas import (
    BomPathStepView,
    BomPlanAnalysisView,
    BomPlanOverlapWarningView,
    BomPlanPartView,
    BomPlanRootRequirementView,
    BomPlanRootView,
    ShortageExcludedItemView,
    ShortagePartView,
    ShortagePendingItemView,
    ShortageSourceView,
    ShortageView,
    StockLocationQuantityView,
    StockLotQuantityView,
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


def _load_child_version(session: Session, version_id: str) -> BomVersion | None:
    return session.scalar(
        select(BomVersion)
        .options(
            joinedload(BomVersion.bom).joinedload(Bom.project),
            selectinload(BomVersion.items).joinedload(BomItem.part).joinedload(Part.manufacturer),
        )
        .where(BomVersion.id == version_id)
        .execution_options(populate_existing=True)
    )


def _path_step(version: BomVersion, item: BomItem) -> BomPathStepView:
    bom = version.bom
    project = bom.project
    return BomPathStepView(
        project_id=project.id,
        project_code=project.code,
        project_name=project.name,
        bom_id=bom.id,
        bom_code=bom.code,
        bom_name=bom.name,
        bom_version_id=version.id,
        version=version.version,
        state=version.state,
        bom_item_id=item.id,
        designators=item.designators,
        quantity=format_scaled(item.quantity, item.quantity_scale),
        quantity_scale=item.quantity_scale,
        unit=item.unit,
        dnp=bool(item.dnp),
        enabled=bool(item.enabled),
        child_bom_version_id=item.child_bom_version_id,
    )


def _pending_item(
    item: BomItem,
    *,
    reason: str,
    message: str,
    path: list[BomPathStepView],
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
        path=path,
    )


def _excluded_item(
    item: BomItem,
    *,
    path: list[BomPathStepView],
    reason: str,
    message: str,
) -> ShortageExcludedItemView:
    part = item.part
    return ShortageExcludedItemView(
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
        reason=reason,
        message=message,
        path=path,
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
    if item.dnp or not item.enabled:
        return None
    if item.child_bom_version_id is not None:
        # Sub-BOM references are validated and exploded by shortage analysis.
        return None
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


def _lot_quantities(session: Session, part_ids: list[str]) -> dict[str, list[StockLotQuantityView]]:
    if not part_ids:
        return {}
    rows = session.execute(
        select(
            StockLot.part_id,
            StockLot.id,
            StockLot.lot_code,
            StockLot.external_lot,
            Location.id,
            Location.code,
            Location.name,
            Location.availability,
            Part.quantity_scale,
            StockItem.quantity,
        )
        .select_from(StockItem)
        .join(StockLot, StockLot.id == StockItem.lot_id)
        .join(Location, Location.id == StockItem.location_id)
        .join(Part, Part.id == StockLot.part_id)
        .where(
            StockLot.part_id.in_(part_ids),
            StockItem.quantity > 0,
        )
        .order_by(
            StockLot.lot_code,
            Location.code,
            Location.name,
            StockLot.id,
            Location.id,
        )
    ).all()
    result: dict[str, list[StockLotQuantityView]] = {}
    for (
        part_id,
        lot_id,
        lot_code,
        external_lot,
        location_id,
        location_code,
        location_name,
        availability,
        scale,
        quantity,
    ) in rows:
        result.setdefault(part_id, []).append(
            StockLotQuantityView(
                lot_id=lot_id,
                lot_code=lot_code,
                external_lot=external_lot,
                location_id=location_id,
                location_code=location_code,
                location_name=location_name,
                availability=availability,
                quantity=format_scaled(int(quantity or 0), int(scale)),
            )
        )
    return result


def _quantity_text(scaled_value: Decimal, scale: int) -> str:
    if scaled_value == scaled_value.to_integral_value():
        return format_scaled(int(scaled_value), scale)
    return format(scaled_value.scaleb(-scale), "f")


def _decimal_text(value: Decimal) -> str:
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


class _ExpansionLimitError(Exception):
    def __init__(
        self,
        *,
        code: str,
        message: str,
        item: BomItem,
        path: list[BomPathStepView],
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.item = item
        self.path = path


def _path_key(path: list[BomPathStepView]) -> tuple[Any, ...]:
    return tuple((step.bom_version_id, step.bom_item_id) for step in path)


def analyze_shortage(session: Session, version: BomVersion, planned_quantity: int) -> ShortageView:
    if planned_quantity < 1:
        raise ValueError("planned_quantity must be positive")
    pending: list[ShortagePendingItemView] = []
    excluded: list[ShortageExcludedItemView] = []
    contributions: dict[str, dict[str, Any]] = {}
    version_cache: dict[str, BomVersion] = {version.id: version}
    is_multi_level = False
    start_time = time.monotonic()
    nodes_visited = 0

    with localcontext() as decimal_context:
        decimal_context.prec = 60

        def walk(
            current_version: BomVersion,
            multiplier: Decimal,
            path: list[BomPathStepView],
            ancestors: set[str],
            depth: int,
        ) -> None:
            nonlocal is_multi_level
            ordered_items = sorted(
                current_version.items,
                key=lambda row: (row.sort_order, row.created_at, row.id),
            )
            nonlocal nodes_visited
            for item in ordered_items:
                step = _path_step(current_version, item)
                item_path = [*path, step]
                nodes_visited += 1
                if nodes_visited > MAX_BOM_EXPANSION_NODES:
                    raise _ExpansionLimitError(
                        code="expansion_node_limit_exceeded",
                        message=(
                            "BOM expansion exceeded the supported node limit; "
                            "results are incomplete"
                        ),
                        item=item,
                        path=item_path,
                    )
                if time.monotonic() - start_time > MAX_BOM_EXPANSION_SECONDS:
                    raise _ExpansionLimitError(
                        code="expansion_time_limit_exceeded",
                        message=(
                            "BOM expansion exceeded the supported calculation time; "
                            "results are incomplete"
                        ),
                        item=item,
                        path=item_path,
                    )
                if item.child_bom_version_id is not None:
                    is_multi_level = True
                if item.dnp or not item.enabled:
                    excluded.append(
                        _excluded_item(
                            item,
                            path=item_path,
                            reason="dnp" if item.dnp else "disabled",
                            message=(
                                "Marked do not populate (DNP); excluded from requirements"
                                if item.dnp
                                else "Row is disabled; excluded from requirements"
                            ),
                        )
                    )
                    continue
                if item.child_bom_version_id is not None:
                    if item.part_id is not None:
                        pending.append(
                            _pending_item(
                                item,
                                reason="bom_item_part_and_child_conflict",
                                message="Sub-BOM reference must not also reference a part",
                                path=item_path,
                            )
                        )
                        continue
                    if normalize_unit(item.unit).casefold() not in CHILD_BOM_COUNT_UNITS:
                        pending.append(
                            _pending_item(
                                item,
                                reason="child_bom_unit_invalid",
                                message="Sub-BOM reference uses a non-count unit",
                                path=item_path,
                            )
                        )
                        continue
                    child = version_cache.get(item.child_bom_version_id)
                    if child is None:
                        child = _load_child_version(session, item.child_bom_version_id)
                        if child is not None:
                            version_cache[child.id] = child
                    if child is None:
                        pending.append(
                            _pending_item(
                                item,
                                reason="child_bom_version_missing",
                                message="Referenced child BOM version no longer exists",
                                path=item_path,
                            )
                        )
                        continue
                    if child.id in ancestors:
                        pending.append(
                            _pending_item(
                                item,
                                reason="subassembly_cycle",
                                message="Sub-BOM reference creates a cycle",
                                path=item_path,
                            )
                        )
                        continue
                    if child.state not in {"released", "archived"}:
                        pending.append(
                            _pending_item(
                                item,
                                reason="child_bom_version_not_locked",
                                message="Referenced child BOM version is not released or archived",
                                path=item_path,
                            )
                        )
                        continue
                    if depth >= MAX_BOM_DEPTH:
                        pending.append(
                            _pending_item(
                                item,
                                reason="subassembly_depth_exceeded",
                                message="Sub-BOM nesting exceeds the supported depth",
                                path=item_path,
                            )
                        )
                        continue
                    child_quantity = Decimal(item.quantity).scaleb(-item.quantity_scale)
                    walk(
                        child,
                        multiplier * child_quantity,
                        item_path,
                        ancestors | {child.id},
                        depth + 1,
                    )
                    continue
                if item.part is None:
                    pending.append(
                        _pending_item(
                            item,
                            reason="unmatched_part",
                            message="No part is matched to this BOM row",
                            path=item_path,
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
                            path=item_path,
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
                            path=item_path,
                        )
                    )
                    continue
                if converted <= 0:
                    pending.append(
                        _pending_item(
                            item,
                            reason="quantity_precision",
                            message="Converted quantity must be positive",
                            path=item_path,
                        )
                    )
                    continue
                part = item.part
                per_top_scaled = Decimal(converted) * multiplier
                entry = contributions.setdefault(
                    part.id,
                    {
                        "part": part,
                        "per_top_scaled": Decimal(0),
                        "sources": [],
                        "entries": [],
                    },
                )
                entry["per_top_scaled"] += per_top_scaled
                entry["sources"].append(
                    ShortageSourceView(
                        path=item_path,
                        level=len(item_path),
                        leaf_bom_item_id=item.id,
                        root_multiplier=_decimal_text(multiplier),
                        per_unit_quantity=_quantity_text(per_top_scaled, part.quantity_scale),
                    )
                )
                entry["entries"].append((item, item_path))

        try:
            walk(version, Decimal(1), [], {version.id}, 0)
        except _ExpansionLimitError as exc:
            pending.append(
                _pending_item(
                    exc.item,
                    reason=exc.code,
                    message=exc.message,
                    path=exc.path,
                )
            )

        valid_parts: list[tuple[str, dict[str, Any], int]] = []
        for part_id, entry in list(contributions.items()):
            part = entry["part"]
            scale = part.quantity_scale
            per_top = entry["per_top_scaled"]
            final_scaled = per_top * planned_quantity
            if final_scaled != final_scaled.to_integral_value():
                for leaf_item, leaf_path in entry["entries"]:
                    pending.append(
                        _pending_item(
                            leaf_item,
                            reason="quantity_precision",
                            message=(
                                "Calculated requirement cannot be represented exactly at the "
                                "part's fixed precision"
                            ),
                            path=leaf_path,
                        )
                    )
                contributions.pop(part_id)
                continue
            required = int(final_scaled)
            if required <= 0 or required > MAX_SCALED:
                for leaf_item, leaf_path in entry["entries"]:
                    pending.append(
                        _pending_item(
                            leaf_item,
                            reason="quantity_overflow",
                            message="Calculated requirement exceeds the fixed-precision limit",
                            path=leaf_path,
                        )
                    )
                contributions.pop(part_id)
                continue
            valid_parts.append((part_id, entry, required))

    part_ids = [part_id for part_id, _, _ in valid_parts]
    stock = part_stock_quantities(session, part_ids)
    transit = in_transit_quantities(session, part_ids)
    locations = _location_quantities(session, part_ids)
    lots = _lot_quantities(session, part_ids)

    parts: list[ShortagePartView] = []
    for part_id, entry, requirement in valid_parts:
        part: Part = entry["part"]
        scale = part.quantity_scale
        available, physical = stock.get(part_id, (0, 0))
        in_transit = transit.get(part_id, 0)
        entries: list[tuple[BomItem, list[BomPathStepView]]] = entry["entries"]
        bom_item_ids: list[str] = []
        designators: list[str] = []
        seen_item_ids: set[str] = set()
        seen_designators: set[str] = set()
        for leaf_item, _leaf_path in entries:
            if leaf_item.id not in seen_item_ids:
                seen_item_ids.add(leaf_item.id)
                bom_item_ids.append(leaf_item.id)
            if leaf_item.designators and leaf_item.designators not in seen_designators:
                seen_designators.add(leaf_item.designators)
                designators.append(leaf_item.designators)
        per_top = entry["per_top_scaled"]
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
                per_unit_quantity=_quantity_text(per_top, scale),
                requirement=format_scaled(requirement, scale),
                physical_stock=format_scaled(physical, scale),
                available_stock=format_scaled(available, scale),
                in_transit=format_scaled(in_transit, scale),
                realtime_shortage=format_scaled(max(0, requirement - available), scale),
                projected_shortage=format_scaled(
                    max(0, requirement - available - in_transit), scale
                ),
                stock_locations=locations.get(part_id, []),
                stock_lots=lots.get(part_id, []),
                bom_item_ids=bom_item_ids,
                designators=designators,
                sources=entry["sources"],
            )
        )
    parts.sort(key=lambda view: (view.internal_code, view.part_id))
    pending.sort(
        key=lambda view: (len(view.path), _path_key(view.path), view.sort_order, view.bom_item_id)
    )
    excluded.sort(
        key=lambda view: (len(view.path), _path_key(view.path), view.sort_order, view.bom_item_id)
    )
    ready_now = (
        bool(parts)
        and not pending
        and all(parse_scaled(part.realtime_shortage, part.quantity_scale) == 0 for part in parts)
    )
    ready_projected = (
        bool(parts)
        and not pending
        and all(parse_scaled(part.projected_shortage, part.quantity_scale) == 0 for part in parts)
    )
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
        is_multi_level=is_multi_level,
        ready_now=ready_now,
        ready_projected=ready_projected,
        parts=parts,
        pending=pending,
        excluded=excluded,
    )


def _version_contains(
    session: Session,
    version_id: str,
    target_version_id: str,
    *,
    visited: set[str] | None = None,
    depth: int = 0,
) -> bool:
    if version_id == target_version_id:
        return True
    if depth >= MAX_BOM_DEPTH:
        return False
    seen = visited if visited is not None else set()
    if version_id in seen:
        return False
    seen.add(version_id)
    child_ids = session.scalars(
        select(BomItem.child_bom_version_id).where(
            BomItem.bom_version_id == version_id,
            BomItem.child_bom_version_id.is_not(None),
        )
    ).all()
    for child_id in child_ids:
        if child_id is not None and _version_contains(
            session,
            child_id,
            target_version_id,
            visited=seen,
            depth=depth + 1,
        ):
            return True
    return False


def _root_label(version: BomVersion) -> str:
    bom = version.bom
    project = bom.project
    return f"{project.code}/{bom.code}@{version.version}"


def _plan_overlap_warnings(
    session: Session, roots: list[tuple[BomVersion, int]]
) -> list[BomPlanOverlapWarningView]:
    warnings: list[BomPlanOverlapWarningView] = []
    for first_index, (first, _first_qty) in enumerate(roots):
        for second_index in range(first_index + 1, len(roots)):
            second, _second_qty = roots[second_index]
            relationship: str | None = None
            if first.id == second.id:
                relationship = "same_version"
                message = "The same BOM version is selected more than once"
            elif _version_contains(session, first.id, second.id):
                relationship = "ancestor"
                message = (
                    f"{_root_label(first)} contains {_root_label(second)} as a sub-BOM; "
                    "the selected plans may double-count demand"
                )
            elif _version_contains(session, second.id, first.id):
                relationship = "descendant"
                message = (
                    f"{_root_label(second)} contains {_root_label(first)} as a sub-BOM; "
                    "the selected plans may double-count demand"
                )
            if relationship is None:
                continue
            warnings.append(
                BomPlanOverlapWarningView(
                    root_bom_version_id=first.id,
                    other_root_bom_version_id=second.id,
                    root_label=_root_label(first),
                    other_root_label=_root_label(second),
                    relationship=relationship,  # type: ignore[arg-type]
                    message=message,
                )
            )
    return warnings


def analyze_plan(
    session: Session,
    roots: list[tuple[BomVersion, int]],
    *,
    confirm_overlap: bool = False,
) -> BomPlanAnalysisView:
    if not roots:
        raise ConflictError(
            "bom_plan_empty",
            "At least one BOM root plan is required",
        )
    warnings = _plan_overlap_warnings(session, roots)
    if warnings and not confirm_overlap:
        raise ConflictError(
            "bom_plan_overlap",
            "Selected BOM roots overlap; confirm_overlap=true is required to continue",
            details={"overlap_warnings": [warning.model_dump(mode="json") for warning in warnings]},
        )
    root_views: list[BomPlanRootView] = []
    pending: list[ShortagePendingItemView] = []
    excluded: list[ShortageExcludedItemView] = []
    merged: dict[str, dict[str, Any]] = {}
    is_multi_level = False
    for root_index, (version, planned_quantity) in enumerate(roots):
        bom = version.bom
        project = bom.project
        root_views.append(
            BomPlanRootView(
                bom_version_id=version.id,
                bom_id=bom.id,
                bom_code=bom.code,
                bom_name=bom.name,
                project_id=project.id,
                project_code=project.code,
                project_name=project.name,
                version=version.version,
                state=version.state,
                planned_quantity=planned_quantity,
            )
        )
        analysis = analyze_shortage(session, version, planned_quantity)
        is_multi_level = is_multi_level or analysis.is_multi_level
        pending.extend(analysis.pending)
        excluded.extend(analysis.excluded)
        for part in analysis.parts:
            requirement = parse_scaled(part.requirement, part.quantity_scale, "quantity")
            entry = merged.get(part.part_id)
            if entry is None:
                entry = {
                    "part": part,
                    "requirement": 0,
                    "sources": [],
                    "bom_item_ids": [],
                    "designators": [],
                    "root_requirements": {},
                }
                merged[part.part_id] = entry
            entry["requirement"] += requirement
            entry["sources"].extend(part.sources)
            entry["root_requirements"][root_index] = requirement
            for bom_item_id in part.bom_item_ids:
                if bom_item_id not in entry["bom_item_ids"]:
                    entry["bom_item_ids"].append(bom_item_id)
            for designators in part.designators:
                if designators not in entry["designators"]:
                    entry["designators"].append(designators)
    parts: list[BomPlanPartView] = []
    for part_id, entry in merged.items():
        base = entry["part"]
        scale = base.quantity_scale
        requirement = int(entry["requirement"])
        available = parse_scaled(base.available_stock, scale, "quantity")
        physical = parse_scaled(base.physical_stock, scale, "quantity")
        in_transit = parse_scaled(base.in_transit, scale, "quantity")
        parts.append(
            BomPlanPartView(
                part_id=part_id,
                internal_code=base.internal_code,
                name=base.name,
                manufacturer_name=base.manufacturer_name,
                mpn=base.mpn,
                package=base.package,
                base_unit=base.base_unit,
                quantity_scale=scale,
                requirement=format_scaled(requirement, scale),
                physical_stock=format_scaled(physical, scale),
                available_stock=format_scaled(available, scale),
                in_transit=format_scaled(in_transit, scale),
                realtime_shortage=format_scaled(max(0, requirement - available), scale),
                projected_shortage=format_scaled(
                    max(0, requirement - available - in_transit), scale
                ),
                stock_locations=base.stock_locations,
                stock_lots=base.stock_lots,
                bom_item_ids=entry["bom_item_ids"],
                designators=entry["designators"],
                sources=entry["sources"],
                root_requirements=[
                    BomPlanRootRequirementView(
                        bom_version_id=roots[index][0].id,
                        requirement=format_scaled(entry["root_requirements"].get(index, 0), scale),
                    )
                    for index in range(len(roots))
                ],
            )
        )
    parts.sort(key=lambda item: (item.internal_code, item.part_id))
    ready_now = (
        bool(parts)
        and not pending
        and all(parse_scaled(part.realtime_shortage, part.quantity_scale) == 0 for part in parts)
    )
    ready_projected = (
        bool(parts)
        and not pending
        and all(parse_scaled(part.projected_shortage, part.quantity_scale) == 0 for part in parts)
    )
    return BomPlanAnalysisView(
        calculated_at=utcnow(),
        roots=root_views,
        parts=parts,
        pending=pending,
        excluded=excluded,
        overlap_warnings=warnings,
        is_multi_level=is_multi_level,
        ready_now=ready_now,
        ready_projected=ready_projected,
    )
