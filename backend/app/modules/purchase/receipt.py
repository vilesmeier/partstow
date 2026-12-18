from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.context import ServiceContext
from app.core.db import Database
from app.core.errors import ConflictError, DomainValidationError, NotFoundError
from app.core.idempotency import execute_idempotent
from app.core.types import utcnow
from app.core.units import format_scaled, parse_scaled
from app.models import (
    Location,
    PurchaseOrder,
    Receipt,
    ReceiptItem,
    StockMovement,
)
from app.modules.audit.service import record_audit
from app.modules.inventory.schemas import ReceiveRequest
from app.modules.inventory.service import InventoryService
from app.modules.material.service import _clean_required_text, _clean_text, _flush
from app.modules.purchase.events import publish_purchase_order_event
from app.modules.purchase.schemas import (
    PurchaseReceiptCreate,
    PurchaseReceiptResult,
)
from app.modules.purchase.views import load_order, order_detail, receipt_view


@dataclass
class _PreparedReceiptItem:
    purchase_item_id: str
    part_id: str
    quantity: int
    quantity_scale: int
    disposition: str
    reason: str | None
    location_id: str | None
    location_availability: str | None
    lot_code: str | None
    external_lot: str | None
    mfg_date: date | None
    expiry_date: date | None


def _require_actor(ctx: ServiceContext) -> str:
    if not ctx.actor_id:
        raise DomainValidationError("An authenticated actor is required", code="actor_required")
    return ctx.actor_id


