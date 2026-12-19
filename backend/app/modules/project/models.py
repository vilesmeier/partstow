from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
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
from app.core.types import UTCDateTime

if TYPE_CHECKING:
    from app.modules.auth.models import User
    from app.modules.material.models import Part


class Project(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "projects"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'archived')", name="ck_projects_status"),
        Index("ix_projects_owner_id", "owner_id"),
        Index("ix_projects_status", "status"),
    )

    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    owner_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL")
    )
    external_url: Mapped[str | None] = mapped_column(String(2048))
    code_url: Mapped[str | None] = mapped_column(String(2048))
    eda_url: Mapped[str | None] = mapped_column(String(2048))

    owner: Mapped["User | None"] = relationship(lazy="joined")
    boms: Mapped[list["Bom"]] = relationship(back_populates="project")


class Bom(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "boms"
    __table_args__ = (
        UniqueConstraint("project_id", "code", name="uq_boms_project_code"),
        CheckConstraint(
            "bom_type IN ('pcb', 'board', 'module', 'system', 'generic')",
            name="ck_boms_type",
        ),
        CheckConstraint("status IN ('active', 'archived')", name="ck_boms_status"),
        Index("ix_boms_project_id", "project_id"),
        Index("ix_boms_maintainer_id", "maintainer_id"),
        Index("ix_boms_status", "status"),
    )

    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False
    )
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    bom_type: Mapped[str] = mapped_column(String(32), nullable=False, default="generic")
    design_revision: Mapped[str | None] = mapped_column(String(64))
    pcb_revision: Mapped[str | None] = mapped_column(String(64))
    git_url: Mapped[str | None] = mapped_column(String(2048))
    eda_url: Mapped[str | None] = mapped_column(String(2048))
    doc_url: Mapped[str | None] = mapped_column(String(2048))
    maintainer_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")

    project: Mapped[Project] = relationship(back_populates="boms")
    versions: Mapped[list["BomVersion"]] = relationship(
        back_populates="bom",
        order_by="BomVersion.created_at",
    )


class BomVersion(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "bom_versions"
    __table_args__ = (
        UniqueConstraint("bom_id", "version", name="uq_bom_versions_bom_version"),
        CheckConstraint(
            "state IN ('draft', 'released', 'archived')",
            name="ck_bom_versions_state",
        ),
        CheckConstraint("revision >= 1", name="ck_bom_versions_revision"),
        Index("ix_bom_versions_bom_state", "bom_id", "state"),
        Index("ix_bom_versions_previous_version_id", "previous_version_id"),
    )

    bom_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("boms.id", ondelete="RESTRICT"), nullable=False
    )
    version: Mapped[str] = mapped_column(String(32), nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    created_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    released_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL")
    )
    released_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    archived_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    note: Mapped[str | None] = mapped_column(String(1000))
    previous_version_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("bom_versions.id", ondelete="SET NULL")
    )
    design_revision: Mapped[str | None] = mapped_column(String(64))
    doc_url: Mapped[str | None] = mapped_column(String(2048))
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    bom: Mapped[Bom] = relationship(back_populates="versions", lazy="joined")
    creator: Mapped["User"] = relationship(foreign_keys=[created_by], lazy="joined")
    releaser: Mapped["User | None"] = relationship(foreign_keys=[released_by])
    items: Mapped[list["BomItem"]] = relationship(
        back_populates="version",
        cascade="all, delete-orphan",
        order_by="BomItem.sort_order, BomItem.created_at",
        foreign_keys="BomItem.bom_version_id",
    )


class BomItem(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "bom_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_bom_items_quantity"),
        CheckConstraint(
            "quantity_scale >= 0 AND quantity_scale <= 9",
            name="ck_bom_items_quantity_scale",
        ),
        CheckConstraint(
            "part_id IS NULL OR child_bom_version_id IS NULL",
            name="ck_bom_items_part_or_child",
        ),
        CheckConstraint("line_no IS NULL OR line_no >= 0", name="ck_bom_items_line_no"),
        Index("ix_bom_items_version_id", "bom_version_id"),
        Index("ix_bom_items_part_id", "part_id"),
        Index("ix_bom_items_child_bom_version_id", "child_bom_version_id"),
        Index("ix_bom_items_origin_item_id", "origin_item_id"),
    )

    bom_version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("bom_versions.id", ondelete="CASCADE"), nullable=False
    )
    part_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("parts.id", ondelete="RESTRICT")
    )
    designators: Mapped[str | None] = mapped_column(String(1000))
    quantity: Mapped[int] = mapped_column(BigInteger, nullable=False)
    quantity_scale: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    unit: Mapped[str] = mapped_column(String(32), nullable=False)
    raw_internal_code: Mapped[str | None] = mapped_column(String(64))
    raw_manufacturer: Mapped[str | None] = mapped_column(String(160))
    raw_mpn: Mapped[str | None] = mapped_column(String(200))
    raw_name: Mapped[str | None] = mapped_column(String(500))
    raw_package: Mapped[str | None] = mapped_column(String(200))
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    dnp: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    note: Mapped[str | None] = mapped_column(String(2000))
    raw_description: Mapped[str | None] = mapped_column(String(1000))
    source: Mapped[str | None] = mapped_column(String(64))
    line_no: Mapped[int | None] = mapped_column(Integer)
    origin_item_id: Mapped[str | None] = mapped_column(String(36))
    raw_supplier: Mapped[str | None] = mapped_column(String(160))
    raw_supplier_sku: Mapped[str | None] = mapped_column(String(200))
    child_bom_version_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("bom_versions.id", ondelete="RESTRICT")
    )
    snapshot_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    child_snapshot_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)

    version: Mapped[BomVersion] = relationship(
        back_populates="items",
        foreign_keys=[bom_version_id],
    )
    part: Mapped["Part | None"] = relationship(lazy="joined")
