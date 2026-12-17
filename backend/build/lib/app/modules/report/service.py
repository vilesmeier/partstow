from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import func, select

from app.core.db import Database
from app.core.pagination import PageParams
from app.models import Category, Location, Part
from app.modules.inventory.service import InventoryService
from app.modules.material.part_service import PartService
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
        return DashboardView(
            generated_at=datetime.now(UTC),
            active_part_count=active_part_count,
            active_category_count=active_category_count,
            active_location_count=active_location_count,
            stock_by_unit=inventory_service.inventory_by_unit(),
            low_stock_items=low_stock.items,
            out_of_stock_items=out_of_stock.items,
            recent_movements=recent.items,
        )
