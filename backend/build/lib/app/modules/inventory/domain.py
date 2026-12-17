"""Pure inventory rules shared by query and API layers."""

from __future__ import annotations


def stock_status(available: int, min_stock: int | None) -> str:
    """Classify stock using normal available quantity only.

    ``out_of_stock`` means zero available; ``low_stock`` means a configured
    minimum exists and available stock is below it while still positive.
    """
    if available <= 0:
        return "out_of_stock"
    if min_stock is not None and available < min_stock:
        return "low_stock"
    return "in_stock"
