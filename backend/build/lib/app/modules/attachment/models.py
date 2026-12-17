from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.modules.auth.models import User


class Attachment(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "attachments"
    __table_args__ = (
        CheckConstraint("kind IN ('file', 'link')", name="ck_attachments_kind"),
        CheckConstraint(
            "(kind = 'file' AND storage_key IS NOT NULL AND url IS NULL) OR "
            "(kind = 'link' AND url IS NOT NULL AND storage_key IS NULL)",
            name="ck_attachments_kind_fields",
        ),
        CheckConstraint("size_bytes IS NULL OR size_bytes >= 0", name="ck_attachments_size"),
    )

    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    url: Mapped[str | None] = mapped_column(String(2048))
    storage_key: Mapped[str | None] = mapped_column(String(128), unique=True)
    filename: Mapped[str | None] = mapped_column(String(255))
    mime: Mapped[str | None] = mapped_column(String(255))
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    sha256: Mapped[str | None] = mapped_column(String(64))
    state: Mapped[str] = mapped_column(String(16), nullable=False, default="available")
    created_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )

    uploader: Mapped["User"] = relationship(lazy="joined")


class PartAttachment(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "part_attachments"
    __table_args__ = (
        UniqueConstraint("part_id", "attachment_id", name="uq_part_attachments_pair"),
        Index("ix_part_attachments_attachment_id", "attachment_id"),
    )

    part_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("parts.id", ondelete="CASCADE"), nullable=False
    )
    attachment_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("attachments.id", ondelete="CASCADE"), nullable=False
    )
    doc_type: Mapped[str | None] = mapped_column(String(64))
    note: Mapped[str | None] = mapped_column(String(2000))

    attachment: Mapped[Attachment] = relationship(lazy="joined")
