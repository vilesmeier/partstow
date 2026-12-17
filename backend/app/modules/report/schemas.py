from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from app.modules.inventory.schemas import MovementView
from app.modules.material.schemas import PartRead


class DashboardView(BaseModel):
    generated_at: datetime
    active_part_count: int
    active_category_count: int
    active_location_count: int
    stock_by_unit: list[dict[str, str]]
    low_stock_items: list[PartRead]
    out_of_stock_items: list[PartRead]
    recent_movements: list[MovementView]
