from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import exists, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.core.context import ServiceContext
from app.core.db import Database
from app.core.errors import ConflictError, DomainValidationError, NotFoundError
from app.core.pagination import PageParams, resolve_sort
from app.core.schemas import Page, make_page
from app.core.types import utcnow
from app.core.units import format_scaled, parse_scaled
from app.models import (
    BomItem,
    BomVersion,
    Part,
    Project,
    PurchaseAllocation,
    PurchaseItem,
    PurchaseOrder,
    PurchaseRequest,
    Supplier,
    SupplierPart,
)
from app.modules.audit.service import record_audit
from app.modules.inventory.service import part_stock_quantities
from app.modules.material.service import (
    _clean_required_text,
    _clean_text,
    _clean_url,
    _escape_like,
    _flush,
)
from app.modules.project.schemas import (
    BomPlanConversionRequest,
    BomPlanConversionResult,
    BomVersionConversionCreatedItem,
    ShortageBasis,
    ShortageConversionRequest,
    ShortageConversionResult,
)
from app.modules.project.shortage import (
    analyze_plan,
    analyze_shortage,
    load_version_for_shortage,
)
from app.modules.purchase.allocation import proportional_allocations
from app.modules.purchase.availability import in_transit_quantities
from app.modules.purchase.events import publish_purchase_order_event
from app.modules.purchase.schemas import (
    LowStockGenerateRequest,
    LowStockGenerationResult,
    LowStockSkippedView,
    PurchaseMergeAllocationView,
    PurchaseMergePartView,
    PurchaseMergePreview,
    PurchaseMergeSourceView,
    PurchaseOrderAdjust,
    PurchaseOrderChannelSelection,
    PurchaseOrderConfirm,
    PurchaseOrderCreate,
    PurchaseOrderDetail,
    PurchaseOrderDraftUpdate,
    PurchaseOrderFromRequestsCreate,
    PurchaseOrderItemInput,
    PurchaseOrderSummary,
    PurchaseRequestCreate,
    PurchaseRequestDetail,
    PurchaseRequestUpdate,
    PurchaseRequestView,
)
from app.modules.purchase.views import (
    allocation_totals,
    load_order,
    order_detail,
    order_summary,
    request_detail,
    request_view,
)

REQUEST_SORTABLE = {
    "created_at": PurchaseRequest.created_at,
    "updated_at": PurchaseRequest.updated_at,
    "state": PurchaseRequest.state,
    "source_type": PurchaseRequest.source_type,
}
ORDER_SORTABLE = {
    "created_at": PurchaseOrder.created_at,
    "updated_at": PurchaseOrder.updated_at,
    "ordered_at": PurchaseOrder.ordered_at,
    "state": PurchaseOrder.state,
    "order_no": PurchaseOrder.order_no,
}
REQUEST_STATES = {"open", "confirmed", "cancelled"}
REQUEST_SOURCE_TYPES = {"manual", "shortage", "low_stock"}
ORDER_STATES = {
    "draft",
    "ordered",
    "partially_received",
    "received",
    "cancelled",
    "closed_partial",
}


@dataclass
class _MergeSource:
    request: PurchaseRequest
    allocated_qty: int
    remaining_qty: int


@dataclass
class _MergePartPlan:
    part: Part
    sources: list[_MergeSource]
    source_demand_qty: int
    remaining_total: int
    available_qty: int
    in_transit_qty: int
    realtime_shortage_qty: int
    projected_shortage_qty: int
    required_qty: int
    order_qty: int
    uncovered_qty: int
    allocations: list[tuple[str, int]]


