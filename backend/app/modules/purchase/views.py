"""Serialization helpers shared by purchase services and routers."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.units import format_scaled
from app.models import (
    Part,
    PurchaseAllocation,
    PurchaseItem,
    PurchaseOrder,
    PurchaseRequest,
    Receipt,
    ReceiptItem,
)
from app.modules.purchase.schemas import (
    PurchaseAllocationView,
    PurchaseOrderDetail,
    PurchaseOrderItemView,
    PurchaseOrderSummary,
    PurchaseRequestAllocationView,
    PurchaseRequestDetail,
    PurchaseRequestView,
    ReceiptItemView,
    ReceiptView,
)


def allocation_totals(session: Session, request_ids: list[str]) -> dict[str, int]:
    if not request_ids:
        return {}
    rows = session.execute(
        select(
            PurchaseAllocation.purchase_request_id,
            func.coalesce(func.sum(PurchaseAllocation.allocated_qty), 0),
        )
        .where(PurchaseAllocation.purchase_request_id.in_(request_ids))
        .group_by(PurchaseAllocation.purchase_request_id)
    ).all()
    return {row[0]: int(row[1] or 0) for row in rows}


def request_view(
    session: Session,
    request: PurchaseRequest,
    *,
    allocated_qty: int | None = None,
) -> PurchaseRequestView:
    if allocated_qty is None:
        allocated_qty = allocation_totals(session, [request.id]).get(request.id, 0)
    part = request.part
    project = request.project
    version = request.bom_version
    return PurchaseRequestView(
        id=request.id,
        part_id=request.part_id,
        part_internal_code=part.internal_code,
        part_name=part.name,
        part_base_unit=part.base_unit,
        part_quantity_scale=part.quantity_scale,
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
        source_demand_qty=format_scaled(request.source_demand_qty, part.quantity_scale),
        requested_qty=format_scaled(request.requested_qty, part.quantity_scale),
        allocated_qty=format_scaled(allocated_qty, part.quantity_scale),
        remaining_qty=format_scaled(request.requested_qty - allocated_qty, part.quantity_scale),
        source_ref=request.source_ref,
        notes=request.notes,
        confirmed_at=request.confirmed_at,
        cancelled_at=request.cancelled_at,
        created_at=request.created_at,
        updated_at=request.updated_at,
    )


def request_detail(session: Session, request: PurchaseRequest) -> PurchaseRequestDetail:
    allocated = allocation_totals(session, [request.id]).get(request.id, 0)
    view = request_view(session, request, allocated_qty=allocated)
    allocations = session.scalars(
        select(PurchaseAllocation)
        .where(PurchaseAllocation.purchase_request_id == request.id)
        .options(
            joinedload(PurchaseAllocation.purchase_item)
            .joinedload(PurchaseItem.order)
            .joinedload(PurchaseOrder.supplier),
        )
        .order_by(PurchaseAllocation.created_at, PurchaseAllocation.id)
    ).all()
    scale = request.part.quantity_scale
    allocation_views = [
        PurchaseRequestAllocationView(
            id=allocation.id,
            purchase_order_id=allocation.purchase_item.order.id,
            order_no=allocation.purchase_item.order.order_no,
            supplier_id=allocation.purchase_item.order.supplier_id,
            supplier_name=allocation.purchase_item.order.supplier.name,
            purchase_item_id=allocation.purchase_item_id,
            order_state=allocation.purchase_item.order.state,
            allocated_qty=format_scaled(allocation.allocated_qty, scale),
            created_at=allocation.created_at,
        )
        for allocation in allocations
    ]
    return PurchaseRequestDetail(**view.model_dump(), allocations=allocation_views)


def _allocation_view(allocation: PurchaseAllocation) -> PurchaseAllocationView:
    request = allocation.purchase_request
    return PurchaseAllocationView(
        id=allocation.id,
        purchase_request_id=allocation.purchase_request_id,
        allocated_qty=format_scaled(allocation.allocated_qty, request.part.quantity_scale),
        source_type=request.source_type,
        project_code=request.project.code if request.project else None,
        bom_version=request.bom_version.version if request.bom_version else None,
    )


def load_order(session: Session, order_id: str) -> PurchaseOrder | None:
    return session.scalar(
        select(PurchaseOrder)
        .options(
            joinedload(PurchaseOrder.supplier),
            selectinload(PurchaseOrder.items)
            .joinedload(PurchaseItem.part)
            .joinedload(Part.manufacturer),
            selectinload(PurchaseOrder.items).joinedload(PurchaseItem.supplier_part),
            selectinload(PurchaseOrder.items)
            .selectinload(PurchaseItem.allocations)
            .joinedload(PurchaseAllocation.purchase_request)
            .joinedload(PurchaseRequest.project),
            selectinload(PurchaseOrder.items)
            .selectinload(PurchaseItem.allocations)
            .joinedload(PurchaseAllocation.purchase_request)
            .joinedload(PurchaseRequest.bom_version),
            selectinload(PurchaseOrder.receipts).joinedload(Receipt.confirmer),
            selectinload(PurchaseOrder.receipts)
            .selectinload(Receipt.items)
            .joinedload(ReceiptItem.purchase_item)
            .joinedload(PurchaseItem.part),
            selectinload(PurchaseOrder.receipts)
            .selectinload(Receipt.items)
            .joinedload(ReceiptItem.lot),
            selectinload(PurchaseOrder.receipts)
            .selectinload(Receipt.items)
            .joinedload(ReceiptItem.location),
        )
        .where(PurchaseOrder.id == order_id)
        .execution_options(populate_existing=True)
    )


def order_summary(order: PurchaseOrder, *, item_count: int | None = None) -> PurchaseOrderSummary:
    count = item_count if item_count is not None else len(order.items)
    return PurchaseOrderSummary(
        id=order.id,
        supplier_id=order.supplier_id,
        supplier_name=order.supplier.name,
        order_no=order.order_no,
        state=order.state,
        ordered_at=order.ordered_at,
        closed_at=order.closed_at,
        cancelled_at=order.cancelled_at,
        notes=order.notes,
        item_count=count,
        created_at=order.created_at,
        updated_at=order.updated_at,
    )


def order_item_view(item: PurchaseItem) -> PurchaseOrderItemView:
    part = item.part
    scale = part.quantity_scale
    pending = item.qty_ordered - item.qty_cancelled - item.qty_received
    return PurchaseOrderItemView(
        id=item.id,
        part_id=item.part_id,
        part_internal_code=part.internal_code,
        part_name=part.name,
        part_manufacturer_name=part.manufacturer.name if part.manufacturer else None,
        part_mpn=part.mpn,
        part_package=part.package,
        part_base_unit=part.base_unit,
        part_quantity_scale=scale,
        supplier_part_id=item.supplier_part_id,
        supplier_sku=item.supplier_part.sku if item.supplier_part else None,
        url=item.url,
        qty_ordered=format_scaled(item.qty_ordered, scale),
        qty_received=format_scaled(item.qty_received, scale),
        qty_cancelled=format_scaled(item.qty_cancelled, scale),
        qty_pending=format_scaled(pending, scale),
        sort_order=item.sort_order,
        allocations=[_allocation_view(allocation) for allocation in item.allocations],
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


def receipt_item_view(item: ReceiptItem) -> ReceiptItemView:
    part = item.purchase_item.part
    return ReceiptItemView(
        id=item.id,
        purchase_item_id=item.purchase_item_id,
        part_id=part.id,
        part_internal_code=part.internal_code,
        part_name=part.name,
        disposition=item.disposition,
        quantity=format_scaled(item.quantity, part.quantity_scale),
        unit=part.base_unit,
        reason=item.reason,
        lot_id=item.lot_id,
        lot_code=item.lot.lot_code if item.lot else None,
        location_id=item.location_id,
        location_code=item.location.code if item.location else None,
        location_name=item.location.name if item.location else None,
        created_at=item.created_at,
    )


def receipt_view(receipt: Receipt) -> ReceiptView:
    return ReceiptView(
        id=receipt.id,
        purchase_order_id=receipt.purchase_order_id,
        state=receipt.state,
        confirmed_by=receipt.confirmed_by,
        confirmed_by_username=receipt.confirmer.username if receipt.confirmer else "",
        confirmed_at=receipt.confirmed_at,
        notes=receipt.notes,
        items=[
            receipt_item_view(item)
            for item in sorted(receipt.items, key=lambda row: (row.created_at, row.id))
        ],
        created_at=receipt.created_at,
    )


def order_detail(session: Session, order: PurchaseOrder) -> PurchaseOrderDetail:
    summary = order_summary(order)
    return PurchaseOrderDetail(
        **summary.model_dump(),
        items=[
            order_item_view(item)
            for item in sorted(
                order.items,
                key=lambda row: (row.sort_order, row.created_at, row.id),
            )
        ],
        receipts=[
            receipt_view(receipt)
            for receipt in sorted(order.receipts, key=lambda row: (row.confirmed_at, row.id))
        ],
    )