class PurchaseReceiptService:
    def __init__(self, db: Database) -> None:
        self.db = db
        self.inventory = InventoryService(db)

    def confirm_receipt(
        self,
        ctx: ServiceContext,
        order_id: str,
        payload: PurchaseReceiptCreate,
        *,
        idempotency_key: str | None = None,
    ) -> PurchaseReceiptResult:
        def operation(session: Session) -> PurchaseReceiptResult:
            return execute_idempotent(
                session,
                ctx,
                scope_prefix="purchase.receipt",
                operation_name="confirm",
                key=idempotency_key,
                request_data={
                    "order_id": order_id,
                    "payload": payload.model_dump(mode="json"),
                },
                response_type=PurchaseReceiptResult,
                produce=lambda: self._confirm(session, ctx, order_id, payload),
            )

        return self.db.run_write(operation)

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

    def _prepare_items(
        self, session: Session, order: PurchaseOrder, payload: PurchaseReceiptCreate
    ) -> list[_PreparedReceiptItem]:
        items_by_id = {item.id: item for item in order.items}
        prepared: list[_PreparedReceiptItem] = []
        accepted_totals: dict[str, int] = {}
        for entry in payload.items:
            item = items_by_id.get(entry.purchase_item_id)
            if item is None:
                raise NotFoundError(
                    "Purchase item not found in this order",
                    code="purchase_item_not_found",
                    details={"purchase_item_id": entry.purchase_item_id},
                )
            part = item.part
            try:
                quantity = parse_scaled(entry.quantity, part.quantity_scale, "quantity")
            except ValueError as exc:
                raise DomainValidationError(str(exc), code="invalid_quantity") from exc
            if quantity <= 0:
                raise DomainValidationError(
                    "quantity must be greater than zero", code="invalid_quantity"
                )
            if entry.disposition == "rejected":
                reason = _clean_required_text(entry.reason or "", "reason", 500)
                prepared.append(
                    _PreparedReceiptItem(
                        purchase_item_id=item.id,
                        part_id=part.id,
                        quantity=quantity,
                        quantity_scale=part.quantity_scale,
                        disposition=entry.disposition,
                        reason=reason,
                        location_id=None,
                        location_availability=None,
                        lot_code=None,
                        external_lot=None,
                        mfg_date=None,
                        expiry_date=None,
                    )
                )
                continue

            if entry.location_id is None or not entry.location_id.strip():
                raise DomainValidationError(
                    "location_id is required for accepted receipt items",
                    code="location_required",
                )
            if entry.lot_code is None or not entry.lot_code.strip():
                raise DomainValidationError(
                    "lot_code is required for accepted receipt items",
                    code="lot_code_required",
                )
            location = session.get(Location, entry.location_id)
            if location is None:
                raise NotFoundError("Location not found", code="location_not_found")
            if location.status != "active":
                raise ConflictError(
                    "location_disabled", "Stock cannot be received into a disabled location"
                )
            expected_availability = "normal" if entry.disposition == "qualified" else "quarantine"
            if location.availability != expected_availability:
                raise DomainValidationError(
                    "Receipt disposition does not match the target location availability",
                    code="location_availability_mismatch",
                    details={
                        "location_id": location.id,
                        "availability": location.availability,
                        "disposition": entry.disposition,
                    },
                )
            if part.status != "active":
                raise ConflictError(
                    "part_not_active", "Stock can only be received into an active part"
                )
            accepted_totals[item.id] = accepted_totals.get(item.id, 0) + quantity
            reason = _clean_text(entry.reason, "reason", 500)
            prepared.append(
                _PreparedReceiptItem(
                    purchase_item_id=item.id,
                    part_id=part.id,
                    quantity=quantity,
                    quantity_scale=part.quantity_scale,
                    disposition=entry.disposition,
                    reason=reason,
                    location_id=location.id,
                    location_availability=location.availability,
                    lot_code=entry.lot_code.strip(),
                    external_lot=_clean_text(entry.external_lot, "external_lot", 128),
                    mfg_date=entry.mfg_date,
                    expiry_date=entry.expiry_date,
                )
            )
        for item_id, accepted in accepted_totals.items():
            item = items_by_id[item_id]
            pending = item.qty_ordered - item.qty_cancelled - item.qty_received
            if accepted > pending:
                raise ConflictError(
                    "over_receipt",
                    "Accepted quantity exceeds the remaining quantity on the purchase item",
                    details={
                        "purchase_item_id": item_id,
                        "remaining": format_scaled(max(0, pending), item.part.quantity_scale),
                        "requested": format_scaled(accepted, item.part.quantity_scale),
                    },
                )
        return prepared

    def _confirm(
        self,
        session: Session,
        ctx: ServiceContext,
        order_id: str,
        payload: PurchaseReceiptCreate,
    ) -> PurchaseReceiptResult:
        actor = _require_actor(ctx)
        order = self._lock_order(session, order_id)
        if order.state not in {"ordered", "partially_received"}:
            raise ConflictError(
                "purchase_order_not_receivable",
                "Only ordered or partially received purchase orders can be received",
                details={"state": order.state},
            )
        prepared = self._prepare_items(session, order, payload)
        scales = {item.id: item.part.quantity_scale for item in order.items}
        source_label = f"PO {order.order_no}" if order.order_no else f"PO {order.id}"
        source_label = source_label[:200]
        now = utcnow()
        receipt = Receipt(
            purchase_order_id=order.id,
            state="confirmed",
            confirmed_by=actor,
            confirmed_at=now,
            notes=_clean_text(payload.notes, "notes", 4000),
        )
        session.add(receipt)
        _flush(session)
        receipt_id = receipt.id
        accepted_totals: dict[str, int] = {}
        for item in prepared:
            if item.disposition == "rejected":
                session.add(
                    ReceiptItem(
                        receipt_id=receipt_id,
                        purchase_item_id=item.purchase_item_id,
                        disposition=item.disposition,
                        quantity=item.quantity,
                        reason=item.reason,
                        lot_id=None,
                        location_id=None,
                    )
                )
                continue
            assert item.location_id is not None
            assert item.lot_code is not None
            receive_response = self.inventory.receive_in_session(
                session,
                ctx,
                ReceiveRequest(
                    part_id=item.part_id,
                    location_id=item.location_id,
                    lot_code=item.lot_code,
                    quantity=format_scaled(item.quantity, item.quantity_scale),
                    external_lot=item.external_lot,
                    source=source_label,
                    mfg_date=item.mfg_date,
                    expiry_date=item.expiry_date,
                    note=None,
                    reason="Purchase receipt",
                ),
            )
            receipt_item = ReceiptItem(
                receipt_id=receipt_id,
                purchase_item_id=item.purchase_item_id,
                disposition=item.disposition,
                quantity=item.quantity,
                reason=item.reason,
                lot_id=receive_response.lot.id,
                location_id=item.location_id,
            )
            session.add(receipt_item)
            _flush(session)
            movement = session.get(
                StockMovement,
                receive_response.movement.id,
                populate_existing=True,
            )
            if movement is None:
                raise RuntimeError("Received stock movement disappeared")
            movement.receipt_item_id = receipt_item.id
            accepted_totals[item.purchase_item_id] = (
                accepted_totals.get(item.purchase_item_id, 0) + item.quantity
            )
            _flush(session)

        order = load_order(session, order_id)
        assert order is not None
        for order_item in order.items:
            received = accepted_totals.get(order_item.id, 0)
            if received:
                order_item.qty_received += received
        total_received = sum(order_item.qty_received for order_item in order.items)
        total_pending = sum(
            order_item.qty_ordered - order_item.qty_cancelled - order_item.qty_received
            for order_item in order.items
        )
        if total_received > 0:
            if total_pending == 0:
                order.state = "received"
                order.closed_at = utcnow()
            else:
                order.state = "partially_received"
        record_audit(
            session,
            ctx,
            action="purchase.receipt.confirm",
            target_type="purchase_receipt",
            target_id=receipt_id,
            summary="Confirmed purchase receipt",
            details={
                "purchase_order_id": order.id,
                "receipt_item_count": len(prepared),
                "accepted_quantity": {
                    key: format_scaled(value, scales.get(key, 0))
                    for key, value in accepted_totals.items()
                },
            },
        )
        if accepted_totals:
            publish_purchase_order_event(
                session,
                ctx,
                event_type="purchase.received",
                order=order,
                enabled=self.db.settings.webhook_enabled,
                extra={
                    "receipt_id": receipt_id,
                    "accepted_quantity": {
                        key: format_scaled(value, scales.get(key, 0))
                        for key, value in accepted_totals.items()
                    },
                },
            )
            if order.state == "received":
                publish_purchase_order_event(
                    session,
                    ctx,
                    event_type="purchase.closed",
                    order=order,
                    enabled=self.db.settings.webhook_enabled,
                    extra={"reason": "received", "receipt_id": receipt_id},
                )
        _flush(session)
        order = load_order(session, order_id)
        assert order is not None
        receipt_row = next((row for row in order.receipts if row.id == receipt_id), None)
        if receipt_row is None:
            raise RuntimeError("Receipt row disappeared after confirmation")
        return PurchaseReceiptResult(
            receipt=receipt_view(receipt_row),
            order=order_detail(session, order),
        )
