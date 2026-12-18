from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.core.types import UTCDateTime

if TYPE_CHECKING:
    from app.modules.auth.models import User
    from app.modules.inventory.models import Location, StockLot
    from app.modules.material.models import Part, Supplier, SupplierPart
    from app.modules.project.models import BomVersion, Project


class PurchaseRequest(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "purchase_requests"
    __table_args__ = (
        CheckConstraint(
            "source_type IN ('manual', 'shortage', 'low_stock')",
            name="ck_purchase_requests_source_type",
        ),
        CheckConstraint(
            "state IN ('open', 'confirmed', 'cancelled')",
            name="ck_purchase_requests_state",
        ),
        CheckConstraint("requested_qty > 0", name="ck_purchase_requests_requested_qty"),
        CheckConstraint("source_demand_qty > 0", name="ck_purchase_requests_source_demand_qty"),
        CheckConstraint(
            "planned_quantity IS NULL OR planned_quantity > 0",
            name="ck_purchase_requests_planned_quantity",
        ),
        CheckConstraint(
            "basis IS NULL OR basis IN ('realtime', 'projected')",
            name="ck_purchase_requests_basis",
        ),
        Index("ix_purchase_requests_part_id", "part_id"),
        Index("ix_purchase_requests_state", "state"),
        Index("ix_purchase_requests_project_id", "project_id"),
        Index("ix_purchase_requests_bom_version_id", "bom_version_id"),
    )

    part_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("parts.id", ondelete="RESTRICT"), nullable=False
    )
    project_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="RESTRICT")
    )
    bom_version_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("bom_versions.id", ondelete="RESTRICT")
    )
    source_type: Mapped[str] = mapped_column(String(16), nullable=False)
    source_demand_qty: Mapped[int] = mapped_column(BigInteger, nullable=False)
    requested_qty: Mapped[int] = mapped_column(BigInteger, nullable=False)
    planned_quantity: Mapped[int | None] = mapped_column(Integer)
    basis: Mapped[str | None] = mapped_column(String(16))
    state: Mapped[str] = mapped_column(String(16), nullable=False, default="open")
    dedupe_key: Mapped[str | None] = mapped_column(String(255), unique=True)
    source_ref: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    notes: Mapped[str | None] = mapped_column(Text)
    confirmed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    cancelled_at: Mapped[datetime | None] = mapped_column(UTCDateTime())

    part: Mapped["Part"] = relationship(lazy="joined")
    project: Mapped["Project | None"] = relationship(lazy="joined")
    bom_version: Mapped["BomVersion | None"] = relationship(lazy="joined")
    allocations: Mapped[list["PurchaseAllocation"]] = relationship(
        back_populates="purchase_request",
    )


class PurchaseOrder(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "purchase_orders"
    __table_args__ = (
        CheckConstraint(
            "state IN ('draft', 'ordered', 'partially_received', 'received', "
            "'cancelled', 'closed_partial')",
            name="ck_purchase_orders_state",
        ),
        UniqueConstraint("supplier_id", "order_no", name="uq_purchase_orders_supplier_order_no"),
        Index("ix_purchase_orders_supplier_id", "supplier_id"),
        Index("ix_purchase_orders_state", "state"),
        Index("ix_purchase_orders_ordered_at", "ordered_at"),
    )

    supplier_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False
    )
    order_no: Mapped[str | None] = mapped_column(String(128))
    state: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")
    ordered_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    cancelled_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    notes: Mapped[str | None] = mapped_column(Text)

    supplier: Mapped["Supplier"] = relationship(lazy="joined")
    items: Mapped[list["PurchaseItem"]] = relationship(
        back_populates="order",
        cascade="all, delete-orphan",
        order_by="PurchaseItem.sort_order, PurchaseItem.created_at",
    )
    receipts: Mapped[list["Receipt"]] = relationship(
        back_populates="order",
        order_by="Receipt.confirmed_at",
    )


