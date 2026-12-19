from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, CheckConstraint, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.core.types import UTCDateTime


class ImportJob(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "import_jobs"
    __table_args__ = (
        CheckConstraint(
            "type IN ('parts', 'opening_stock', 'bom')",
            name="ck_import_jobs_type",
        ),
        CheckConstraint(
            "status IN ('previewed', 'committed', 'failed')", name="ck_import_jobs_status"
        ),
        Index("ix_import_jobs_source_hash_type", "source_hash", "type"),
        Index("ix_import_jobs_actor_id", "actor_id"),
    )

    type: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="previewed")
    source_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    policy_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    result_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    actor_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    committed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class ImportTemplate(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "import_templates"
    __table_args__ = (
        UniqueConstraint("import_type", "name", name="uq_import_templates_type_name"),
        Index("ix_import_templates_import_type", "import_type"),
    )

    import_type: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500))
    mapping_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL")
    )
