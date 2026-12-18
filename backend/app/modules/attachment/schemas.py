from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class AttachmentView(BaseModel):
    id: str
    part_id: str
    kind: str
    title: str
    url: str | None
    filename: str | None
    mime: str | None
    size_bytes: int | None
    sha256: str | None
    state: str
    previewable: bool
    doc_type: str | None
    note: str | None
    created_by: str
    created_by_username: str | None
    created_at: datetime
    updated_at: datetime