class PurchaseService:
    def __init__(self, db: Database) -> None:
        self.db = db

    # ------------------------------------------------------------------ loaders
    def _request_options(self) -> tuple[Any, ...]:
        return (
            joinedload(PurchaseRequest.part).joinedload(Part.manufacturer),
            joinedload(PurchaseRequest.project),
            joinedload(PurchaseRequest.bom_version).joinedload(BomVersion.bom),
        )

    def _load_request(self, session: Session, request_id: str) -> PurchaseRequest:
        request = session.scalar(
            select(PurchaseRequest)
            .options(*self._request_options())
            .where(PurchaseRequest.id == request_id)
            .execution_options(populate_existing=True)
        )
        if request is None:
            raise NotFoundError("Purchase request not found", code="purchase_request_not_found")
        return request

    def _load_requests(self, session: Session, request_ids: list[str]) -> list[PurchaseRequest]:
        ids = sorted(set(request_ids))
        if not ids:
            return []
        requests = list(
            session.scalars(
                select(PurchaseRequest)
                .options(*self._request_options())
                .where(PurchaseRequest.id.in_(ids))
                .order_by(PurchaseRequest.id)
                .execution_options(populate_existing=True)
            ).all()
        )
        found = {request.id for request in requests}
        missing = [request_id for request_id in ids if request_id not in found]
        if missing:
            raise NotFoundError(
                "Purchase request not found",
                code="purchase_request_not_found",
                details={"missing_ids": missing},
            )
        return requests

    def _lock_request(self, session: Session, request_id: str) -> PurchaseRequest:
        found = session.scalar(
            select(PurchaseRequest.id).where(PurchaseRequest.id == request_id).with_for_update()
        )
        if found is None:
            raise NotFoundError("Purchase request not found", code="purchase_request_not_found")
        return self._load_request(session, request_id)

    def _lock_requests(self, session: Session, request_ids: list[str]) -> list[PurchaseRequest]:
        ids = sorted(set(request_ids))
        if not ids:
            return []
        found = list(
            session.scalars(
                select(PurchaseRequest.id)
                .where(PurchaseRequest.id.in_(ids))
                .order_by(PurchaseRequest.id)
                .with_for_update()
            ).all()
        )
        missing = [request_id for request_id in ids if request_id not in set(found)]
        if missing:
            raise NotFoundError(
                "Purchase request not found",
                code="purchase_request_not_found",
                details={"missing_ids": missing},
            )
        return self._load_requests(session, ids)

    def _lock_order(self, session: Session, order_id: str) -> PurchaseOrder:
        found = session.scalar(
            select(PurchaseOrder.id).where(PurchaseOrder.id == order_id).with_for_update()
        )
        if found is None:
            raise NotFoundError("Purchase order not found", code="purchase_order_not_found")
        order = load_order(session, order_id)
        if order is None:
            raise NotFoundError("Purchase order not found", code="purchase_order_not_found")
        return order

    def _load_part(self, session: Session, part_id: str) -> Part:
        part = session.scalar(
            select(Part)
            .options(joinedload(Part.manufacturer))
            .where(Part.id == part_id)
            .execution_options(populate_existing=True)
        )
        if part is None:
            raise NotFoundError("Part not found", code="part_not_found")
        return part

    def _load_part_for_purchase(self, session: Session, part_id: str) -> Part:
        part = self._load_part(session, part_id)
        if part.status != "active":
            raise DomainValidationError(
                "Only active parts can be purchased",
                code="part_not_purchasable",
                details={"part_id": part.id, "status": part.status},
            )
        return part

    def _load_supplier(self, session: Session, supplier_id: str) -> Supplier:
        supplier = session.get(Supplier, supplier_id)
        if supplier is None:
            raise NotFoundError("Supplier not found", code="supplier_not_found")
        if supplier.status != "active":
            raise DomainValidationError(
                "Only active suppliers can receive new purchase orders",
                code="supplier_not_active",
            )
        return supplier

    def _validate_supplier_part(
        self,
        session: Session,
        supplier_part_id: str | None,
        *,
        part: Part,
        supplier: Supplier,
    ) -> SupplierPart | None:
        if supplier_part_id is None:
            return None
        supplier_part = session.get(SupplierPart, supplier_part_id)
        if supplier_part is None:
            raise NotFoundError("Supplier channel not found", code="supplier_part_not_found")
        if supplier_part.part_id != part.id or supplier_part.supplier_id != supplier.id:
            raise DomainValidationError(
                "Supplier channel must belong to the selected part and supplier",
                code="supplier_part_mismatch",
            )
        return supplier_part

    def _quantity_for_part(self, part: Part, value: str) -> int:
        try:
            quantity = parse_scaled(value, part.quantity_scale, "quantity")
        except ValueError as exc:
            raise DomainValidationError(str(exc), code="invalid_quantity") from exc
        if quantity <= 0:
            raise DomainValidationError(
                "quantity must be greater than zero", code="invalid_quantity"
            )
        return quantity

    def _clean_order_no(self, value: str | None) -> str | None:
        return _clean_text(value, "order_no", 128)

    def _check_order_no_unique(
        self,
        session: Session,
        *,
        supplier_id: str,
        order_no: str | None,
        exclude_order_id: str | None = None,
    ) -> None:
        if order_no is None:
            return
        conditions = [
            PurchaseOrder.supplier_id == supplier_id,
            PurchaseOrder.order_no == order_no,
        ]
        if exclude_order_id is not None:
            conditions.append(PurchaseOrder.id != exclude_order_id)
        if session.scalar(select(PurchaseOrder.id).where(*conditions)) is not None:
            raise ConflictError(
                "purchase_order_no_exists",
                "Order number already exists for this supplier",
            )

    # ------------------------------------------------------------------ requests
    def list_requests(
        self,
        *,
        page: PageParams,
        q: str | None = None,
        state: str | None = None,
        source_type: str | None = None,
        project_id: str | None = None,
        bom_version_id: str | None = None,
        part_id: str | None = None,
        sort: str | None = None,
    ) -> Page[PurchaseRequestView]:
        column, descending = resolve_sort(sort, REQUEST_SORTABLE, "-created_at")
        if state is not None and state not in REQUEST_STATES:
            raise DomainValidationError("Invalid purchase request state", code="invalid_state")
        if source_type is not None and source_type not in REQUEST_SOURCE_TYPES:
            raise DomainValidationError(
                "Invalid purchase request source type", code="invalid_source_type"
            )
        with self.db.session() as session:
            conditions = []
            if state:
                conditions.append(PurchaseRequest.state == state)
            if source_type:
                conditions.append(PurchaseRequest.source_type == source_type)
            if project_id:
                conditions.append(PurchaseRequest.project_id == project_id)
            if bom_version_id:
                conditions.append(PurchaseRequest.bom_version_id == bom_version_id)
            if part_id:
                conditions.append(PurchaseRequest.part_id == part_id)
            if q and q.strip():
                pattern = f"%{_escape_like(q.strip().lower())}%"
                conditions.append(
                    or_(
                        PurchaseRequest.part.has(
                            or_(
                                func.lower(Part.internal_code).like(pattern, escape="\\"),
                                func.lower(Part.name).like(pattern, escape="\\"),
                            )
                        ),
                        PurchaseRequest.project.has(
                            func.lower(Project.code).like(pattern, escape="\\")
                        ),
                        func.lower(PurchaseRequest.notes).like(pattern, escape="\\"),
                    )
                )
            total = (
                session.scalar(select(func.count()).select_from(PurchaseRequest).where(*conditions))
                or 0
            )
            order = column.desc() if descending else column.asc()
            requests = list(
                session.scalars(
                    select(PurchaseRequest)
                    .options(*self._request_options())
                    .where(*conditions)
                    .order_by(order, PurchaseRequest.id)
                    .offset(page.offset)
                    .limit(page.page_size)
                ).all()
            )
            allocated = allocation_totals(session, [request.id for request in requests])
            items = [
                request_view(
                    session,
                    request,
                    allocated_qty=allocated.get(request.id, 0),
                )
                for request in requests
            ]
            return make_page(items, total, page.page, page.page_size)

    def get_request(self, request_id: str) -> PurchaseRequestDetail:
        with self.db.session() as session:
            return request_detail(session, self._load_request(session, request_id))

    def create_request(
        self, ctx: ServiceContext, payload: PurchaseRequestCreate
    ) -> PurchaseRequestDetail:
        def operation(session: Session) -> PurchaseRequestDetail:
            part = self._load_part_for_purchase(session, payload.part_id)
            quantity = self._quantity_for_part(part, payload.quantity)
            notes = _clean_text(payload.notes, "notes", 2000)
            request = PurchaseRequest(
                part_id=part.id,
                source_type="manual",
                source_demand_qty=quantity,
                requested_qty=quantity,
                state="open",
                source_ref=None,
                notes=notes,
            )
            session.add(request)
            _flush(session)
            record_audit(
                session,
                ctx,
                action="purchase_request.create",
                target_type="purchase_request",
                target_id=request.id,
                summary=f"Created purchase request for {part.internal_code}",
                details={
                    "part_id": part.id,
                    "quantity": format_scaled(quantity, part.quantity_scale),
                },
            )
            _flush(session)
            loaded = self._load_request(session, request.id)
            return request_detail(session, loaded)

        return self.db.run_write(operation)

    def update_request(
        self, ctx: ServiceContext, request_id: str, payload: PurchaseRequestUpdate
    ) -> PurchaseRequestDetail:
        def operation(session: Session) -> PurchaseRequestDetail:
            request = self._lock_request(session, request_id)
            if request.state != "open":
                raise ConflictError(
                    "purchase_request_not_open",
                    "Only open purchase requests can be edited",
                    details={"state": request.state},
                )
            fields = payload.model_fields_set
            changed: list[str] = []
            if "quantity" in fields:
                if payload.quantity is None:
                    raise DomainValidationError(
                        "quantity must not be null", code="invalid_quantity"
                    )
                quantity = self._quantity_for_part(request.part, payload.quantity)
                if request.requested_qty != quantity:
                    request.requested_qty = quantity
                    if request.source_type == "manual":
                        request.source_demand_qty = quantity
                    changed.append("quantity")
            if "notes" in fields:
                request.notes = _clean_text(payload.notes, "notes", 2000)
                changed.append("notes")
            if changed:
                record_audit(
                    session,
                    ctx,
                    action="purchase_request.update",
                    target_type="purchase_request",
                    target_id=request.id,
                    summary="Updated purchase request",
                    details={"fields": sorted(changed)},
                )
                _flush(session)
            loaded = self._load_request(session, request.id)
            return request_detail(session, loaded)

        return self.db.run_write(operation)

    def confirm_request(self, ctx: ServiceContext, request_id: str) -> PurchaseRequestDetail:
        def operation(session: Session) -> PurchaseRequestDetail:
            request = self._lock_request(session, request_id)
            if request.state != "open":
                raise ConflictError(
                    "purchase_request_not_open",
                    "Only open purchase requests can be confirmed",
                    details={"state": request.state},
                )
            request.state = "confirmed"
            request.confirmed_at = utcnow()
            record_audit(
                session,
                ctx,
                action="purchase_request.confirm",
                target_type="purchase_request",
                target_id=request.id,
                summary="Confirmed purchase request",
                details={
                    "quantity": format_scaled(request.requested_qty, request.part.quantity_scale)
                },
            )
            _flush(session)
            return request_detail(session, self._load_request(session, request.id))

        return self.db.run_write(operation)

    def cancel_request(self, ctx: ServiceContext, request_id: str) -> PurchaseRequestDetail:
        def operation(session: Session) -> PurchaseRequestDetail:
            request = self._lock_request(session, request_id)
            if request.state == "cancelled":
                raise ConflictError(
                    "purchase_request_already_cancelled",
                    "Purchase request is already cancelled",
                )
            if allocation_totals(session, [request.id]).get(request.id, 0) > 0:
                raise ConflictError(
                    "purchase_request_allocated",
                    "Allocated purchase requests cannot be cancelled",
                )
            request.state = "cancelled"
            request.cancelled_at = utcnow()
            request.dedupe_key = None
            record_audit(
                session,
                ctx,
                action="purchase_request.cancel",
                target_type="purchase_request",
                target_id=request.id,
                summary="Cancelled purchase request",
            )
            _flush(session)
            return request_detail(session, self._load_request(session, request.id))

        return self.db.run_write(operation)

    def generate_low_stock_requests(
        self, ctx: ServiceContext, payload: LowStockGenerateRequest
    ) -> LowStockGenerationResult:
        def operation(session: Session) -> LowStockGenerationResult:
            notes = _clean_text(payload.notes, "notes", 2000)
            skipped: list[LowStockSkippedView] = []
            if payload.part_ids is None:
                parts = list(
                    session.scalars(
                        select(Part)
                        .where(Part.status == "active", Part.min_stock.is_not(None))
                        .order_by(Part.internal_code, Part.id)
                    ).all()
                )
            else:
                ids = list(dict.fromkeys(payload.part_ids))
                loaded = {
                    part.id: part
                    for part in session.scalars(select(Part).where(Part.id.in_(ids))).all()
                }
                parts = []
                for part_id in ids:
                    part = loaded.get(part_id)
                    if part is None:
                        skipped.append(
                            LowStockSkippedView(
                                part_id=part_id,
                                internal_code=None,
                                reason="part_not_found",
                                message="Part not found",
                            )
                        )
                        continue
                    parts.append(part)

            stock = part_stock_quantities(session, [part.id for part in parts])
            candidates: list[tuple[Part, int, int, int, str]] = []
            for part in parts:
                if part.status != "active":
                    skipped.append(
                        LowStockSkippedView(
                            part_id=part.id,
                            internal_code=part.internal_code,
                            reason="part_not_active",
                            message="Part is not active",
                        )
                    )
                    continue
                if part.min_stock is None:
                    skipped.append(
                        LowStockSkippedView(
                            part_id=part.id,
                            internal_code=part.internal_code,
                            reason="min_stock_not_set",
                            message="Part has no minimum stock level",
                        )
                    )
                    continue
                available = stock.get(part.id, (0, 0))[0]
                gap = part.min_stock - available
                if gap <= 0:
                    skipped.append(
                        LowStockSkippedView(
                            part_id=part.id,
                            internal_code=part.internal_code,
                            reason="not_low_stock",
                            message="Available stock is not below minimum stock",
                        )
                    )
                    continue
                dedupe_key = f"low_stock:{part.id}:{part.min_stock}"
                candidates.append((part, available, gap, part.min_stock, dedupe_key))

            existing_keys = (
                {
                    key: request_id
                    for key, request_id in session.execute(
                        select(PurchaseRequest.dedupe_key, PurchaseRequest.id).where(
                            PurchaseRequest.dedupe_key.in_(
                                [candidate[4] for candidate in candidates]
                            )
                        )
                    ).all()
                }
                if candidates
                else {}
            )
            created: list[PurchaseRequestView] = []
            for part, available, gap, min_stock, dedupe_key in candidates:
                existing_id = existing_keys.get(dedupe_key)
                if existing_id is not None:
                    skipped.append(
                        LowStockSkippedView(
                            part_id=part.id,
                            internal_code=part.internal_code,
                            reason="existing_request",
                            message=f"Existing low-stock request {existing_id}",
                        )
                    )
                    continue
                request = PurchaseRequest(
                    part_id=part.id,
                    source_type="low_stock",
                    source_demand_qty=min_stock,
                    requested_qty=gap,
                    state="open",
                    dedupe_key=dedupe_key,
                    source_ref={
                        "min_stock": format_scaled(min_stock, part.quantity_scale),
                        "available_stock": format_scaled(available, part.quantity_scale),
                        "calculated_at": utcnow().isoformat(),
                    },
                    notes=notes,
                )
                session.add(request)
                _flush(session)
                record_audit(
                    session,
                    ctx,
                    action="purchase_request.create_low_stock",
                    target_type="purchase_request",
                    target_id=request.id,
                    summary=f"Created low-stock purchase request for {part.internal_code}",
                    details={
                        "part_id": part.id,
                        "available_stock": format_scaled(available, part.quantity_scale),
                        "min_stock": format_scaled(min_stock, part.quantity_scale),
                        "requested_qty": format_scaled(gap, part.quantity_scale),
                    },
                )
                created.append(
                    request_view(
                        session,
                        request,
                        allocated_qty=0,
                    )
                )
            _flush(session)
            return LowStockGenerationResult(created=created, skipped=skipped)

        return self.db.run_write(operation)

    def create_requests_from_shortage(
        self,
        ctx: ServiceContext,
        version_id: str,
        payload: ShortageConversionRequest,
    ) -> ShortageConversionResult:
        def operation(session: Session) -> ShortageConversionResult:
            version = load_version_for_shortage(session, version_id)
            analysis = analyze_shortage(session, version, payload.planned_quantity)
            analysis_by_part = {item.part_id: item for item in analysis.parts}
            notes = _clean_text(payload.notes, "notes", 2000)
            selected: list[tuple[Any, int, Part]] = []
            if payload.items is None:
                for item in analysis.parts:
                    part = session.get(Part, item.part_id)
                    if part is None or part.status != "active":
                        continue
                    shortage = parse_scaled(
                        item.realtime_shortage
                        if payload.basis == "realtime"
                        else item.projected_shortage,
                        part.quantity_scale,
                        "quantity",
                    )
                    if shortage > 0:
                        selected.append((item, shortage, part))
            else:
                seen_parts: set[str] = set()
                for entry in payload.items:
                    if entry.part_id in seen_parts:
                        raise DomainValidationError(
                            "Duplicate part in shortage conversion",
                            code="duplicate_purchase_request_part",
                        )
                    seen_parts.add(entry.part_id)
                    item = analysis_by_part.get(entry.part_id)
                    if item is None:
                        raise DomainValidationError(
                            "Part is not present in the shortage result",
                            code="part_not_in_shortage",
                            details={"part_id": entry.part_id},
                        )
                    part = session.get(Part, entry.part_id)
                    if part is None:
                        raise NotFoundError("Part not found", code="part_not_found")
                    if part.status != "active":
                        raise DomainValidationError(
                            "Only active parts can be purchased",
                            code="part_not_purchasable",
                            details={"part_id": part.id, "status": part.status},
                        )
                    try:
                        quantity = parse_scaled(entry.quantity, part.quantity_scale, "quantity")
                    except ValueError as exc:
                        raise DomainValidationError(str(exc), code="invalid_quantity") from exc
                    if quantity <= 0:
                        raise DomainValidationError(
                            "quantity must be greater than zero",
                            code="invalid_quantity",
                        )
                    shortage = parse_scaled(
                        item.realtime_shortage
                        if payload.basis == "realtime"
                        else item.projected_shortage,
                        part.quantity_scale,
                        "quantity",
                    )
                    if shortage <= 0:
                        raise DomainValidationError(
                            "Selected part has no shortage for the chosen basis",
                            code="no_current_shortage",
                            details={"part_id": part.id},
                        )
                    if quantity > shortage:
                        raise DomainValidationError(
                            "Requested quantity exceeds the calculated shortage",
                            code="quantity_exceeds_shortage",
                            details={
                                "part_id": part.id,
                                "shortage": format_scaled(shortage, part.quantity_scale),
                            },
                        )
                    selected.append((item, quantity, part))

            keys = {
                f"shortage:{analysis.project_id}:{analysis.bom_version_id}:"
                f"{item.part_id}:{analysis.planned_quantity}"
                for item, _, _ in selected
            }
            existing = (
                list(
                    session.execute(
                        select(PurchaseRequest.id, PurchaseRequest.dedupe_key).where(
                            PurchaseRequest.dedupe_key.in_(list(keys))
                        )
                    ).all()
                )
                if keys
                else []
            )
            if existing:
                raise ConflictError(
                    "purchase_request_exists",
                    "A purchase request already exists for this shortage source, version, and plan",
                    details={
                        "request_ids": sorted(row[0] for row in existing),
                        "dedupe_keys": sorted(row[1] for row in existing),
                    },
                )
            leaf_ids = {
                source.leaf_bom_item_id
                for analysis_item in analysis.parts
                for source in analysis_item.sources
            }
            leaf_items = (
                {
                    bom_item.id: bom_item
                    for bom_item in session.scalars(
                        select(BomItem).where(BomItem.id.in_(sorted(leaf_ids)))
                    ).all()
                }
                if leaf_ids
                else {}
            )
            created: list[BomVersionConversionCreatedItem] = []
            for item, quantity, part in selected:
                raw_lines = []
                for source in item.sources:
                    leaf_step = source.path[-1]
                    bom_item = leaf_items.get(leaf_step.bom_item_id)
                    if bom_item is None:
                        continue
                    raw_lines.append(
                        {
                            "bom_item_id": bom_item.id,
                            "designators": bom_item.designators,
                            "quantity": format_scaled(bom_item.quantity, bom_item.quantity_scale),
                            "unit": bom_item.unit,
                            "raw_internal_code": bom_item.raw_internal_code,
                            "raw_manufacturer": bom_item.raw_manufacturer,
                            "raw_mpn": bom_item.raw_mpn,
                            "raw_name": bom_item.raw_name,
                            "raw_package": bom_item.raw_package,
                            "bom_id": leaf_step.bom_id,
                            "bom_code": leaf_step.bom_code,
                            "bom_version_id": leaf_step.bom_version_id,
                            "bom_version": leaf_step.version,
                            "level": source.level,
                            "per_unit_quantity": source.per_unit_quantity,
                            "path": [step.model_dump(mode="json") for step in source.path],
                        }
                    )
                source_ref = {
                    "project_id": analysis.project_id,
                    "project_code": analysis.project_code,
                    "project_name": analysis.project_name,
                    "bom_id": analysis.bom_id,
                    "bom_code": analysis.bom_code,
                    "bom_name": analysis.bom_name,
                    "bom_version_id": analysis.bom_version_id,
                    "bom_version": analysis.version,
                    "planned_quantity": analysis.planned_quantity,
                    "basis": payload.basis,
                    "calculated_at": analysis.calculated_at.isoformat(),
                    "requirement": item.requirement,
                    "available_stock": item.available_stock,
                    "in_transit": item.in_transit,
                    "realtime_shortage": item.realtime_shortage,
                    "projected_shortage": item.projected_shortage,
                    "multi_level": analysis.is_multi_level,
                    "bom_items": raw_lines,
                }
                dedupe_key = (
                    f"shortage:{analysis.project_id}:{analysis.bom_version_id}:"
                    f"{part.id}:{analysis.planned_quantity}"
                )
                request = PurchaseRequest(
                    part_id=part.id,
                    project_id=analysis.project_id,
                    bom_version_id=analysis.bom_version_id,
                    source_type="shortage",
                    source_demand_qty=parse_scaled(
                        item.requirement, part.quantity_scale, "quantity"
                    ),
                    requested_qty=quantity,
                    planned_quantity=analysis.planned_quantity,
                    basis=payload.basis,
                    state="open",
                    dedupe_key=dedupe_key,
                    source_ref=source_ref,
                    notes=notes,
                )
                session.add(request)
                _flush(session)
                record_audit(
                    session,
                    ctx,
                    action="purchase_request.create_shortage",
                    target_type="purchase_request",
                    target_id=request.id,
                    summary=f"Created shortage purchase request for {part.internal_code}",
                    details={
                        "project_id": analysis.project_id,
                        "bom_version_id": analysis.bom_version_id,
                        "planned_quantity": analysis.planned_quantity,
                        "basis": payload.basis,
                        "requested_qty": format_scaled(quantity, part.quantity_scale),
                        "source_demand_qty": item.requirement,
                    },
                )
                created.append(
                    BomVersionConversionCreatedItem(
                        purchase_request_id=request.id,
                        part_id=part.id,
                        requested_qty=format_scaled(quantity, part.quantity_scale),
                    )
                )
            _flush(session)
            return ShortageConversionResult(
                planned_quantity=analysis.planned_quantity,
                basis=payload.basis,
                created=created,
            )

        return self.db.run_write(operation)

    def create_requests_from_plan(
        self, ctx: ServiceContext, payload: BomPlanConversionRequest
    ) -> BomPlanConversionResult:
        def operation(session: Session) -> BomPlanConversionResult:
            roots = []
            for root in payload.roots:
                version = load_version_for_shortage(session, root.bom_version_id)
                roots.append((version, root.planned_quantity))
            analysis = analyze_plan(session, roots, confirm_overlap=payload.confirm_overlap)
            analysis_by_part = {item.part_id: item for item in analysis.parts}
            notes = _clean_text(payload.notes, "notes", 2000)
            selected: list[tuple[Any, int, Part]] = []
            if payload.items is None:
                for item in analysis.parts:
                    part = session.get(Part, item.part_id)
                    if part is None or part.status != "active":
                        continue
                    shortage = parse_scaled(
                        item.realtime_shortage
                        if payload.basis == "realtime"
                        else item.projected_shortage,
                        part.quantity_scale,
                        "quantity",
                    )
                    if shortage > 0:
                        selected.append((item, shortage, part))
            else:
                seen_parts: set[str] = set()
                for entry in payload.items:
                    if entry.part_id in seen_parts:
                        raise DomainValidationError(
                            "Duplicate part in shortage conversion",
                            code="duplicate_purchase_request_part",
                        )
                    seen_parts.add(entry.part_id)
                    item = analysis_by_part.get(entry.part_id)
                    if item is None:
                        raise DomainValidationError(
                            "Part is not present in the shortage plan result",
                            code="part_not_in_shortage",
                            details={"part_id": entry.part_id},
                        )
                    part = session.get(Part, entry.part_id)
                    if part is None:
                        raise NotFoundError("Part not found", code="part_not_found")
                    if part.status != "active":
                        raise DomainValidationError(
                            "Only active parts can be purchased",
                            code="part_not_purchasable",
                            details={"part_id": part.id, "status": part.status},
                        )
                    try:
                        quantity = parse_scaled(entry.quantity, part.quantity_scale, "quantity")
                    except ValueError as exc:
                        raise DomainValidationError(str(exc), code="invalid_quantity") from exc
                    if quantity <= 0:
                        raise DomainValidationError(
                            "quantity must be greater than zero",
                            code="invalid_quantity",
                        )
                    shortage = parse_scaled(
                        item.realtime_shortage
                        if payload.basis == "realtime"
                        else item.projected_shortage,
                        part.quantity_scale,
                        "quantity",
                    )
                    if shortage <= 0:
                        raise DomainValidationError(
                            "Selected part has no shortage for the chosen basis",
                            code="no_current_shortage",
                            details={"part_id": part.id},
                        )
                    if quantity > shortage:
                        raise DomainValidationError(
                            "quantity exceeds the calculated shortage",
                            code="quantity_exceeds_shortage",
                            details={
                                "part_id": part.id,
                                "shortage": format_scaled(shortage, part.quantity_scale),
                            },
                        )
                    selected.append((item, quantity, part))
            root_signature = sorted(
                (
                    root.bom_version_id,
                    root.planned_quantity,
                )
                for root in payload.roots
            )
            plan_hash = hashlib.sha256(
                json.dumps(root_signature, separators=(",", ":")).encode("utf-8")
            ).hexdigest()[:24]
            single_root = len(analysis.roots) == 1
            all_same_project = len({root.project_id for root in analysis.roots}) == 1
            project_id = analysis.roots[0].project_id if all_same_project else None
            bom_version_id = analysis.roots[0].bom_version_id if single_root else None
            planned_quantity = analysis.roots[0].planned_quantity if single_root else None
            dedupe_keys = []
            for item, _quantity, part in selected:
                if single_root:
                    dedupe_key = (
                        f"shortage:{analysis.roots[0].project_id}:"
                        f"{analysis.roots[0].bom_version_id}:{part.id}:"
                        f"{analysis.roots[0].planned_quantity}"
                    )
                else:
                    dedupe_key = f"shortage-plan:{plan_hash}:{part.id}"
                dedupe_keys.append((item, part, dedupe_key))
            existing = list(
                session.scalars(
                    select(PurchaseRequest)
                    .where(
                        PurchaseRequest.dedupe_key.in_(
                            [dedupe_key for _, _, dedupe_key in dedupe_keys]
                        )
                    )
                    .order_by(PurchaseRequest.id)
                ).all()
            )
            if existing:
                raise ConflictError(
                    "purchase_request_exists",
                    "A purchase request already exists for this BOM plan",
                    details={
                        "dedupe_keys": sorted(
                            request.dedupe_key for request in existing if request.dedupe_key
                        ),
                        "request_ids": sorted(request.id for request in existing),
                    },
                )
            leaf_ids = {
                source.leaf_bom_item_id
                for item, _quantity, _part in selected
                for source in item.sources
            }
            leaf_items = (
                {
                    bom_item.id: bom_item
                    for bom_item in session.scalars(
                        select(BomItem).where(BomItem.id.in_(sorted(leaf_ids)))
                    ).all()
                }
                if leaf_ids
                else {}
            )
            roots_payload = [root.model_dump(mode="json") for root in analysis.roots]
            created: list[BomVersionConversionCreatedItem] = []
            for (item, quantity, part), (_, _, dedupe_key) in zip(
                selected, dedupe_keys, strict=True
            ):
                raw_lines = []
                for source in item.sources:
                    leaf_step = source.path[-1]
                    bom_item = leaf_items.get(leaf_step.bom_item_id)
                    if bom_item is None:
                        continue
                    raw_lines.append(
                        {
                            "bom_item_id": bom_item.id,
                            "designators": bom_item.designators,
                            "quantity": format_scaled(bom_item.quantity, bom_item.quantity_scale),
                            "unit": bom_item.unit,
                            "raw_internal_code": bom_item.raw_internal_code,
                            "raw_manufacturer": bom_item.raw_manufacturer,
                            "raw_mpn": bom_item.raw_mpn,
                            "raw_name": bom_item.raw_name,
                            "raw_package": bom_item.raw_package,
                            "bom_id": leaf_step.bom_id,
                            "bom_code": leaf_step.bom_code,
                            "bom_version_id": leaf_step.bom_version_id,
                            "bom_version": leaf_step.version,
                            "level": source.level,
                            "root_multiplier": source.root_multiplier,
                            "per_unit_quantity": source.per_unit_quantity,
                            "path": [step.model_dump(mode="json") for step in source.path],
                        }
                    )
                source_ref: dict[str, Any] = {
                    "roots": roots_payload,
                    "basis": payload.basis,
                    "calculated_at": analysis.calculated_at.isoformat(),
                    "requirement": item.requirement,
                    "available_stock": item.available_stock,
                    "in_transit": item.in_transit,
                    "realtime_shortage": item.realtime_shortage,
                    "projected_shortage": item.projected_shortage,
                    "multi_level": analysis.is_multi_level,
                    "bom_items": raw_lines,
                }
                if single_root:
                    root = analysis.roots[0]
                    source_ref.update(
                        {
                            "project_id": root.project_id,
                            "project_code": root.project_code,
                            "project_name": root.project_name,
                            "bom_id": root.bom_id,
                            "bom_code": root.bom_code,
                            "bom_name": root.bom_name,
                            "bom_version_id": root.bom_version_id,
                            "bom_version": root.version,
                            "planned_quantity": root.planned_quantity,
                        }
                    )
                request = PurchaseRequest(
                    part_id=part.id,
                    project_id=project_id,
                    bom_version_id=bom_version_id,
                    source_type="shortage",
                    source_demand_qty=parse_scaled(
                        item.requirement, part.quantity_scale, "quantity"
                    ),
                    requested_qty=quantity,
                    planned_quantity=planned_quantity,
                    basis=payload.basis,
                    state="open",
                    dedupe_key=dedupe_key,
                    source_ref=source_ref,
                    notes=notes,
                )
                session.add(request)
                _flush(session)
                record_audit(
                    session,
                    ctx,
                    action="purchase_request.create_shortage_plan",
                    target_type="purchase_request",
                    target_id=request.id,
                    summary=f"Created plan shortage purchase request for {part.internal_code}",
                    details={
                        "roots": root_signature,
                        "basis": payload.basis,
                        "requested_qty": format_scaled(quantity, part.quantity_scale),
                        "source_demand_qty": item.requirement,
                    },
                )
                created.append(
                    BomVersionConversionCreatedItem(
                        purchase_request_id=request.id,
                        part_id=part.id,
                        requested_qty=format_scaled(quantity, part.quantity_scale),
                    )
                )
            _flush(session)
            return BomPlanConversionResult(
                basis=payload.basis, roots=analysis.roots, created=created
            )

        return self.db.run_write(operation)

    # ------------------------------------------------------------------ merge
    def _unique_source_demand(self, requests: list[PurchaseRequest]) -> int:
        seen: set[tuple[Any, ...]] = set()
        total = 0
        for request in requests:
            if request.source_type == "shortage":
                if request.project_id and request.bom_version_id and request.planned_quantity:
                    key: tuple[Any, ...] = (
                        "shortage",
                        request.project_id,
                        request.bom_version_id,
                        request.planned_quantity,
                        request.part_id,
                    )
                else:
                    key = ("shortage", request.id)
            elif request.source_type == "low_stock":
                key = ("low_stock", request.part_id, request.source_demand_qty)
            else:
                key = ("manual", request.id)
            if key in seen:
                continue
            seen.add(key)
            total += request.source_demand_qty
        return total

    def _merge_plans(
        self, session: Session, requests: list[PurchaseRequest], basis: ShortageBasis
    ) -> list[_MergePartPlan]:
        if not requests:
            return []
        allocated = allocation_totals(session, [request.id for request in requests])
        grouped: dict[str, list[PurchaseRequest]] = {}
        for request in sorted(requests, key=lambda row: row.id):
            grouped.setdefault(request.part_id, []).append(request)
        part_ids = list(grouped)
        stock = part_stock_quantities(session, part_ids)
        in_transit = in_transit_quantities(session, part_ids)
        plans: list[_MergePartPlan] = []
        for part_id, group in grouped.items():
            part = group[0].part
            sources = [
                _MergeSource(
                    request=request,
                    allocated_qty=allocated.get(request.id, 0),
                    remaining_qty=max(0, request.requested_qty - allocated.get(request.id, 0)),
                )
                for request in group
            ]
            demand = self._unique_source_demand(group)
            remaining_total = sum(source.remaining_qty for source in sources)
            available = stock.get(part_id, (0, 0))[0]
            transit = in_transit.get(part_id, 0)
            realtime = max(0, demand - available)
            projected = max(0, demand - available - transit)
            required = realtime if basis == "realtime" else projected
            order_qty = min(required, remaining_total)
            allocations = proportional_allocations(
                order_qty,
                [(source.request.id, source.remaining_qty) for source in sources],
            )
            plans.append(
                _MergePartPlan(
                    part=part,
                    sources=sources,
                    source_demand_qty=demand,
                    remaining_total=remaining_total,
                    available_qty=available,
                    in_transit_qty=transit,
                    realtime_shortage_qty=realtime,
                    projected_shortage_qty=projected,
                    required_qty=required,
                    order_qty=order_qty,
                    uncovered_qty=required - order_qty,
                    allocations=allocations,
                )
            )
        return sorted(plans, key=lambda plan: (plan.part.internal_code, plan.part.id))

    def _validate_requests_mergeable(self, requests: list[PurchaseRequest]) -> None:
        if not requests:
            raise DomainValidationError(
                "Select at least one purchase request", code="request_ids_required"
            )
        not_confirmed = [request.id for request in requests if request.state != "confirmed"]
        if not_confirmed:
            raise ConflictError(
                "purchase_request_not_confirmed",
                "Only confirmed purchase requests can be merged",
                details={"request_ids": sorted(not_confirmed)},
            )

    def _merge_part_view(self, plan: _MergePartPlan, basis: ShortageBasis) -> PurchaseMergePartView:
        part = plan.part
        scale = part.quantity_scale
        sources = []
        for source in plan.sources:
            request = source.request
            project = request.project
            version = request.bom_version
            sources.append(
                PurchaseMergeSourceView(
                    request_id=request.id,
                    source_type=request.source_type,
                    state=request.state,
                    project_id=request.project_id,
                    project_code=project.code if project else None,
                    project_name=project.name if project else None,
                    bom_version_id=request.bom_version_id,
                    bom_version=version.version if version else None,
                    bom_code=version.bom.code if version and version.bom else None,
                    bom_name=version.bom.name if version and version.bom else None,
                    planned_quantity=request.planned_quantity,
                    basis=request.basis,
                    requested_qty=format_scaled(request.requested_qty, scale),
                    allocated_qty=format_scaled(source.allocated_qty, scale),
                    remaining_qty=format_scaled(source.remaining_qty, scale),
                    source_demand_qty=format_scaled(request.source_demand_qty, scale),
                )
            )
        required = (
            plan.realtime_shortage_qty if basis == "realtime" else plan.projected_shortage_qty
        )
        return PurchaseMergePartView(
            part_id=part.id,
            part_internal_code=part.internal_code,
            part_name=part.name,
            part_manufacturer_name=part.manufacturer.name if part.manufacturer else None,
            part_mpn=part.mpn,
            part_package=part.package,
            part_base_unit=part.base_unit,
            part_quantity_scale=scale,
            part_status=part.status,
            source_demand_qty=format_scaled(plan.source_demand_qty, scale),
            before_qty=format_scaled(plan.remaining_total, scale),
            after_qty=format_scaled(required, scale),
            realtime_shortage=format_scaled(plan.realtime_shortage_qty, scale),
            projected_shortage=format_scaled(plan.projected_shortage_qty, scale),
            available_qty=format_scaled(plan.available_qty, scale),
            in_transit_qty=format_scaled(plan.in_transit_qty, scale),
            order_qty=format_scaled(plan.order_qty, scale),
            uncovered_qty=format_scaled(plan.uncovered_qty, scale),
            sources=sources,
            allocations=[
                PurchaseMergeAllocationView(
                    purchase_request_id=request_id,
                    quantity=format_scaled(quantity, scale),
                )
                for request_id, quantity in plan.allocations
            ],
        )

    def merge_preview(
        self, *, request_ids: list[str], basis: ShortageBasis
    ) -> PurchaseMergePreview:
        with self.db.session() as session:
            requests = self._load_requests(session, request_ids)
            self._validate_requests_mergeable(requests)
            plans = self._merge_plans(session, requests, basis)
            return PurchaseMergePreview(
                request_ids=sorted({request.id for request in requests}),
                basis=basis,
                calculated_at=utcnow(),
                parts=[self._merge_part_view(plan, basis) for plan in plans],
            )

    # ------------------------------------------------------------------ orders
    def list_orders(
        self,
        *,
        page: PageParams,
        q: str | None = None,
        state: str | None = None,
        supplier_id: str | None = None,
        part_id: str | None = None,
        ordered_from: datetime | None = None,
        ordered_to: datetime | None = None,
        sort: str | None = None,
    ) -> Page[PurchaseOrderSummary]:
        column, descending = resolve_sort(sort, ORDER_SORTABLE, "-created_at")
        if state is not None and state not in ORDER_STATES:
            raise DomainValidationError("Invalid purchase order state", code="invalid_state")
        with self.db.session() as session:
            conditions = []
            if state:
                conditions.append(PurchaseOrder.state == state)
            if supplier_id:
                conditions.append(PurchaseOrder.supplier_id == supplier_id)
            if part_id:
                conditions.append(
                    exists(
                        select(PurchaseItem.id).where(
                            PurchaseItem.purchase_order_id == PurchaseOrder.id,
                            PurchaseItem.part_id == part_id,
                        )
                    )
                )
            if ordered_from is not None:
                conditions.append(PurchaseOrder.ordered_at >= ordered_from)
            if ordered_to is not None:
                conditions.append(PurchaseOrder.ordered_at <= ordered_to)
            if q and q.strip():
                pattern = f"%{_escape_like(q.strip().lower())}%"
                conditions.append(
                    or_(
                        func.lower(PurchaseOrder.order_no).like(pattern, escape="\\"),
                        func.lower(PurchaseOrder.notes).like(pattern, escape="\\"),
                        PurchaseOrder.supplier.has(
                            func.lower(Supplier.name).like(pattern, escape="\\")
                        ),
                    )
                )
            total = (
                session.scalar(select(func.count()).select_from(PurchaseOrder).where(*conditions))
                or 0
            )
            order = column.desc() if descending else column.asc()
            orders = list(
                session.scalars(
                    select(PurchaseOrder)
                    .options(joinedload(PurchaseOrder.supplier))
                    .where(*conditions)
                    .order_by(order, PurchaseOrder.id)
                    .offset(page.offset)
                    .limit(page.page_size)
                ).all()
            )
            counts: dict[str, int] = {}
            if orders:
                counts = {
                    purchase_order_id: count
                    for purchase_order_id, count in session.execute(
                        select(PurchaseItem.purchase_order_id, func.count())
                        .where(
                            PurchaseItem.purchase_order_id.in_(
                                [purchase_order.id for purchase_order in orders]
                            )
                        )
                        .group_by(PurchaseItem.purchase_order_id)
                    ).all()
                }
            items = [order_summary(order, item_count=counts.get(order.id, 0)) for order in orders]
            return make_page(items, total, page.page, page.page_size)

    def get_order(self, order_id: str) -> PurchaseOrderDetail:
        with self.db.session() as session:
            order = load_order(session, order_id)
            if order is None:
                raise NotFoundError("Purchase order not found", code="purchase_order_not_found")
            return order_detail(session, order)

    def awaiting_receipt_orders(self, *, limit: int = 10) -> tuple[int, list[PurchaseOrderSummary]]:
        with self.db.session() as session:
            conditions = [PurchaseOrder.state.in_(("ordered", "partially_received"))]
            total = (
                session.scalar(select(func.count()).select_from(PurchaseOrder).where(*conditions))
                or 0
            )
            orders = list(
                session.scalars(
                    select(PurchaseOrder)
                    .options(joinedload(PurchaseOrder.supplier))
                    .where(*conditions)
                    .order_by(PurchaseOrder.ordered_at, PurchaseOrder.id)
                    .limit(limit)
                ).all()
            )
            counts: dict[str, int] = {}
            if orders:
                counts = {
                    order_id: count
                    for order_id, count in session.execute(
                        select(PurchaseItem.purchase_order_id, func.count())
                        .where(PurchaseItem.purchase_order_id.in_([order.id for order in orders]))
                        .group_by(PurchaseItem.purchase_order_id)
                    ).all()
                }
            return total, [
                order_summary(order, item_count=counts.get(order.id, 0)) for order in orders
            ]

    def _build_draft_items(
        self,
        session: Session,
        supplier: Supplier,
        inputs: list[PurchaseOrderItemInput],
    ) -> list[PurchaseItem]:
        items: list[PurchaseItem] = []
        for index, entry in enumerate(inputs):
            part = self._load_part_for_purchase(session, entry.part_id)
            quantity = self._quantity_for_part(part, entry.quantity)
            supplier_part = self._validate_supplier_part(
                session,
                entry.supplier_part_id,
                part=part,
                supplier=supplier,
            )
            url = _clean_url(entry.url, "url")
            items.append(
                PurchaseItem(
                    part_id=part.id,
                    supplier_part_id=supplier_part.id if supplier_part else None,
                    url=url,
                    qty_ordered=quantity,
                    qty_cancelled=0,
                    qty_received=0,
                    sort_order=index,
                    part=part,
                    supplier_part=supplier_part,
                )
            )
        return items

    def create_order_draft(
        self, ctx: ServiceContext, payload: PurchaseOrderCreate
    ) -> PurchaseOrderDetail:
        def operation(session: Session) -> PurchaseOrderDetail:
            supplier = self._load_supplier(session, payload.supplier_id)
            order_no = self._clean_order_no(payload.order_no)
            self._check_order_no_unique(session, supplier_id=supplier.id, order_no=order_no)
            items = self._build_draft_items(session, supplier, payload.items)
            order = PurchaseOrder(
                supplier_id=supplier.id,
                order_no=order_no,
                notes=_clean_text(payload.notes, "notes", 4000),
                state="draft",
                items=items,
            )
            order.supplier = supplier
            session.add(order)
            _flush(session)
            record_audit(
                session,
                ctx,
                action="purchase_order.create",
                target_type="purchase_order",
                target_id=order.id,
                summary=f"Created draft purchase order for {supplier.name}",
                details={"supplier_id": supplier.id, "item_count": len(items)},
            )
            _flush(session)
            loaded = load_order(session, order.id)
            assert loaded is not None
            return order_detail(session, loaded)

        return self.db.run_write(operation)

    def update_draft_order(
        self, ctx: ServiceContext, order_id: str, payload: PurchaseOrderDraftUpdate
    ) -> PurchaseOrderDetail:
        def operation(session: Session) -> PurchaseOrderDetail:
            order = self._lock_order(session, order_id)
            if order.state != "draft":
                raise ConflictError(
                    "purchase_order_not_draft",
                    "Only draft purchase orders can be edited",
                    details={"state": order.state},
                )
            fields = payload.model_fields_set
            supplier = order.supplier
            new_supplier = supplier
            current_supplier_id = order.supplier_id
            if "supplier_id" in fields:
                if payload.supplier_id is None:
                    raise DomainValidationError("supplier_id must not be null")
                new_supplier = self._load_supplier(session, payload.supplier_id)
                supplier = new_supplier
            new_order_no = order.order_no
            if "order_no" in fields:
                new_order_no = self._clean_order_no(payload.order_no)
            self._check_order_no_unique(
                session,
                supplier_id=new_supplier.id,
                order_no=new_order_no,
                exclude_order_id=order.id,
            )
            changed: list[str] = []
            supplier_changed = new_supplier.id != current_supplier_id
            if new_order_no != order.order_no:
                order.order_no = new_order_no
                changed.append("order_no")
            if "notes" in fields:
                new_notes = _clean_text(payload.notes, "notes", 4000)
                if new_notes != order.notes:
                    order.notes = new_notes
                    changed.append("notes")
            if "items" in fields:
                if payload.items is None:
                    raise DomainValidationError("items must not be null")
                if any(item.allocations for item in order.items):
                    raise ConflictError(
                        "purchase_order_has_allocations",
                        "Draft orders with allocations cannot replace items",
                    )
                new_items = self._build_draft_items(session, supplier, payload.items)
                order.items = new_items
                changed.append("items")
            elif supplier_changed:
                for item in order.items:
                    if item.supplier_part_id:
                        supplier_part = session.get(SupplierPart, item.supplier_part_id)
                        if (
                            supplier_part is None
                            or supplier_part.supplier_id != new_supplier.id
                            or supplier_part.part_id != item.part_id
                        ):
                            raise DomainValidationError(
                                "Existing item supplier channel does not match the new supplier",
                                code="supplier_part_mismatch",
                            )
            if supplier_changed:
                order.supplier_id = new_supplier.id
                order.supplier = new_supplier
                supplier = new_supplier
                changed.append("supplier_id")
            if changed:
                record_audit(
                    session,
                    ctx,
                    action="purchase_order.update",
                    target_type="purchase_order",
                    target_id=order.id,
                    summary="Updated draft purchase order",
                    details={"fields": sorted(changed)},
                )
                _flush(session)
            loaded = load_order(session, order.id)
            assert loaded is not None
            return order_detail(session, loaded)

        return self.db.run_write(operation)

    def confirm_order(
        self, ctx: ServiceContext, order_id: str, payload: PurchaseOrderConfirm
    ) -> PurchaseOrderDetail:
        def operation(session: Session) -> PurchaseOrderDetail:
            order = self._lock_order(session, order_id)
            if order.state != "draft":
                raise ConflictError(
                    "purchase_order_not_draft",
                    "Only draft purchase orders can be confirmed",
                    details={"state": order.state},
                )
            if not order.items:
                raise DomainValidationError(
                    "Purchase order needs at least one item", code="purchase_order_empty"
                )
            supplier = self._load_supplier(session, order.supplier_id)
            order.supplier = supplier
            for item in order.items:
                self._load_part_for_purchase(session, item.part_id)
                if item.supplier_part_id:
                    self._validate_supplier_part(
                        session,
                        item.supplier_part_id,
                        part=item.part,
                        supplier=supplier,
                    )
            order.state = "ordered"
            order.ordered_at = payload.ordered_at or utcnow()
            record_audit(
                session,
                ctx,
                action="purchase_order.confirm",
                target_type="purchase_order",
                target_id=order.id,
                summary="Confirmed purchase order",
                details={"item_count": len(order.items)},
            )
            publish_purchase_order_event(
                session,
                ctx,
                event_type="purchase.ordered",
                order=order,
                enabled=self.db.settings.webhook_enabled,
            )
            _flush(session)
            loaded = load_order(session, order.id)
            assert loaded is not None
            return order_detail(session, loaded)

        return self.db.run_write(operation)

    def create_order_from_requests(
        self, ctx: ServiceContext, payload: PurchaseOrderFromRequestsCreate
    ) -> PurchaseOrderDetail:
        def operation(session: Session) -> PurchaseOrderDetail:
            supplier = self._load_supplier(session, payload.supplier_id)
            order_no = self._clean_order_no(payload.order_no)
            self._check_order_no_unique(session, supplier_id=supplier.id, order_no=order_no)
            requests = self._lock_requests(session, payload.request_ids)
            self._validate_requests_mergeable(requests)
            plans = self._merge_plans(session, requests, payload.basis)
            channel_by_part: dict[str, PurchaseOrderChannelSelection] = {}
            for channel in payload.channels:
                if channel.part_id in channel_by_part:
                    raise DomainValidationError(
                        "Duplicate channel selection for a part",
                        code="duplicate_channel_selection",
                    )
                channel_by_part[channel.part_id] = channel
            ordered_part_ids = {plan.part.id for plan in plans if plan.order_qty > 0}
            unknown_channels = [
                part_id for part_id in channel_by_part if part_id not in ordered_part_ids
            ]
            if unknown_channels:
                raise DomainValidationError(
                    "Channel selection references a part that is not in this order",
                    code="channel_selection_unknown_part",
                    details={"part_ids": sorted(unknown_channels)},
                )
            items: list[PurchaseItem] = []
            for plan in plans:
                if plan.order_qty <= 0:
                    continue
                part = self._load_part_for_purchase(session, plan.part.id)
                channel = channel_by_part.get(part.id)
                supplier_part = None
                url = None
                if channel is not None:
                    supplier_part = self._validate_supplier_part(
                        session,
                        channel.supplier_part_id,
                        part=part,
                        supplier=supplier,
                    )
                    url = _clean_url(channel.url, "url")
                item = PurchaseItem(
                    part_id=part.id,
                    supplier_part_id=supplier_part.id if supplier_part else None,
                    url=url,
                    qty_ordered=plan.order_qty,
                    qty_cancelled=0,
                    qty_received=0,
                    sort_order=len(items),
                    part=part,
                    supplier_part=supplier_part,
                )
                for request_id, quantity in plan.allocations:
                    item.allocations.append(
                        PurchaseAllocation(
                            purchase_request_id=request_id,
                            allocated_qty=quantity,
                        )
                    )
                items.append(item)
            if not items:
                raise ConflictError(
                    "nothing_to_order",
                    "Current stock, in-transit stock, and selected requests leave nothing to order",
                )
            order = PurchaseOrder(
                supplier_id=supplier.id,
                order_no=order_no,
                notes=_clean_text(payload.notes, "notes", 4000),
                state="ordered",
                ordered_at=payload.ordered_at or utcnow(),
                items=items,
            )
            order.supplier = supplier
            session.add(order)
            _flush(session)
            record_audit(
                session,
                ctx,
                action="purchase_order.create_from_requests",
                target_type="purchase_order",
                target_id=order.id,
                summary="Placed merged purchase order",
                details={
                    "supplier_id": supplier.id,
                    "basis": payload.basis,
                    "request_ids": sorted({request.id for request in requests}),
                    "item_count": len(items),
                },
            )
            publish_purchase_order_event(
                session,
                ctx,
                event_type="purchase.ordered",
                order=order,
                enabled=self.db.settings.webhook_enabled,
            )
            _flush(session)
            loaded = load_order(session, order.id)
            assert loaded is not None
            return order_detail(session, loaded)

        return self.db.run_write(operation)

    def cancel_order(self, ctx: ServiceContext, order_id: str) -> PurchaseOrderDetail:
        def operation(session: Session) -> PurchaseOrderDetail:
            order = self._lock_order(session, order_id)
            if order.state not in {"draft", "ordered"}:
                raise ConflictError(
                    "purchase_order_not_cancellable",
                    "Only draft or fully unreceived ordered purchase orders can be cancelled",
                    details={"state": order.state},
                )
            if any(item.qty_received > 0 for item in order.items):
                raise ConflictError(
                    "purchase_order_has_receipts",
                    "Orders with effective receipts must be closed instead",
                )
            for item in order.items:
                item.qty_cancelled = item.qty_ordered
            order.state = "cancelled"
            order.cancelled_at = utcnow()
            record_audit(
                session,
                ctx,
                action="purchase_order.cancel",
                target_type="purchase_order",
                target_id=order.id,
                summary="Cancelled purchase order",
            )
            publish_purchase_order_event(
                session,
                ctx,
                event_type="purchase.closed",
                order=order,
                enabled=self.db.settings.webhook_enabled,
                extra={"reason": "cancelled"},
            )
            _flush(session)
            loaded = load_order(session, order.id)
            assert loaded is not None
            return order_detail(session, loaded)

        return self.db.run_write(operation)

    def close_order(self, ctx: ServiceContext, order_id: str) -> PurchaseOrderDetail:
        def operation(session: Session) -> PurchaseOrderDetail:
            order = self._lock_order(session, order_id)
            if order.state != "partially_received":
                raise ConflictError(
                    "purchase_order_not_partially_received",
                    "Only partially received orders can close their remaining quantity",
                    details={"state": order.state},
                )
            for item in order.items:
                item.qty_cancelled = item.qty_ordered - item.qty_received
            order.state = "closed_partial"
            order.closed_at = utcnow()
            record_audit(
                session,
                ctx,
                action="purchase_order.close",
                target_type="purchase_order",
                target_id=order.id,
                summary="Closed remaining quantity on purchase order",
            )
            publish_purchase_order_event(
                session,
                ctx,
                event_type="purchase.closed",
                order=order,
                enabled=self.db.settings.webhook_enabled,
                extra={"reason": "closed_partial"},
            )
            _flush(session)
            loaded = load_order(session, order.id)
            assert loaded is not None
            return order_detail(session, loaded)

        return self.db.run_write(operation)

    def adjust_order(
        self, ctx: ServiceContext, order_id: str, payload: PurchaseOrderAdjust
    ) -> PurchaseOrderDetail:
        def operation(session: Session) -> PurchaseOrderDetail:
            order = self._lock_order(session, order_id)
            if order.state not in {"ordered", "partially_received"}:
                raise ConflictError(
                    "purchase_order_not_adjustable",
                    "Quantities can only be adjusted on ordered or partially received orders",
                    details={"state": order.state},
                )
            reason = _clean_required_text(payload.reason, "reason", 500)
            items_by_id = {item.id: item for item in order.items}
            seen: set[str] = set()
            changes: list[dict[str, Any]] = []
            for entry in payload.items:
                if entry.purchase_item_id in seen:
                    raise DomainValidationError(
                        "Duplicate purchase item in adjustment",
                        code="duplicate_adjustment_item",
                    )
                seen.add(entry.purchase_item_id)
                item = items_by_id.get(entry.purchase_item_id)
                if item is None:
                    raise NotFoundError(
                        "Purchase item not found in this order",
                        code="purchase_item_not_found",
                    )
                new_quantity = self._quantity_for_part(item.part, entry.quantity)
                allocated = sum(allocation.allocated_qty for allocation in item.allocations)
                minimum = item.qty_received + item.qty_cancelled
                if new_quantity < minimum:
                    raise DomainValidationError(
                        "New quantity cannot be below effective receipts plus cancelled quantity",
                        code="quantity_below_committed",
                    )
                if new_quantity < allocated:
                    raise DomainValidationError(
                        "New quantity cannot be below the quantity allocated to purchase requests",
                        code="quantity_below_allocated",
                    )
                if new_quantity != item.qty_ordered:
                    changes.append(
                        {
                            "purchase_item_id": item.id,
                            "old_quantity": format_scaled(
                                item.qty_ordered, item.part.quantity_scale
                            ),
                            "new_quantity": format_scaled(new_quantity, item.part.quantity_scale),
                        }
                    )
                    item.qty_ordered = new_quantity
            if changes:
                if all(
                    item.qty_ordered == item.qty_received + item.qty_cancelled
                    for item in order.items
                ) and any(item.qty_received > 0 for item in order.items):
                    order.state = "received"
                    order.closed_at = utcnow()
                record_audit(
                    session,
                    ctx,
                    action="purchase_order.adjust",
                    target_type="purchase_order",
                    target_id=order.id,
                    summary="Adjusted purchase order quantities",
                    details={"reason": reason, "changes": changes},
                )
                _flush(session)
            loaded = load_order(session, order.id)
            assert loaded is not None
            return order_detail(session, loaded)

        return self.db.run_write(operation)
