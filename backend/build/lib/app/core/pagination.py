"""Pagination and controlled sort helpers shared by list endpoints."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import InstrumentedAttribute

from app.core.errors import DomainValidationError

MAX_PAGE_SIZE = 100


@dataclass(frozen=True)
class PageParams:
    page: int = 1
    page_size: int = 20

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


def resolve_sort(
    sort: str | None,
    allowed: dict[str, InstrumentedAttribute[Any]],
    default: str,
) -> tuple[InstrumentedAttribute[Any], bool]:
    """Return (column, descending) for a controlled sort expression like ``-updated_at``."""
    expression = sort or default
    descending = expression.startswith("-")
    field = expression[1:] if descending else expression
    if field not in allowed:
        raise DomainValidationError(
            f"Unsupported sort field {field!r}",
            code="invalid_sort",
            details={"allowed": sorted(allowed)},
        )
    return allowed[field], descending
