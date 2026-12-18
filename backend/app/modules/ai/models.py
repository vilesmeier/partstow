"""AI task and structured extraction candidate models."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.core.types import UTCDateTime


class AiJob(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "ai_jobs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'failed')",
            name="ck_ai_jobs_status",
        ),
        Index("ix_ai_jobs_status_created", "status", "created_at"),
        Index("ix_ai_jobs_actor_created", "actor_id", "created_at"),
        Index("ix_ai_jobs_kind_created", "kind", "created_at"),
    )

    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued")
    provider: Mapped[str] = mapped_column(String(32), nullable=False, default="openai_compatible")
    model: Mapped[str | None] = mapped_column(String(160))
    task: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL")
    )
    part_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("parts.id", ondelete="SET NULL")
    )
    attachment_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("attachments.id", ondelete="SET NULL")
    )
    request_id: Mapped[str | None] = mapped_column(String(64))
    input_json: Mapped[dict | None] = mapped_column(JSON)
    result_json: Mapped[dict | None] = mapped_column(JSON)
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)
    usage_json: Mapped[dict | None] = mapped_column(JSON)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class AiExtractionCandidate(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "ai_extraction_candidates"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'applied')",
            name="ck_ai_extraction_candidates_status",
        ),
        CheckConstraint(
            "value_kind IN ('single', 'min', 'typ', 'max')",
            name="ck_ai_extraction_candidates_value_kind",
        ),
        Index("ix_ai_extraction_candidates_job_id", "job_id"),
        Index("ix_ai_extraction_candidates_part_status", "part_id", "status"),
    )

    job_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("ai_jobs.id", ondelete="CASCADE"), nullable=False
    )
    part_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("parts.id", ondelete="CASCADE"), nullable=False
    )
    attachment_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("attachments.id", ondelete="SET NULL")
    )
    parameter_definition_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("parameter_definitions.id", ondelete="SET NULL")
    )
    parameter_key: Mapped[str] = mapped_column(String(64), nullable=False)
    parameter_label: Mapped[str] = mapped_column(String(200), nullable=False)
    raw_value: Mapped[str | None] = mapped_column(Text)
    min_value: Mapped[str | None] = mapped_column(String(100))
    typ_value: Mapped[str | None] = mapped_column(String(100))
    max_value: Mapped[str | None] = mapped_column(String(100))
    raw_unit: Mapped[str | None] = mapped_column(String(64))
    normalized_value: Mapped[str | None] = mapped_column(String(100))
    normalized_unit: Mapped[str | None] = mapped_column(String(32))
    value_kind: Mapped[str] = mapped_column(String(16), nullable=False, default="single")
    conditions: Mapped[str | None] = mapped_column(String(500))
    qualification: Mapped[str | None] = mapped_column(String(32))
    device_variant: Mapped[str | None] = mapped_column(String(200))
    variant_conflict: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    page: Mapped[int | None] = mapped_column(Integer)
    evidence: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    review_note: Mapped[str | None] = mapped_column(Text)
    reviewed_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL")
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    applied_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
