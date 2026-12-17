from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.modules.material.models import Part


class Category(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "categories"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'disabled')", name="ck_categories_status"),
        Index("ix_categories_parent_sort", "parent_id", "sort_order"),
    )

    parent_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("categories.id", ondelete="RESTRICT")
    )
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    sort_order: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)

    parent: Mapped["Category | None"] = relationship(
        remote_side="Category.id", back_populates="children"
    )
    children: Mapped[list["Category"]] = relationship(back_populates="parent")
    definitions: Mapped[list["ParameterDefinition"]] = relationship(
        back_populates="category", cascade="all, delete-orphan"
    )


class ParameterDefinition(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "parameter_definitions"
    __table_args__ = (
        UniqueConstraint("category_id", "key", name="uq_parameter_definitions_category_key"),
        CheckConstraint(
            "data_type IN ('text', 'number', 'boolean', 'enum')",
            name="ck_parameter_definitions_data_type",
        ),
        CheckConstraint(
            "scale IS NULL OR (scale >= 0 AND scale <= 9)",
            name="ck_parameter_definitions_scale",
        ),
        CheckConstraint(
            "min_value IS NULL OR max_value IS NULL OR min_value <= max_value",
            name="ck_parameter_definitions_range",
        ),
        CheckConstraint(
            "data_type != 'number' OR scale IS NOT NULL",
            name="ck_parameter_definitions_number_scale",
        ),
        Index("ix_parameter_definitions_key", "key"),
    )

    category_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False
    )
    key: Mapped[str] = mapped_column(String(64), nullable=False)
    label: Mapped[str] = mapped_column(String(128), nullable=False)
    data_type: Mapped[str] = mapped_column(String(16), nullable=False)
    unit_family: Mapped[str | None] = mapped_column(String(32))
    base_unit: Mapped[str | None] = mapped_column(String(32))
    scale: Mapped[int | None] = mapped_column(SmallInteger)
    required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    min_value: Mapped[int | None] = mapped_column(BigInteger)
    max_value: Mapped[int | None] = mapped_column(BigInteger)
    options_json: Mapped[list[str] | None] = mapped_column(JSON)
    description: Mapped[str | None] = mapped_column(String(1000))
    sort_order: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)

    category: Mapped[Category] = relationship(back_populates="definitions")


class ParameterValue(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "parameter_values"
    __table_args__ = (
        UniqueConstraint("part_id", "definition_id", name="uq_parameter_values_part_definition"),
        Index("ix_parameter_values_definition_number", "definition_id", "value_number"),
    )

    part_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("parts.id", ondelete="CASCADE"), nullable=False
    )
    definition_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("parameter_definitions.id", ondelete="RESTRICT"), nullable=False
    )
    value_text: Mapped[str | None] = mapped_column(Text)
    value_number: Mapped[int | None] = mapped_column(BigInteger)
    value_bool: Mapped[bool | None] = mapped_column(Boolean)
    value_option: Mapped[str | None] = mapped_column(String(255))

    part: Mapped["Part"] = relationship(back_populates="parameter_values")
    definition: Mapped[ParameterDefinition] = relationship()

    def typed_value(self) -> Any:
        data_type = self.definition.data_type
        if data_type == "text":
            return self.value_text
        if data_type == "number":
            return self.value_number
        if data_type == "boolean":
            return self.value_bool
        if data_type == "enum":
            return self.value_option
        return None
