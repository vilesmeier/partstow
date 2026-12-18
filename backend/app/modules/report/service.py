from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from app.core.db import Database
from app.core.pagination import PageParams
from app.models import (
    Bom,
    BomItem,
    BomVersion,
    Category,
    Location,
    Part,
    Project,
    PurchaseRequest,
)
from app.modules.inventory.service import InventoryService
from app.modules.material.part_service import PartService
from app.modules.project.shortage import bom_item_pending_reason
from app.modules.purchase.availability import in_transit_by_unit
from app.modules.purchase.service import PurchaseService
from app.modules.report.schemas import DashboardView


class DashboardService:
    def __init__(self, db: Database) -> None:
        self.db = db

    def dashboard(self) -> DashboardView:
        with self.db.session() as session:
            active_part_count = (
                session.scalar(
                    select(func.count()).select_from(Part).where(Part.status == "active")
                )
                or 0
            )
            active_category_count = (
                session.scalar(
                    select(func.count()).select_from(Category).where(Category.status == "active")
                )
                or 0
            )
            active_location_count = (
                session.scalar(
                    select(func.count()).select_from(Location).where(Location.status == "active")
                )
                or 0
            )
            active_project_count = (
                session.scalar(
                    select(func.count()).select_from(Project).where(Project.status == "active")
                )
                or 0
            )
            open_purchase_request_count = (
                session.scalar(
                    select(func.count())
                    .select_from(PurchaseRequest)
                    .where(PurchaseRequest.state == "open")
                )
                or 0
            )
            bom_items = list(
                session.scalars(
                    select(BomItem)
                    .join(BomVersion, BomVersion.id == BomItem.bom_version_id)
                    .join(Bom, Bom.id == BomVersion.bom_id)
                    .join(Project, Project.id == Bom.project_id)
                    .options(joinedload(BomItem.part))
                    .where(
                        Project.status == "active",
                        BomVersion.state.in_(("draft", "released")),
                    )
                ).all()
            )
            pending_bom_item_count = sum(
                1 for item in bom_items if bom_item_pending_reason(item) is not None
            )
            transit_by_unit = in_transit_by_unit(session)
        part_service = PartService(self.db)
        inventory_service = InventoryService(self.db)
        low_stock = part_service.list_parts(
            page=PageParams(page=1, page_size=10),
            status="active",
            stock_status_filter="low_stock",
            sort="name",
        )
        out_of_stock = part_service.list_parts(
            page=PageParams(page=1, page_size=10),
            status="active",
            stock_status_filter="out_of_stock",
            sort="name",
        )
        recent = inventory_service.list_movements(page=PageParams(page=1, page_size=10))
        awaiting_count, awaiting_orders = PurchaseService(self.db).awaiting_receipt_orders(limit=10)
        return DashboardView(
            generated_at=datetime.now(UTC),
            active_part_count=active_part_count,
            active_category_count=active_category_count,
            active_location_count=active_location_count,
            active_project_count=active_project_count,
            stock_by_unit=inventory_service.inventory_by_unit(),
            in_transit_by_unit=transit_by_unit,
            pending_bom_item_count=pending_bom_item_count,
            open_purchase_request_count=open_purchase_request_count,
            awaiting_receipt_order_count=awaiting_count,
            awaiting_receipt_orders=awaiting_orders,
            low_stock_items=low_stock.items,
            out_of_stock_items=out_of_stock.items,
            recent_movements=recent.items,
        )
