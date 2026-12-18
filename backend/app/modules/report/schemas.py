from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from app.modules.inventory.schemas import MovementView
from app.modules.material.schemas import PartRead
from app.modules.purchase.schemas import PurchaseOrderSummary


class DashboardView(BaseModel):
    generated_at: datetime
    active_part_count: int
    active_category_count: int
    active_location_count: int
    active_project_count: int
    stock_by_unit: list[dict[str, str]]
    in_transit_by_unit: list[dict[str, str]]
    pending_bom_item_count: int
    open_purchase_request_count: int
    awaiting_receipt_order_count: int
    awaiting_receipt_orders: list[PurchaseOrderSummary]
    low_stock_items: list[PartRead]
    out_of_stock_items: list[PartRead]
    recent_movements: list[MovementView]
