"""Persistent provenance records for applied external material data."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.core.types import UTCDateTime


class ExternalDataRecord(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """One confirmed application of external candidate data to a part.

    Only source metadata and the names of the applied fields are stored. Raw
    provider payloads are not persisted, which respects provider data-retention
    constraints while keeping provenance auditable.
    """

    __tablename__ = "external_data_records"
    __table_args__ = (
        Index("ix_external_data_records_part_id", "part_id"),
        Index("ix_external_data_records_provider_external_id", "provider", "external_id"),
    )

    part_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("parts.id", ondelete="RESTRICT"), nullable=False
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    external_id: Mapped[str] = mapped_column(String(200), nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(2048))
    queried_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    applied_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    applied_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL")
    )
    action: Mapped[str] = mapped_column(String(16), nullable=False, default="update")
    applied_fields_json: Mapped[list[str]] = mapped_column(JSON, nullable=False)
