from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.core.types import UTCDateTime, utcnow

if TYPE_CHECKING:
    from app.modules.auth.models import User
    from app.modules.material.models import Part
    from app.modules.project.models import BomVersion, Project

MOVEMENT_TYPES = (
    "receive",
    "issue",
    "transfer_out",
    "transfer_in",
    "adjustment",
    "reversal",
)


class Location(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "locations"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'disabled')", name="ck_locations_status"),
        CheckConstraint(
            "availability IN ('normal', 'quarantine')",
            name="ck_locations_availability",
        ),
        Index("ix_locations_parent_sort", "parent_id", "sort_order"),
    )

    parent_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("locations.id", ondelete="RESTRICT")
    )
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    availability: Mapped[str] = mapped_column(String(16), nullable=False, default="normal")
    sort_order: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)

    parent: Mapped["Location | None"] = relationship(
        remote_side="Location.id", back_populates="children"
    )
    children: Mapped[list["Location"]] = relationship(back_populates="parent")


class StockLot(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "stock_lots"
    __table_args__ = (
        UniqueConstraint("part_id", "lot_code", name="uq_stock_lots_part_lot_code"),
        CheckConstraint("status IN ('active', 'archived')", name="ck_stock_lots_status"),
        Index("ix_stock_lots_part_id", "part_id"),
    )

    part_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("parts.id", ondelete="RESTRICT"), nullable=False
    )
    lot_code: Mapped[str] = mapped_column(String(128), nullable=False)
    external_lot: Mapped[str | None] = mapped_column(String(128))
    source: Mapped[str | None] = mapped_column(String(200))
    received_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    mfg_date: Mapped[date | None] = mapped_column(Date)
    expiry_date: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")

    part: Mapped["Part"] = relationship(lazy="joined")


class StockItem(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "stock_items"
    __table_args__ = (
        UniqueConstraint("lot_id", "location_id", name="uq_stock_items_lot_location"),
        CheckConstraint("quantity >= 0", name="ck_stock_items_quantity"),
        CheckConstraint("revision >= 1", name="ck_stock_items_revision"),
        Index("ix_stock_items_location_id", "location_id"),
    )

    lot_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("stock_lots.id", ondelete="RESTRICT"), nullable=False
    )
    location_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("locations.id", ondelete="RESTRICT"), nullable=False
    )
    quantity: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    lot: Mapped[StockLot] = relationship(lazy="joined")
    location: Mapped[Location] = relationship(lazy="joined")


class StockMovement(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "stock_movements"
    __table_args__ = (
        CheckConstraint("before_qty + delta_qty = after_qty", name="ck_stock_movements_balance"),
        CheckConstraint("delta_qty <> 0", name="ck_stock_movements_nonzero"),
        CheckConstraint(
            "type IN ('receive', 'issue', 'transfer_out', 'transfer_in', 'adjustment', 'reversal')",
            name="ck_stock_movements_type",
        ),
        UniqueConstraint(
            "import_job_id",
            "import_row_number",
            name="uq_stock_movements_import_row",
        ),
        Index("ix_stock_movements_stock_item_occurred", "stock_item_id", "occurred_at"),
        Index("ix_stock_movements_occurred_at", "occurred_at"),
        Index("ix_stock_movements_group_id", "group_id"),
        Index("ix_stock_movements_actor_id", "actor_id"),
        Index("ix_stock_movements_reversal_of_id", "reversal_of_id"),
        Index("ix_stock_movements_project_id", "project_id"),
        Index("ix_stock_movements_receipt_item_id", "receipt_item_id"),
    )

    stock_item_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("stock_items.id", ondelete="RESTRICT"), nullable=False
    )
    type: Mapped[str] = mapped_column(String(32), nullable=False)
    delta_qty: Mapped[int] = mapped_column(BigInteger, nullable=False)
    before_qty: Mapped[int] = mapped_column(BigInteger, nullable=False)
    after_qty: Mapped[int] = mapped_column(BigInteger, nullable=False)
    group_id: Mapped[str] = mapped_column(String(36), nullable=False)
    reversal_of_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("stock_movements.id", ondelete="RESTRICT"),
        unique=True,
    )
    actor_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL")
    )
    reason: Mapped[str | None] = mapped_column(String(500))
    occurred_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    import_job_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("import_jobs.id", ondelete="SET NULL")
    )
    import_row_number: Mapped[int | None] = mapped_column(Integer)
    project_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="RESTRICT")
    )
    bom_version_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("bom_versions.id", ondelete="RESTRICT")
    )
    receipt_item_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("receipt_items.id", ondelete="RESTRICT")
    )

    stock_item: Mapped[StockItem] = relationship(lazy="joined")
    actor: Mapped["User | None"] = relationship(lazy="joined")
    project: Mapped["Project | None"] = relationship(lazy="joined")
    bom_version: Mapped["BomVersion | None"] = relationship(lazy="joined")

    @property
    def part(self) -> "Part":
        return self.stock_item.lot.part

    @property
    def location(self) -> Location:
        return self.stock_item.location
