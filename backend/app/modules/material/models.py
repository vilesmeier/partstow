from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.core.types import UTCDateTime

if TYPE_CHECKING:
    from app.modules.category.models import Category, ParameterValue

part_tags = Table(
    "part_tags",
    Base.metadata,
    Column("part_id", String(36), ForeignKey("parts.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", String(36), ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
)


class Manufacturer(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "manufacturers"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'disabled')", name="ck_manufacturers_status"),
    )

    name: Mapped[str] = mapped_column(String(160), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    website: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")


class Supplier(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "suppliers"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'disabled')", name="ck_suppliers_status"),
    )

    name: Mapped[str] = mapped_column(String(160), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    website: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")


class Tag(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "tags"

    name: Mapped[str] = mapped_column(String(64), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)


class Part(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "parts"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'inactive', 'archived')", name="ck_parts_status"),
        CheckConstraint(
            "quantity_scale >= 0 AND quantity_scale <= 9", name="ck_parts_quantity_scale"
        ),
        CheckConstraint("min_stock IS NULL OR min_stock >= 0", name="ck_parts_min_stock"),
        CheckConstraint("revision >= 1", name="ck_parts_revision"),
        Index("ix_parts_manufacturer_mpn", "manufacturer_id", "mpn_normalized"),
        Index("ix_parts_category_id", "category_id"),
        Index("ix_parts_mpn_normalized", "mpn_normalized"),
        Index("ix_parts_status", "status"),
    )

    internal_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    category_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False
    )
    manufacturer_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("manufacturers.id", ondelete="RESTRICT")
    )
    mpn: Mapped[str | None] = mapped_column(String(200))
    mpn_normalized: Mapped[str | None] = mapped_column(String(200))
    package: Mapped[str | None] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text)
    base_unit: Mapped[str] = mapped_column(String(32), nullable=False)
    quantity_scale: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    min_stock: Mapped[int | None] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    revision: Mapped[int] = mapped_column(nullable=False, default=1)

    category: Mapped["Category"] = relationship()
    manufacturer: Mapped[Manufacturer | None] = relationship()
    tags: Mapped[list[Tag]] = relationship(secondary=part_tags, lazy="selectin")
    parameter_values: Mapped[list["ParameterValue"]] = relationship(
        back_populates="part", cascade="all, delete-orphan", lazy="selectin"
    )
    supplier_parts: Mapped[list["SupplierPart"]] = relationship(
        back_populates="part", cascade="all, delete-orphan", lazy="selectin"
    )


class SupplierPart(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "supplier_parts"
    __table_args__ = (
        UniqueConstraint("supplier_id", "sku", name="uq_supplier_parts_supplier_sku"),
        Index("ix_supplier_parts_part_id", "part_id"),
    )

    part_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("parts.id", ondelete="RESTRICT"), nullable=False
    )
    supplier_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False
    )
    sku: Mapped[str] = mapped_column(String(128), nullable=False)
    url: Mapped[str | None] = mapped_column(String(2048))
    observed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())

    part: Mapped[Part] = relationship(back_populates="supplier_parts")
    supplier: Mapped[Supplier] = relationship(lazy="joined")


class AlternativePart(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "alternative_parts"
    __table_args__ = (
        UniqueConstraint(
            "part_id",
            "alternative_part_id",
            name="uq_alternative_parts_pair",
        ),
        CheckConstraint(
            "part_id <> alternative_part_id",
            name="ck_alternative_parts_not_self",
        ),
        Index("ix_alternative_parts_part_id", "part_id"),
        Index("ix_alternative_parts_alternative_part_id", "alternative_part_id"),
    )

    part_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("parts.id", ondelete="RESTRICT"), nullable=False
    )
    alternative_part_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("parts.id", ondelete="RESTRICT"), nullable=False
    )
    note: Mapped[str | None] = mapped_column(String(2000))

    part: Mapped[Part] = relationship(foreign_keys=[part_id])
    alternative: Mapped[Part] = relationship(foreign_keys=[alternative_part_id])