class PurchaseItem(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "purchase_items"
    __table_args__ = (
        CheckConstraint("qty_ordered > 0", name="ck_purchase_items_qty_ordered"),
        CheckConstraint("qty_cancelled >= 0", name="ck_purchase_items_qty_cancelled"),
        CheckConstraint("qty_received >= 0", name="ck_purchase_items_qty_received"),
        CheckConstraint(
            "qty_cancelled + qty_received <= qty_ordered",
            name="ck_purchase_items_progress",
        ),
        Index("ix_purchase_items_order_id", "purchase_order_id"),
        Index("ix_purchase_items_part_id", "part_id"),
        Index("ix_purchase_items_supplier_part_id", "supplier_part_id"),
    )

    purchase_order_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("purchase_orders.id", ondelete="RESTRICT"), nullable=False
    )
    part_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("parts.id", ondelete="RESTRICT"), nullable=False
    )
    supplier_part_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("supplier_parts.id", ondelete="RESTRICT")
    )
    url: Mapped[str | None] = mapped_column(String(2048))
    qty_ordered: Mapped[int] = mapped_column(BigInteger, nullable=False)
    qty_cancelled: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    qty_received: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    order: Mapped[PurchaseOrder] = relationship(back_populates="items")
    part: Mapped["Part"] = relationship(lazy="joined")
    supplier_part: Mapped["SupplierPart | None"] = relationship(lazy="joined")
    allocations: Mapped[list["PurchaseAllocation"]] = relationship(
        back_populates="purchase_item",
        cascade="all, delete-orphan",
        lazy="selectin",
    )


class PurchaseAllocation(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "purchase_allocations"
    __table_args__ = (
        UniqueConstraint(
            "purchase_item_id",
            "purchase_request_id",
            name="uq_purchase_allocations_item_request",
        ),
        CheckConstraint("allocated_qty > 0", name="ck_purchase_allocations_qty"),
        Index("ix_purchase_allocations_request_id", "purchase_request_id"),
    )

    purchase_item_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("purchase_items.id", ondelete="RESTRICT"), nullable=False
    )
    purchase_request_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("purchase_requests.id", ondelete="RESTRICT"), nullable=False
    )
    allocated_qty: Mapped[int] = mapped_column(BigInteger, nullable=False)

    purchase_item: Mapped[PurchaseItem] = relationship(back_populates="allocations")
    purchase_request: Mapped[PurchaseRequest] = relationship(back_populates="allocations")


class Receipt(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "receipts"
    __table_args__ = (
        CheckConstraint("state = 'confirmed'", name="ck_receipts_state"),
        Index("ix_receipts_order_id", "purchase_order_id"),
        Index("ix_receipts_confirmed_at", "confirmed_at"),
    )

    purchase_order_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("purchase_orders.id", ondelete="RESTRICT"), nullable=False
    )
    state: Mapped[str] = mapped_column(String(16), nullable=False, default="confirmed")
    confirmed_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    confirmed_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)

    order: Mapped[PurchaseOrder] = relationship(back_populates="receipts")
    confirmer: Mapped["User"] = relationship(lazy="joined")
    items: Mapped[list["ReceiptItem"]] = relationship(
        back_populates="receipt",
        cascade="all, delete-orphan",
        order_by="ReceiptItem.created_at",
    )


class ReceiptItem(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "receipt_items"
    __table_args__ = (
        CheckConstraint(
            "disposition IN ('qualified', 'quarantine', 'rejected')",
            name="ck_receipt_items_disposition",
        ),
        CheckConstraint("quantity > 0", name="ck_receipt_items_quantity"),
        CheckConstraint(
            "(disposition = 'rejected' AND lot_id IS NULL AND location_id IS NULL) OR "
            "(disposition IN ('qualified', 'quarantine') AND lot_id IS NOT NULL "
            "AND location_id IS NOT NULL)",
            name="ck_receipt_items_location",
        ),
        Index("ix_receipt_items_receipt_id", "receipt_id"),
        Index("ix_receipt_items_purchase_item_id", "purchase_item_id"),
    )

    receipt_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("receipts.id", ondelete="RESTRICT"), nullable=False
    )
    purchase_item_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("purchase_items.id", ondelete="RESTRICT"), nullable=False
    )
    disposition: Mapped[str] = mapped_column(String(16), nullable=False)
    quantity: Mapped[int] = mapped_column(BigInteger, nullable=False)
    reason: Mapped[str | None] = mapped_column(String(500))
    lot_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("stock_lots.id", ondelete="RESTRICT")
    )
    location_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("locations.id", ondelete="RESTRICT")
    )

    receipt: Mapped[Receipt] = relationship(back_populates="items")
    purchase_item: Mapped[PurchaseItem] = relationship(lazy="joined")
    lot: Mapped["StockLot | None"] = relationship(lazy="joined")
    location: Mapped["Location | None"] = relationship(lazy="joined")
