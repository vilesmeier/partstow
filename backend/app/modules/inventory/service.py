"""Location, lot, stock, and immutable movement services."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, TypeVar
from uuid import uuid4

from pydantic import BaseModel
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.codes import normalize_code
from app.core.context import ServiceContext
from app.core.db import Database
from app.core.errors import (
    ConflictError,
    DomainValidationError,
    NotFoundError,
    RetryableTransaction,
)
from app.core.pagination import PageParams, resolve_sort
from app.core.schemas import Page, make_page
from app.core.units import format_scaled, parse_scaled_quantity
from app.models import (
    BomVersion,
    IdempotencyKey,
    Location,
    Part,
    Project,
    StockItem,
    StockLot,
    StockMovement,
)
from app.modules.audit.service import record_audit
from app.modules.inventory.domain import stock_status
from app.modules.inventory.schemas import (
    AdjustRequest,
    AdjustResponse,
    IssueRequest,
    IssueResponse,
    LocationCreate,
    LocationUpdate,
    LocationView,
    LotView,
    MovementView,
    ReceiveRequest,
    ReceiveResponse,
    ReverseRequest,
    ReverseResponse,
    StockItemView,
    TransferRequest,
    TransferResponse,
)
from app.modules.webhook.events import event_is_subscribed, publish_event

T = TypeVar("T", bound=BaseModel)


def location_descendant_ids(session: Session, location_id: str) -> list[str]:
    rows = session.execute(select(Location.id, Location.parent_id)).all()
    children: dict[str | None, list[str]] = {}
    for row_id, parent_id in rows:
        children.setdefault(parent_id, []).append(row_id)
    result: list[str] = []
    stack = [location_id]
    while stack:
        current = stack.pop()
        for child in children.get(current, []):
            if child not in result:
                result.append(child)
                stack.append(child)
    return result


def part_stock_quantities(session: Session, part_ids: list[str]) -> dict[str, tuple[int, int]]:
    """Return part_id -> (available, physical) scaled quantities."""
    if not part_ids:
        return {}
    rows = session.execute(
        select(
            StockLot.part_id,
            Location.availability,
            func.coalesce(func.sum(StockItem.quantity), 0),
        )
        .select_from(StockItem)
        .join(StockLot, StockLot.id == StockItem.lot_id)
        .join(Location, Location.id == StockItem.location_id)
        .where(StockLot.part_id.in_(part_ids))
        .group_by(StockLot.part_id, Location.availability)
    ).all()
    totals: dict[str, dict[str, int]] = {}
    for part_id, availability, quantity in rows:
        bucket = totals.setdefault(part_id, {"available": 0, "physical": 0})
        bucket["physical"] += int(quantity)
        if availability == "normal":
            bucket["available"] += int(quantity)
    return {
        part_id: (bucket["available"], bucket["physical"]) for part_id, bucket in totals.items()
    }


def _clean_reason(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if len(cleaned) > 500:
        raise DomainValidationError("reason must be at most 500 characters")
    return cleaned or None


def _clean_text(value: str | None, field: str, max_length: int) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if len(cleaned) > max_length:
        raise DomainValidationError(f"{field} must be at most {max_length} characters")
    return cleaned or None


def _parse_quantity(part: Part, value: str, field: str, *, must_be_positive: bool = False) -> int:
    try:
        quantity = parse_scaled_quantity(value, part.quantity_scale, field)
    except ValueError as exc:
        raise DomainValidationError(
            str(exc),
            code="invalid_quantity",
            details={
                "part_id": part.id,
                "base_unit": part.base_unit,
                "quantity_scale": part.quantity_scale,
            },
        ) from exc
    if must_be_positive and quantity <= 0:
        raise DomainValidationError(
            f"{field} must be greater than zero",
            code="invalid_quantity",
            details={"part_id": part.id, "base_unit": part.base_unit},
        )
    return quantity


def _flush(session: Session) -> None:
    try:
        session.flush()
    except IntegrityError as exc:
        raise RetryableTransaction() from exc


def lot_view(lot: StockLot, total_quantity: int | None = None) -> LotView:
    part = lot.part
    return LotView(
        id=lot.id,
        part_id=part.id,
        part_internal_code=part.internal_code,
        part_name=part.name,
        base_unit=part.base_unit,
        quantity_scale=part.quantity_scale,
        lot_code=lot.lot_code,
        external_lot=lot.external_lot,
        source=lot.source,
        received_at=lot.received_at,
        mfg_date=lot.mfg_date,
        expiry_date=lot.expiry_date,
        note=lot.note,
        status=lot.status,
        total_quantity=format_scaled(total_quantity or 0, part.quantity_scale),
        updated_at=lot.updated_at,
    )


def stock_item_view(item: StockItem) -> StockItemView:
    lot = item.lot
    part = lot.part
    location = item.location
    return StockItemView(
        id=item.id,
        revision=item.revision,
        quantity=format_scaled(item.quantity, part.quantity_scale),
        quantity_scale=part.quantity_scale,
        base_unit=part.base_unit,
        part_id=part.id,
        part_internal_code=part.internal_code,
        part_name=part.name,
        lot_id=lot.id,
        lot_code=lot.lot_code,
        external_lot=lot.external_lot,
        location_id=location.id,
        location_code=location.code,
        location_name=location.name,
        location_availability=location.availability,  # type: ignore[arg-type]
        updated_at=item.updated_at,
    )


def movement_view(movement: StockMovement) -> MovementView:
    item = movement.stock_item
    lot = item.lot
    part = lot.part
    location = item.location
    actor = movement.actor
    project = movement.project
    version = movement.bom_version
    return MovementView(
        id=movement.id,
        type=movement.type,
        delta_qty=format_scaled(movement.delta_qty, part.quantity_scale),
        before_qty=format_scaled(movement.before_qty, part.quantity_scale),
        after_qty=format_scaled(movement.after_qty, part.quantity_scale),
        quantity_scale=part.quantity_scale,
        base_unit=part.base_unit,
        stock_item_id=item.id,
        part_id=part.id,
        part_internal_code=part.internal_code,
        part_name=part.name,
        lot_id=lot.id,
        lot_code=lot.lot_code,
        location_id=location.id,
        location_code=location.code,
        location_name=location.name,
        location_availability=location.availability,  # type: ignore[arg-type]
        group_id=movement.group_id,
        reversal_of_id=movement.reversal_of_id,
        actor_id=movement.actor_id,
        actor_username=actor.username if actor is not None else None,
        reason=movement.reason,
        occurred_at=movement.occurred_at,
        import_job_id=movement.import_job_id,
        import_row_number=movement.import_row_number,
        project_id=movement.project_id,
        project_code=project.code if project else None,
        project_name=project.name if project else None,
        bom_version_id=movement.bom_version_id,
        bom_version=version.version if version else None,
        bom_id=version.bom_id if version else None,
        bom_code=version.bom.code if version else None,
        bom_name=version.bom.name if version else None,
        receipt_item_id=movement.receipt_item_id,
    )


class LocationService:
    def __init__(self, db: Database) -> None:
        self.db = db

    def list_locations(self) -> list[LocationView]:
        with self.db.session() as session:
            locations = list(
                session.scalars(
                    select(Location).order_by(Location.sort_order, Location.name, Location.id)
                ).all()
            )
            by_id = {location.id: location for location in locations}
            child_counts = {
                parent_id: count
                for parent_id, count in session.execute(
                    select(Location.parent_id, func.count())
                    .where(Location.parent_id.is_not(None))
                    .group_by(Location.parent_id)
                ).all()
            }
            stocked = set(
                session.scalars(
                    select(StockItem.location_id).where(StockItem.quantity > 0).distinct()
                ).all()
            )
            views = [
                self._location_view(
                    location,
                    by_id,
                    child_count=child_counts.get(location.id, 0),
                    has_stock=location.id in stocked,
                )
                for location in locations
            ]
            views.sort(
                key=lambda view: (
                    tuple(part.casefold() for part in view.path),
                    view.sort_order,
                    view.code,
                )
            )
            return views

    def get_location(self, location_id: str) -> LocationView:
        with self.db.session() as session:
            location = session.get(Location, location_id)
            if location is None:
                raise NotFoundError("Location not found", code="location_not_found")
            all_locations = {row.id: row for row in session.scalars(select(Location)).all()}
            child_count = (
                session.scalar(
                    select(func.count())
                    .select_from(Location)
                    .where(Location.parent_id == location_id)
                )
                or 0
            )
            has_stock = bool(
                session.scalar(
                    select(StockItem.id)
                    .where(StockItem.location_id == location_id, StockItem.quantity > 0)
                    .limit(1)
                )
            )
            return self._location_view(
                location,
                all_locations,
                child_count=child_count,
                has_stock=has_stock,
            )

    def _location_view(
        self,
        location: Location,
        by_id: dict[str, Location],
        *,
        child_count: int,
        has_stock: bool,
    ) -> LocationView:
        names: list[str] = [location.name]
        ids: list[str] = [location.id]
        current = location
        seen = {location.id}
        while current.parent_id is not None:
            parent = by_id.get(current.parent_id)
            if parent is None or parent.id in seen:
                break
            seen.add(parent.id)
            names.append(parent.name)
            ids.append(parent.id)
            current = parent
        names.reverse()
        ids.reverse()
        return LocationView(
            id=location.id,
            parent_id=location.parent_id,
            code=location.code,
            name=location.name,
            status=location.status,  # type: ignore[arg-type]
            availability=location.availability,  # type: ignore[arg-type]
            sort_order=location.sort_order,
            path=names,
            path_ids=ids,
            child_count=child_count,
            has_stock=has_stock,
        )

    def create_location(self, ctx: ServiceContext, payload: LocationCreate) -> LocationView:
        code = normalize_code(payload.code, field="location_code")
        name = payload.name.strip()
        if not name:
            raise DomainValidationError("name must not be empty", code="invalid_location")

        def operation(session: Session) -> LocationView:
            if session.scalar(select(Location.id).where(Location.code == code)):
                raise ConflictError("location_code_exists", "Location code is already in use")
            if payload.parent_id is not None:
                parent = session.get(Location, payload.parent_id)
                if parent is None:
                    raise NotFoundError("Parent location not found", code="location_not_found")
                if parent.status != "active":
                    raise ConflictError(
                        "location_parent_disabled",
                        "A location cannot be created under a disabled parent",
                    )
            self._assert_sibling_name_unique(session, parent_id=payload.parent_id, name=name)
            location = Location(
                parent_id=payload.parent_id,
                code=code,
                name=name,
                status=payload.status,
                availability=payload.availability,
                sort_order=payload.sort_order,
            )
            session.add(location)
            _flush(session)
            record_audit(
                session,
                ctx,
                action="location.create",
                target_type="location",
                target_id=location.id,
                summary=f"Created location {code}",
                details={"code": code, "parent_id": location.parent_id},
            )
            by_id = {location.id: location}
            if location.parent_id is not None:
                parent = session.get(Location, location.parent_id)
                if parent is not None:
                    by_id[parent.id] = parent
            return self._location_view(location, by_id, child_count=0, has_stock=False)

        return self.db.run_write(operation)

    def update_location(
        self, ctx: ServiceContext, location_id: str, payload: LocationUpdate
    ) -> LocationView:
        fields = payload.model_fields_set
        if not fields:
            return self.get_location(location_id)

        def operation(session: Session) -> LocationView:
            location = session.get(Location, location_id)
            if location is None:
                raise NotFoundError("Location not found", code="location_not_found")
            changes: list[str] = []
            has_stock = bool(
                session.scalar(
                    select(StockItem.id)
                    .where(StockItem.location_id == location.id, StockItem.quantity > 0)
                    .limit(1)
                )
            )
            new_parent_id = location.parent_id
            if "parent_id" in fields:
                new_parent_id = payload.parent_id
                if new_parent_id == location.id:
                    raise ConflictError("location_cycle", "A location cannot be its own parent")
                if new_parent_id is not None:
                    parent = session.get(Location, new_parent_id)
                    if parent is None:
                        raise NotFoundError("Parent location not found", code="location_not_found")
                    if parent.status != "active":
                        raise ConflictError(
                            "location_parent_disabled",
                            "A location cannot be moved under a disabled parent",
                        )
                    if new_parent_id in location_descendant_ids(session, location.id):
                        raise ConflictError(
                            "location_cycle",
                            "A location cannot be moved under its descendant",
                        )
            if "status" in fields:
                if payload.status is None:
                    raise DomainValidationError("status must not be null")
                if payload.status == "disabled" and location.status != "disabled":
                    active_children = (
                        session.scalar(
                            select(func.count())
                            .select_from(Location)
                            .where(
                                Location.parent_id == location.id,
                                Location.status == "active",
                            )
                        )
                        or 0
                    )
                    if active_children:
                        raise ConflictError(
                            "location_has_active_children",
                            "Disable active child locations first",
                        )
                    if has_stock:
                        raise ConflictError(
                            "location_has_stock",
                            "Move stock out of this location before disabling it",
                        )
                if payload.status == "active":
                    parent = (
                        session.get(Location, new_parent_id) if new_parent_id is not None else None
                    )
                    if parent is not None and parent.status != "active":
                        raise ConflictError(
                            "location_parent_disabled",
                            "A location cannot be active under a disabled parent",
                        )
                if payload.status != location.status:
                    location.status = payload.status
                    changes.append("status")
            if "availability" in fields:
                if payload.availability is None:
                    raise DomainValidationError("availability must not be null")
                if payload.availability != location.availability:
                    if has_stock:
                        raise ConflictError(
                            "location_has_stock",
                            "Move stock out before changing availability",
                        )
                    location.availability = payload.availability
                    changes.append("availability")
            if "parent_id" in fields and new_parent_id != location.parent_id:
                if location.status == "active" and new_parent_id is not None:
                    parent = session.get(Location, new_parent_id)
                    if parent is not None and parent.status != "active":
                        raise ConflictError(
                            "location_parent_disabled",
                            "An active location cannot move under a disabled parent",
                        )
                self._assert_sibling_name_unique(
                    session,
                    parent_id=new_parent_id,
                    name=location.name,
                    exclude_id=location.id,
                )
                location.parent_id = new_parent_id
                changes.append("parent_id")
            if "code" in fields:
                if payload.code is None:
                    raise DomainValidationError("code must not be null")
                code = normalize_code(payload.code, field="location_code")
                other = session.scalar(
                    select(Location.id).where(Location.code == code, Location.id != location.id)
                )
                if other:
                    raise ConflictError("location_code_exists", "Location code is already in use")
                if code != location.code:
                    location.code = code
                    changes.append("code")
            if "name" in fields:
                if payload.name is None:
                    raise DomainValidationError("name must not be null")
                name = payload.name.strip()
                if not name:
                    raise DomainValidationError("name must not be empty", code="invalid_location")
                self._assert_sibling_name_unique(
                    session,
                    parent_id=new_parent_id,
                    name=name,
                    exclude_id=location.id,
                )
                if name != location.name:
                    location.name = name
                    changes.append("name")
            if "sort_order" in fields:
                if payload.sort_order is None:
                    raise DomainValidationError("sort_order must not be null")
                if payload.sort_order != location.sort_order:
                    location.sort_order = payload.sort_order
                    changes.append("sort_order")
            if not changes:
                return self.get_location(location_id)
            record_audit(
                session,
                ctx,
                action="location.update",
                target_type="location",
                target_id=location.id,
                summary=f"Updated location {location.code}",
                details={"changed": sorted(changes)},
            )
            _flush(session)
            session.expire_all()
            all_locations = {row.id: row for row in session.scalars(select(Location)).all()}
            child_count = (
                session.scalar(
                    select(func.count())
                    .select_from(Location)
                    .where(Location.parent_id == location_id)
                )
                or 0
            )
            has_stock = bool(
                session.scalar(
                    select(StockItem.id)
                    .where(StockItem.location_id == location_id, StockItem.quantity > 0)
                    .limit(1)
                )
            )
            refreshed = all_locations[location_id]
            return self._location_view(
                refreshed,
                all_locations,
                child_count=child_count,
                has_stock=has_stock,
            )

        return self.db.run_write(operation)

    def _assert_sibling_name_unique(
        self,
        session: Session,
        *,
        parent_id: str | None,
        name: str,
        exclude_id: str | None = None,
    ) -> None:
        statement = select(Location).where(
            Location.parent_id.is_(None) if parent_id is None else Location.parent_id == parent_id
        )
        for existing in session.scalars(statement).all():
            if exclude_id and existing.id == exclude_id:
                continue
            if existing.name.casefold() == name.casefold():
                raise ConflictError(
                    "location_name_exists",
                    "A sibling location with this name already exists",
                )


class InventoryService:
    STOCK_SORTABLE = {
        "part_code": Part.internal_code,
        "location_code": Location.code,
        "lot_code": StockLot.lot_code,
        "quantity": StockItem.quantity,
        "updated_at": StockItem.updated_at,
    }
    LOT_SORTABLE = {
        "part_code": Part.internal_code,
        "lot_code": StockLot.lot_code,
        "received_at": StockLot.received_at,
        "updated_at": StockLot.updated_at,
    }
    MOVEMENT_SORTABLE = {
        "occurred_at": StockMovement.occurred_at,
        "type": StockMovement.type,
    }

    def __init__(self, db: Database) -> None:
        self.db = db

    # ------------------------------------------------------------------ idempotency
    def _idempotent(
        self,
        session: Session,
        ctx: ServiceContext,
        *,
        operation_name: str,
        key: str | None,
        request_data: dict[str, Any],
        response_type: type[T],
        produce,
    ) -> T:
        if key is not None:
            key = key.strip()
            if not key:
                raise DomainValidationError(
                    "Idempotency-Key must not be empty", code="invalid_idempotency_key"
                )
            if len(key) > 200:
                raise DomainValidationError(
                    "Idempotency-Key must be at most 200 characters",
                    code="invalid_idempotency_key",
                )
        if key is None:
            return produce()
        scope = f"inventory.{operation_name}:{ctx.actor_id or 'system'}"
        request_hash = hashlib.sha256(
            json.dumps(
                {"operation": operation_name, "request": request_data},
                sort_keys=True,
                separators=(",", ":"),
                default=str,
            ).encode("utf-8")
        ).hexdigest()
        row = session.get(IdempotencyKey, (scope, key))
        if row is not None:
            if row.request_hash != request_hash:
                raise ConflictError(
                    "idempotency_conflict",
                    "Idempotency-Key was already used with a different request",
                )
            if not row.result_ref:
                raise ConflictError(
                    "idempotency_in_progress",
                    "The previous request with this Idempotency-Key is still being completed",
                )
            return response_type.model_validate_json(row.result_ref)
        row = IdempotencyKey(
            scope=scope,
            key=key,
            request_hash=request_hash,
            result_ref="",
            status_code=200,
        )
        session.add(row)
        _flush(session)
        result = produce()
        row.result_ref = result.model_dump_json()
        _flush(session)
        return result

    # ------------------------------------------------------------------ lots
    def list_lots(
        self,
        *,
        page: PageParams,
        part_id: str | None = None,
        status: str | None = None,
        q: str | None = None,
        sort: str | None = None,
    ) -> Page[LotView]:
        column, descending = resolve_sort(sort, self.LOT_SORTABLE, "part_code")
        with self.db.session() as session:
            conditions = []
            if part_id:
                conditions.append(StockLot.part_id == part_id)
            if status:
                if status not in {"active", "archived"}:
                    raise DomainValidationError("status must be active or archived")
                conditions.append(StockLot.status == status)
            if q:
                pattern = f"%{q.strip().lower()}%"
                conditions.append(
                    or_(
                        func.lower(Part.internal_code).like(pattern),
                        func.lower(Part.name).like(pattern),
                        func.lower(StockLot.lot_code).like(pattern),
                        func.lower(func.coalesce(StockLot.external_lot, "")).like(pattern),
                    )
                )
            base = select(StockLot).join(Part, Part.id == StockLot.part_id).where(*conditions)
            total = session.scalar(select(func.count()).select_from(base.subquery())) or 0
            order = column.desc() if descending else column.asc()
            lots = list(
                session.scalars(
                    base.order_by(order, StockLot.id).offset(page.offset).limit(page.page_size)
                ).all()
            )
            lot_ids = [lot.id for lot in lots]
            totals: dict[str, int] = {}
            if lot_ids:
                totals = {
                    lot_id: int(quantity)
                    for lot_id, quantity in session.execute(
                        select(StockItem.lot_id, func.sum(StockItem.quantity))
                        .where(StockItem.lot_id.in_(lot_ids))
                        .group_by(StockItem.lot_id)
                    ).all()
                }
            items = [lot_view(lot, totals.get(lot.id, 0)) for lot in lots]
            return make_page(items, total, page.page, page.page_size)

    def get_lot(self, lot_id: str) -> LotView:
        with self.db.session() as session:
            lot = session.get(StockLot, lot_id)
            if lot is None:
                raise NotFoundError("Lot not found", code="lot_not_found")
            total = session.scalar(
                select(func.coalesce(func.sum(StockItem.quantity), 0)).where(
                    StockItem.lot_id == lot_id
                )
            )
            return lot_view(lot, int(total or 0))

    def archive_lot(self, ctx: ServiceContext, lot_id: str) -> LotView:
        def operation(session: Session) -> LotView:
            lot = session.get(StockLot, lot_id)
            if lot is None:
                raise NotFoundError("Lot not found", code="lot_not_found")
            quantity = session.scalar(
                select(func.coalesce(func.sum(StockItem.quantity), 0)).where(
                    StockItem.lot_id == lot.id
                )
            )
            if int(quantity or 0) > 0:
                raise ConflictError("lot_has_stock", "Move all stock out before archiving this lot")
            if lot.status != "archived":
                lot.status = "archived"
                record_audit(
                    session,
                    ctx,
                    action="lot.archive",
                    target_type="stock_lot",
                    target_id=lot.id,
                    summary=f"Archived lot {lot.lot_code}",
                    details={"part_id": lot.part_id},
                )
            _flush(session)
            total = session.scalar(
                select(func.coalesce(func.sum(StockItem.quantity), 0)).where(
                    StockItem.lot_id == lot.id
                )
            )
            return lot_view(lot, int(total or 0))

        return self.db.run_write(operation)

    # ------------------------------------------------------------------ stock queries
    def list_stock(
        self,
        *,
        page: PageParams,
        part_id: str | None = None,
        location_id: str | None = None,
        lot_id: str | None = None,
        availability: str | None = None,
        include_zero: bool = True,
        q: str | None = None,
        sort: str | None = None,
    ) -> Page[StockItemView]:
        column, descending = resolve_sort(sort, self.STOCK_SORTABLE, "part_code")
        with self.db.session() as session:
            conditions = []
            if part_id:
                conditions.append(StockLot.part_id == part_id)
            if location_id:
                location_ids = [location_id] + location_descendant_ids(session, location_id)
                conditions.append(StockItem.location_id.in_(location_ids))
            if lot_id:
                conditions.append(StockItem.lot_id == lot_id)
            if availability:
                if availability not in {"normal", "quarantine"}:
                    raise DomainValidationError("availability must be normal or quarantine")
                conditions.append(Location.availability == availability)
            if not include_zero:
                conditions.append(StockItem.quantity > 0)
            if q:
                pattern = f"%{q.strip().lower()}%"
                conditions.append(
                    or_(
                        func.lower(Part.internal_code).like(pattern),
                        func.lower(Part.name).like(pattern),
                        func.lower(StockLot.lot_code).like(pattern),
                        func.lower(Location.code).like(pattern),
                        func.lower(Location.name).like(pattern),
                    )
                )
            base = (
                select(StockItem)
                .join(StockLot, StockLot.id == StockItem.lot_id)
                .join(Part, Part.id == StockLot.part_id)
                .join(Location, Location.id == StockItem.location_id)
                .where(*conditions)
            )
            total = session.scalar(select(func.count()).select_from(base.subquery())) or 0
            order = column.desc() if descending else column.asc()
            items = list(
                session.scalars(
                    base.order_by(order, StockItem.id).offset(page.offset).limit(page.page_size)
                ).all()
            )
            return make_page(
                [stock_item_view(item) for item in items],
                total,
                page.page,
                page.page_size,
            )

    def get_stock_item(self, stock_item_id: str) -> StockItemView:
        with self.db.session() as session:
            item = session.get(StockItem, stock_item_id)
            if item is None:
                raise NotFoundError("Stock item not found", code="stock_item_not_found")
            return stock_item_view(item)

    def list_movements(
        self,
        *,
        page: PageParams,
        part_id: str | None = None,
        lot_id: str | None = None,
        location_id: str | None = None,
        actor_id: str | None = None,
        movement_type: str | None = None,
        group_id: str | None = None,
        project_id: str | None = None,
        bom_version_id: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        sort: str | None = None,
    ) -> Page[MovementView]:
        column, descending = resolve_sort(sort, self.MOVEMENT_SORTABLE, "-occurred_at")
        with self.db.session() as session:
            conditions = []
            if part_id:
                conditions.append(StockLot.part_id == part_id)
            if lot_id:
                conditions.append(StockItem.lot_id == lot_id)
            if location_id:
                location_ids = [location_id] + location_descendant_ids(session, location_id)
                conditions.append(StockItem.location_id.in_(location_ids))
            if actor_id:
                conditions.append(StockMovement.actor_id == actor_id)
            if movement_type:
                if movement_type not in {
                    "receive",
                    "issue",
                    "transfer_out",
                    "transfer_in",
                    "adjustment",
                    "reversal",
                }:
                    raise DomainValidationError("Unknown movement type")
                conditions.append(StockMovement.type == movement_type)
            if group_id:
                conditions.append(StockMovement.group_id == group_id)
            if project_id:
                conditions.append(StockMovement.project_id == project_id)
            if bom_version_id:
                conditions.append(StockMovement.bom_version_id == bom_version_id)
            if date_from:
                conditions.append(StockMovement.occurred_at >= date_from)
            if date_to:
                conditions.append(StockMovement.occurred_at <= date_to)
            base = (
                select(StockMovement)
                .join(StockItem, StockItem.id == StockMovement.stock_item_id)
                .join(StockLot, StockLot.id == StockItem.lot_id)
                .where(*conditions)
            )
            total = session.scalar(select(func.count()).select_from(base.subquery())) or 0
            order = column.desc() if descending else column.asc()
            movements = list(
                session.scalars(
                    base.order_by(order, StockMovement.id).offset(page.offset).limit(page.page_size)
                ).all()
            )
            return make_page(
                [movement_view(movement) for movement in movements],
                total,
                page.page,
                page.page_size,
            )

    def get_movement(self, movement_id: str) -> MovementView:
        with self.db.session() as session:
            movement = session.get(StockMovement, movement_id)
            if movement is None:
                raise NotFoundError("Stock movement not found", code="movement_not_found")
            return movement_view(movement)

    def inventory_by_unit(self) -> list[dict[str, str]]:
        """Aggregate inventory using Decimal and never add different units."""
        with self.db.session() as session:
            rows = session.execute(
                select(
                    Part.base_unit,
                    Part.quantity_scale,
                    StockItem.quantity,
                    Location.availability,
                )
                .select_from(StockItem)
                .join(StockLot, StockLot.id == StockItem.lot_id)
                .join(Part, Part.id == StockLot.part_id)
                .join(Location, Location.id == StockItem.location_id)
            ).all()
        totals: dict[str, dict[str, Decimal]] = {}
        for unit, scale, quantity, availability in rows:
            bucket = totals.setdefault(unit, {"available": Decimal(0), "physical": Decimal(0)})
            decimal_quantity = Decimal(int(quantity)).scaleb(-int(scale))
            bucket["physical"] += decimal_quantity
            if availability == "normal":
                bucket["available"] += decimal_quantity
        return [
            {
                "unit": unit,
                "available": format(bucket["available"].normalize(), "f")
                if bucket["available"] != 0
                else "0",
                "physical": format(bucket["physical"].normalize(), "f")
                if bucket["physical"] != 0
                else "0",
            }
            for unit, bucket in sorted(totals.items())
        ]

    # ------------------------------------------------------------------ webhook helpers
    @staticmethod
    def _low_stock_state(session: Session, part: Part) -> tuple[int, bool]:
        available, _physical = part_stock_quantities(session, [part.id]).get(part.id, (0, 0))
        low = stock_status(available, part.min_stock) == "low_stock"
        return available, low

    def _low_stock_before(self, session: Session, part: Part) -> tuple[int, bool] | None:
        context = {
            "part_id": part.id,
            "category_id": part.category_id,
            "manufacturer_id": part.manufacturer_id,
        }
        if not (
            event_is_subscribed(session, "inventory.low_stock", context=context)
            or event_is_subscribed(session, "inventory.stock_recovered", context=context)
        ):
            return None
        return self._low_stock_state(session, part)

    def _finish_low_stock(
        self,
        session: Session,
        ctx: ServiceContext,
        part: Part,
        before: tuple[int, bool] | None,
    ) -> None:
        if before is None:
            return
        after = self._low_stock_state(session, part)
        if before[1] == after[1]:
            return
        event_type = "inventory.low_stock" if after[1] else "inventory.stock_recovered"
        publish_event(
            session,
            event_type=event_type,
            object_type="part",
            object_id=part.id,
            data={
                "part_id": part.id,
                "internal_code": part.internal_code,
                "name": part.name,
                "available_before": format_scaled(before[0], part.quantity_scale),
                "available_after": format_scaled(after[0], part.quantity_scale),
                "min_stock": (
                    format_scaled(part.min_stock, part.quantity_scale)
                    if part.min_stock is not None
                    else None
                ),
                "base_unit": part.base_unit,
                "quantity_scale": part.quantity_scale,
            },
            context={
                "part_id": part.id,
                "category_id": part.category_id,
                "manufacturer_id": part.manufacturer_id,
            },
            request_id=ctx.request_id,
            enabled=self.db.settings.webhook_enabled,
        )

    def _publish_inventory_movement(
        self,
        session: Session,
        ctx: ServiceContext,
        *,
        event_type: str,
        part: Part,
        stock_item: StockItem,
        movement: StockMovement,
        quantity: int,
        extra: dict[str, Any] | None = None,
    ) -> None:
        publish_event(
            session,
            event_type=event_type,
            object_type="stock_movement",
            object_id=movement.id,
            data={
                "part_id": part.id,
                "internal_code": part.internal_code,
                "stock_item_id": stock_item.id,
                "lot_id": stock_item.lot_id,
                "location_id": stock_item.location_id,
                "quantity": format_scaled(quantity, part.quantity_scale),
                "base_unit": part.base_unit,
                "quantity_scale": part.quantity_scale,
                "movement_id": movement.id,
                **(extra or {}),
            },
            context={
                "part_id": part.id,
                "category_id": part.category_id,
                "manufacturer_id": part.manufacturer_id,
            },
            request_id=ctx.request_id,
            enabled=self.db.settings.webhook_enabled,
        )

    # ------------------------------------------------------------------ receive
    def receive(
        self,
        ctx: ServiceContext,
        payload: ReceiveRequest,
        *,
        idempotency_key: str | None = None,
    ) -> ReceiveResponse:
        def operation(session: Session) -> ReceiveResponse:
            return self._idempotent(
                session,
                ctx,
                operation_name="receive",
                key=idempotency_key,
                request_data=payload.model_dump(mode="json"),
                response_type=ReceiveResponse,
                produce=lambda: self.receive_in_session(session, ctx, payload),
            )

        return self.db.run_write(operation)

    def receive_in_session(
        self,
        session: Session,
        ctx: ServiceContext,
        payload: ReceiveRequest,
        *,
        import_job_id: str | None = None,
        import_row_number: int | None = None,
        audit: bool = True,
    ) -> ReceiveResponse:
        part = session.get(Part, payload.part_id)
        if part is None:
            raise NotFoundError("Part not found", code="part_not_found")
        if part.status != "active":
            raise ConflictError("part_not_active", "Stock can only be received into an active part")
        low_before = self._low_stock_before(session, part)
        location = session.get(Location, payload.location_id)
        if location is None:
            raise NotFoundError("Location not found", code="location_not_found")
        if location.status != "active":
            raise ConflictError(
                "location_disabled", "Stock cannot be received into a disabled location"
            )
        quantity = _parse_quantity(part, payload.quantity, "quantity", must_be_positive=True)
        lot_code = payload.lot_code.strip()
        if not lot_code:
            raise DomainValidationError("lot_code must not be empty")
        if payload.expiry_date and payload.mfg_date and payload.expiry_date < payload.mfg_date:
            raise DomainValidationError("expiry_date must not precede mfg_date")
        now = datetime.now(UTC)
        lot = session.scalar(
            select(StockLot).where(StockLot.part_id == part.id, StockLot.lot_code == lot_code)
        )
        if lot is None:
            received_at = payload.received_at or now
            lot = StockLot(
                part_id=part.id,
                lot_code=lot_code,
                external_lot=_clean_text(payload.external_lot, "external_lot", 128),
                source=_clean_text(payload.source, "source", 200),
                received_at=received_at,
                mfg_date=payload.mfg_date,
                expiry_date=payload.expiry_date,
                note=_clean_text(payload.note, "note", 2000),
                status="active",
            )
            session.add(lot)
            _flush(session)
        else:
            if lot.status != "active":
                raise ConflictError("lot_archived", "Cannot receive stock into an archived lot")
            if payload.external_lot is not None:
                lot.external_lot = _clean_text(payload.external_lot, "external_lot", 128)
            if payload.source is not None:
                lot.source = _clean_text(payload.source, "source", 200)
            if payload.mfg_date is not None:
                lot.mfg_date = payload.mfg_date
            if payload.expiry_date is not None:
                lot.expiry_date = payload.expiry_date
            if payload.note is not None:
                lot.note = _clean_text(payload.note, "note", 2000)
        if payload.expiry_date and lot.mfg_date and payload.expiry_date < lot.mfg_date:
            raise DomainValidationError("expiry_date must not precede mfg_date")
        stock_item = session.scalar(
            select(StockItem).where(
                StockItem.lot_id == lot.id, StockItem.location_id == location.id
            )
        )
        if stock_item is None:
            stock_item = StockItem(
                lot_id=lot.id, location_id=location.id, quantity=quantity, revision=1
            )
            session.add(stock_item)
            _flush(session)
            before, after = 0, quantity
        else:
            result = session.execute(
                update(StockItem)
                .where(StockItem.id == stock_item.id)
                .values(
                    quantity=StockItem.quantity + quantity,
                    revision=StockItem.revision + 1,
                )
                .returning(StockItem.quantity)
                .execution_options(synchronize_session=False)
            )
            after = int(result.scalar_one())
            before = after - quantity
        movement = StockMovement(
            stock_item_id=stock_item.id,
            type="receive",
            delta_qty=quantity,
            before_qty=before,
            after_qty=after,
            group_id=str(uuid4()),
            actor_id=ctx.actor_id,
            reason=_clean_reason(payload.reason),
            occurred_at=now,
            import_job_id=import_job_id,
            import_row_number=import_row_number,
        )
        session.add(movement)
        if audit:
            record_audit(
                session,
                ctx,
                action="inventory.receive",
                target_type="stock_item",
                target_id=stock_item.id,
                summary=f"Received {format_scaled(quantity, part.quantity_scale)} {part.base_unit}",
                details={
                    "part_id": part.id,
                    "lot_id": lot.id,
                    "location_id": location.id,
                    "quantity": format_scaled(quantity, part.quantity_scale),
                    "base_unit": part.base_unit,
                },
            )
        _flush(session)
        stock_item_id = stock_item.id
        movement_id = movement.id
        lot_id = lot.id
        self._publish_inventory_movement(
            session,
            ctx,
            event_type="inventory.received",
            part=part,
            stock_item=stock_item,
            movement=movement,
            quantity=quantity,
            extra={"lot_code": lot.lot_code, "source": "receive"},
        )
        self._finish_low_stock(session, ctx, part, low_before)
        session.expire_all()
        refreshed_item = session.get(StockItem, stock_item_id)
        refreshed_lot = session.get(StockLot, lot_id)
        refreshed_movement = session.get(StockMovement, movement_id)
        assert refreshed_item and refreshed_lot and refreshed_movement
        total = session.scalar(
            select(func.coalesce(func.sum(StockItem.quantity), 0)).where(StockItem.lot_id == lot_id)
        )
        return ReceiveResponse(
            stock_item=stock_item_view(refreshed_item),
            lot=lot_view(refreshed_lot, int(total or 0)),
            movement=movement_view(refreshed_movement),
        )

    # ------------------------------------------------------------------ issue
    def issue(
        self,
        ctx: ServiceContext,
        payload: IssueRequest,
        *,
        idempotency_key: str | None = None,
    ) -> IssueResponse:
        def operation(session: Session) -> IssueResponse:
            return self._idempotent(
                session,
                ctx,
                operation_name="issue",
                key=idempotency_key,
                request_data=payload.model_dump(mode="json"),
                response_type=IssueResponse,
                produce=lambda: self._issue(session, ctx, payload),
            )

        return self.db.run_write(operation)

    def _issue(self, session: Session, ctx: ServiceContext, payload: IssueRequest) -> IssueResponse:
        item = session.get(StockItem, payload.stock_item_id)
        if item is None:
            raise NotFoundError("Stock item not found", code="stock_item_not_found")
        part = item.lot.part
        quantity = _parse_quantity(part, payload.quantity, "quantity", must_be_positive=True)
        low_before = self._low_stock_before(session, part)
        if payload.bom_version_id is not None and payload.project_id is None:
            raise DomainValidationError(
                "project_id is required when bom_version_id is supplied",
                code="project_required_for_bom_version",
            )
        if payload.project_id is not None:
            project = session.get(Project, payload.project_id)
            if project is None:
                raise NotFoundError("Project not found", code="project_not_found")
            if project.status != "active":
                raise ConflictError(
                    "project_archived",
                    "Stock cannot be issued against an archived project",
                )
        if payload.bom_version_id is not None:
            version = session.get(BomVersion, payload.bom_version_id)
            if version is None:
                raise NotFoundError("BOM version not found", code="bom_version_not_found")
            if version.bom.project_id != payload.project_id:
                raise DomainValidationError(
                    "BOM version does not belong to the selected project",
                    code="bom_version_project_mismatch",
                )
        now = datetime.now(UTC)
        result = session.execute(
            update(StockItem)
            .where(StockItem.id == item.id, StockItem.quantity >= quantity)
            .values(
                quantity=StockItem.quantity - quantity,
                revision=StockItem.revision + 1,
            )
            .returning(StockItem.quantity)
            .execution_options(synchronize_session=False)
        )
        after_value = result.scalar_one_or_none()
        if after_value is None:
            current = session.get(StockItem, item.id, populate_existing=True)
            current_quantity = current.quantity if current is not None else 0
            raise ConflictError(
                "insufficient_stock",
                "Not enough stock at this lot and location",
                details={
                    "stock_item_id": item.id,
                    "available": format_scaled(current_quantity, part.quantity_scale),
                    "requested": format_scaled(quantity, part.quantity_scale),
                    "base_unit": part.base_unit,
                },
            )
        after = int(after_value)
        before = after + quantity
        movement = StockMovement(
            stock_item_id=item.id,
            type="issue",
            delta_qty=-quantity,
            before_qty=before,
            after_qty=after,
            group_id=str(uuid4()),
            actor_id=ctx.actor_id,
            reason=_clean_reason(payload.reason),
            occurred_at=now,
            project_id=payload.project_id,
            bom_version_id=payload.bom_version_id,
        )
        session.add(movement)
        record_audit(
            session,
            ctx,
            action="inventory.issue",
            target_type="stock_item",
            target_id=item.id,
            summary=f"Issued {format_scaled(quantity, part.quantity_scale)} {part.base_unit}",
            details={
                "part_id": part.id,
                "lot_id": item.lot_id,
                "location_id": item.location_id,
                "quantity": format_scaled(quantity, part.quantity_scale),
                "base_unit": part.base_unit,
                "project_id": payload.project_id,
                "bom_version_id": payload.bom_version_id,
            },
        )
        _flush(session)
        stock_item_id = item.id
        movement_id = movement.id
        self._publish_inventory_movement(
            session,
            ctx,
            event_type="inventory.issued",
            part=part,
            stock_item=item,
            movement=movement,
            quantity=quantity,
            extra={
                "project_id": payload.project_id,
                "bom_version_id": payload.bom_version_id,
            },
        )
        self._finish_low_stock(session, ctx, part, low_before)
        session.expire_all()
        refreshed_item = session.get(StockItem, stock_item_id)
        refreshed_movement = session.get(StockMovement, movement_id)
        assert refreshed_item and refreshed_movement
        return IssueResponse(
            stock_item=stock_item_view(refreshed_item),
            movement=movement_view(refreshed_movement),
        )

    # ------------------------------------------------------------------ transfer
    def transfer(
        self,
        ctx: ServiceContext,
        payload: TransferRequest,
        *,
        idempotency_key: str | None = None,
    ) -> TransferResponse:
        def operation(session: Session) -> TransferResponse:
            return self._idempotent(
                session,
                ctx,
                operation_name="transfer",
                key=idempotency_key,
                request_data=payload.model_dump(mode="json"),
                response_type=TransferResponse,
                produce=lambda: self._transfer(session, ctx, payload),
            )

        return self.db.run_write(operation)

    def _transfer(
        self, session: Session, ctx: ServiceContext, payload: TransferRequest
    ) -> TransferResponse:
        source = session.get(StockItem, payload.stock_item_id)
        if source is None:
            raise NotFoundError("Stock item not found", code="stock_item_not_found")
        part = source.lot.part
        low_before = self._low_stock_before(session, part)
        target_location = session.get(Location, payload.location_id)
        if target_location is None:
            raise NotFoundError("Target location not found", code="location_not_found")
        if target_location.status != "active":
            raise ConflictError("location_disabled", "Target location is disabled")
        if source.location_id == target_location.id:
            raise DomainValidationError(
                "Source and target locations must differ", code="same_location"
            )
        quantity = _parse_quantity(part, payload.quantity, "quantity", must_be_positive=True)
        now = datetime.now(UTC)
        target = session.scalar(
            select(StockItem).where(
                StockItem.lot_id == source.lot_id,
                StockItem.location_id == target_location.id,
            )
        )
        if target is not None and target.id < source.id:
            target_after = self._increment_stock(session, target.id, quantity, part)
            target_before = target_after - quantity
            source_after = self._decrement_stock(session, source.id, quantity, part)
            source_before = source_after + quantity
        else:
            source_after = self._decrement_stock(session, source.id, quantity, part)
            source_before = source_after + quantity
            if target is not None:
                target_after = self._increment_stock(session, target.id, quantity, part)
                target_before = target_after - quantity
                target_id = target.id
            else:
                new_target = StockItem(
                    lot_id=source.lot_id,
                    location_id=target_location.id,
                    quantity=quantity,
                    revision=1,
                )
                session.add(new_target)
                _flush(session)
                target_id = new_target.id
                target_before, target_after = 0, quantity
        if target is not None and target.id < source.id:
            target_id = target.id
        group_id = str(uuid4())
        reason = _clean_reason(payload.reason)
        movements = [
            StockMovement(
                stock_item_id=source.id,
                type="transfer_out",
                delta_qty=-quantity,
                before_qty=source_before,
                after_qty=source_after,
                group_id=group_id,
                actor_id=ctx.actor_id,
                reason=reason,
                occurred_at=now,
            ),
            StockMovement(
                stock_item_id=target_id,
                type="transfer_in",
                delta_qty=quantity,
                before_qty=target_before,
                after_qty=target_after,
                group_id=group_id,
                actor_id=ctx.actor_id,
                reason=reason,
                occurred_at=now,
            ),
        ]
        session.add_all(movements)
        record_audit(
            session,
            ctx,
            action="inventory.transfer",
            target_type="stock_item",
            target_id=source.id,
            summary=f"Transferred {format_scaled(quantity, part.quantity_scale)} {part.base_unit}",
            details={
                "part_id": part.id,
                "lot_id": source.lot_id,
                "source_stock_item_id": source.id,
                "target_stock_item_id": target_id,
                "target_location_id": target_location.id,
                "quantity": format_scaled(quantity, part.quantity_scale),
                "base_unit": part.base_unit,
            },
        )
        _flush(session)
        movement_ids = [movement.id for movement in movements]
        source_id = source.id
        self._finish_low_stock(session, ctx, part, low_before)
        session.expire_all()
        refreshed_source = session.get(StockItem, source_id)
        refreshed_target = session.get(StockItem, target_id)
        refreshed_movements = [session.get(StockMovement, mid) for mid in movement_ids]
        assert refreshed_source and refreshed_target
        assert all(movement is not None for movement in refreshed_movements)
        return TransferResponse(
            source=stock_item_view(refreshed_source),
            target=stock_item_view(refreshed_target),
            movements=[
                movement_view(movement) for movement in refreshed_movements if movement is not None
            ],
        )

    def _decrement_stock(
        self, session: Session, stock_item_id: str, quantity: int, part: Part
    ) -> int:
        result = session.execute(
            update(StockItem)
            .where(
                StockItem.id == stock_item_id,
                StockItem.quantity >= quantity,
            )
            .values(
                quantity=StockItem.quantity - quantity,
                revision=StockItem.revision + 1,
            )
            .returning(StockItem.quantity)
            .execution_options(synchronize_session=False)
        )
        after = result.scalar_one_or_none()
        if after is None:
            current = session.get(StockItem, stock_item_id, populate_existing=True)
            raise ConflictError(
                "insufficient_stock",
                "Not enough stock at this lot and location",
                details={
                    "stock_item_id": stock_item_id,
                    "available": (
                        format_scaled(current.quantity, part.quantity_scale)
                        if current is not None
                        else "0"
                    ),
                    "requested": format_scaled(quantity, part.quantity_scale),
                    "base_unit": part.base_unit,
                },
            )
        return int(after)

    def _increment_stock(
        self, session: Session, stock_item_id: str, quantity: int, part: Part
    ) -> int:
        result = session.execute(
            update(StockItem)
            .where(StockItem.id == stock_item_id)
            .values(
                quantity=StockItem.quantity + quantity,
                revision=StockItem.revision + 1,
            )
            .returning(StockItem.quantity)
            .execution_options(synchronize_session=False)
        )
        after = result.scalar_one_or_none()
        if after is None:
            raise NotFoundError("Stock item not found", code="stock_item_not_found")
        return int(after)

    # ------------------------------------------------------------------ adjustment
    def adjust(
        self,
        ctx: ServiceContext,
        payload: AdjustRequest,
        *,
        idempotency_key: str | None = None,
    ) -> AdjustResponse:
        def operation(session: Session) -> AdjustResponse:
            return self._idempotent(
                session,
                ctx,
                operation_name="adjust",
                key=idempotency_key,
                request_data=payload.model_dump(mode="json"),
                response_type=AdjustResponse,
                produce=lambda: self._adjust(session, ctx, payload),
            )

        return self.db.run_write(operation)

    def _adjust(
        self, session: Session, ctx: ServiceContext, payload: AdjustRequest
    ) -> AdjustResponse:
        item = session.get(StockItem, payload.stock_item_id)
        if item is None:
            raise NotFoundError("Stock item not found", code="stock_item_not_found")
        part = item.lot.part
        low_before = self._low_stock_before(session, part)
        if item.location.status != "active":
            raise ConflictError(
                "location_disabled", "Stock in a disabled location cannot be adjusted"
            )
        counted = _parse_quantity(part, payload.counted_quantity, "counted_quantity")
        current_item = session.get(StockItem, item.id, populate_existing=True)
        assert current_item is not None
        if current_item.revision != payload.expected_revision:
            raise ConflictError(
                "stock_revision_conflict",
                "Stock changed since it was loaded; review the current balance and confirm again",
                details={
                    "stock_item_id": current_item.id,
                    "current_revision": current_item.revision,
                    "current_quantity": format_scaled(current_item.quantity, part.quantity_scale),
                    "base_unit": part.base_unit,
                },
            )
        before = current_item.quantity
        delta = counted - before
        if delta == 0:
            record_audit(
                session,
                ctx,
                action="inventory.adjust_no_change",
                target_type="stock_item",
                target_id=current_item.id,
                summary="Stock count matched the current balance",
                details={
                    "part_id": part.id,
                    "quantity": format_scaled(before, part.quantity_scale),
                },
            )
            return AdjustResponse(
                changed=False,
                stock_item=stock_item_view(current_item),
                movement=None,
            )
        now = datetime.now(UTC)
        result = session.execute(
            update(StockItem)
            .where(
                StockItem.id == current_item.id,
                StockItem.revision == payload.expected_revision,
            )
            .values(
                quantity=counted,
                revision=StockItem.revision + 1,
            )
            .returning(StockItem.quantity)
            .execution_options(synchronize_session=False)
        )
        after_value = result.scalar_one_or_none()
        if after_value is None:
            latest = session.get(StockItem, current_item.id, populate_existing=True)
            raise ConflictError(
                "stock_revision_conflict",
                "Stock changed since it was loaded; review the current balance and confirm again",
                details={
                    "stock_item_id": current_item.id,
                    "current_revision": latest.revision if latest else None,
                    "current_quantity": (
                        format_scaled(latest.quantity, part.quantity_scale) if latest else None
                    ),
                    "base_unit": part.base_unit,
                },
            )
        movement = StockMovement(
            stock_item_id=current_item.id,
            type="adjustment",
            delta_qty=delta,
            before_qty=before,
            after_qty=counted,
            group_id=str(uuid4()),
            actor_id=ctx.actor_id,
            reason=_clean_reason(payload.reason),
            occurred_at=now,
        )
        session.add(movement)
        record_audit(
            session,
            ctx,
            action="inventory.adjust",
            target_type="stock_item",
            target_id=current_item.id,
            summary=(
                f"Adjusted stock to {format_scaled(counted, part.quantity_scale)} {part.base_unit}"
            ),
            details={
                "part_id": part.id,
                "lot_id": current_item.lot_id,
                "location_id": current_item.location_id,
                "delta": format_scaled(delta, part.quantity_scale),
                "base_unit": part.base_unit,
            },
        )
        _flush(session)
        stock_item_id = current_item.id
        movement_id = movement.id
        self._finish_low_stock(session, ctx, part, low_before)
        session.expire_all()
        refreshed_item = session.get(StockItem, stock_item_id)
        refreshed_movement = session.get(StockMovement, movement_id)
        assert refreshed_item and refreshed_movement
        return AdjustResponse(
            changed=True,
            stock_item=stock_item_view(refreshed_item),
            movement=movement_view(refreshed_movement),
        )

    # ------------------------------------------------------------------ reversal
    def reverse(
        self,
        ctx: ServiceContext,
        payload: ReverseRequest,
        *,
        idempotency_key: str | None = None,
    ) -> ReverseResponse:
        def operation(session: Session) -> ReverseResponse:
            return self._idempotent(
                session,
                ctx,
                operation_name="reverse",
                key=idempotency_key,
                request_data=payload.model_dump(mode="json"),
                response_type=ReverseResponse,
                produce=lambda: self._reverse(session, ctx, payload),
            )

        return self.db.run_write(operation)

    def _reverse(
        self, session: Session, ctx: ServiceContext, payload: ReverseRequest
    ) -> ReverseResponse:
        original = session.get(StockMovement, payload.movement_id)
        if original is None:
            raise NotFoundError("Stock movement not found", code="movement_not_found")
        if original.type == "reversal":
            raise ConflictError(
                "reversal_of_reversal_not_allowed",
                "A reversal movement cannot itself be reversed",
            )
        originals = list(
            session.scalars(
                select(StockMovement)
                .where(StockMovement.group_id == original.group_id)
                .order_by(StockMovement.stock_item_id, StockMovement.id)
            ).all()
        )
        if any(item.type == "reversal" for item in originals):
            raise ConflictError(
                "reversal_of_reversal_not_allowed",
                "A reversal movement cannot itself be reversed",
            )
        if any(item.receipt_item_id is not None for item in originals):
            raise ConflictError(
                "receipt_movement_reversal_not_allowed",
                "Purchase receipt stock movements must be corrected through the purchase workflow",
            )
        original_ids = [item.id for item in originals]
        already = (
            session.scalar(
                select(func.count())
                .select_from(StockMovement)
                .where(StockMovement.reversal_of_id.in_(original_ids))
            )
            or 0
        )
        if already:
            raise ConflictError(
                "movement_already_reversed", "This movement has already been reversed"
            )
        now = datetime.now(UTC)
        new_group = str(uuid4())
        reason = payload.reason.strip()
        if not reason:
            raise DomainValidationError("reason must not be empty")
        low_before_by_part: dict[str, tuple[Part, tuple[int, bool] | None]] = {}
        for item in originals:
            part = item.stock_item.lot.part
            if part.id not in low_before_by_part:
                low_before_by_part[part.id] = (
                    part,
                    self._low_stock_before(session, part),
                )
        new_movements: list[StockMovement] = []
        for item in originals:
            stock_item = item.stock_item
            part = stock_item.lot.part
            delta = -item.delta_qty
            if delta < 0:
                result = session.execute(
                    update(StockItem)
                    .where(
                        StockItem.id == stock_item.id,
                        StockItem.quantity >= -delta,
                    )
                    .values(
                        quantity=StockItem.quantity + delta,
                        revision=StockItem.revision + 1,
                    )
                    .returning(StockItem.quantity)
                    .execution_options(synchronize_session=False)
                )
                after_value = result.scalar_one_or_none()
                if after_value is None:
                    current_item = session.get(StockItem, stock_item.id, populate_existing=True)
                    raise ConflictError(
                        "insufficient_stock_for_reversal",
                        "Not enough stock remains to reverse this movement",
                        details={
                            "movement_id": item.id,
                            "stock_item_id": stock_item.id,
                            "available": (
                                format_scaled(current_item.quantity, part.quantity_scale)
                                if current_item is not None
                                else "0"
                            ),
                            "required": format_scaled(-delta, part.quantity_scale),
                            "base_unit": part.base_unit,
                        },
                    )
            else:
                result = session.execute(
                    update(StockItem)
                    .where(StockItem.id == stock_item.id)
                    .values(
                        quantity=StockItem.quantity + delta,
                        revision=StockItem.revision + 1,
                    )
                    .returning(StockItem.quantity)
                    .execution_options(synchronize_session=False)
                )
                after_value = result.scalar_one_or_none()
                if after_value is None:
                    raise NotFoundError("Stock item not found", code="stock_item_not_found")
            after = int(after_value)
            before = after - delta
            movement = StockMovement(
                stock_item_id=stock_item.id,
                type="reversal",
                delta_qty=delta,
                before_qty=before,
                after_qty=after,
                group_id=new_group,
                reversal_of_id=item.id,
                actor_id=ctx.actor_id,
                reason=reason,
                occurred_at=now,
                project_id=item.project_id,
                bom_version_id=item.bom_version_id,
            )
            session.add(movement)
            new_movements.append(movement)
        record_audit(
            session,
            ctx,
            action="inventory.reverse",
            target_type="stock_movement",
            target_id=original.id,
            summary="Reversed a stock movement group",
            details={
                "group_id": original.group_id,
                "movement_ids": original_ids,
                "reversal_group_id": new_group,
                "reason": reason,
            },
        )
        _flush(session)
        for part, low_before in low_before_by_part.values():
            self._finish_low_stock(session, ctx, part, low_before)
        movement_ids = [movement.id for movement in new_movements]
        session.expire_all()
        refreshed = [session.get(StockMovement, mid) for mid in movement_ids]
        assert all(movement is not None for movement in refreshed)
        return ReverseResponse(
            movements=[movement_view(movement) for movement in refreshed if movement is not None]
        )
