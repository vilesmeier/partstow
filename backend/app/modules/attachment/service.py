"""Authorized local file and external link attachments."""

from __future__ import annotations

import hashlib
import logging
import mimetypes
import os
import tempfile
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import UploadFile
from sqlalchemy import func, select

from app.core.config import Settings
from app.core.context import ServiceContext
from app.core.db import Database
from app.core.errors import (
    ConflictError,
    DomainValidationError,
    NotFoundError,
    PayloadTooLargeError,
    UnsupportedMediaTypeError,
)
from app.models import Attachment, Part, PartAttachment, User
from app.modules.attachment.schemas import AttachmentView
from app.modules.audit.service import record_audit

logger = logging.getLogger("partstow.attachments")


def _detect_preview_mime(path: Path) -> str | None:
    try:
        with path.open("rb") as handle:
            header = handle.read(32)
    except OSError:
        return None
    if header.startswith(b"%PDF-"):
        return "application/pdf"
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if header.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if header[:6] in {b"GIF87a", b"GIF89a"}:
        return "image/gif"
    if header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        return "image/webp"
    if header.startswith(b"BM"):
        return "image/bmp"
    return None


def _clean_text(value: str | None, field: str, max_length: int) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > max_length:
        raise DomainValidationError(f"{field} must be at most {max_length} characters")
    return cleaned


def _clean_url(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise DomainValidationError("url must not be empty", code="invalid_url")
    if len(cleaned) > 2048:
        raise DomainValidationError("url must be at most 2048 characters", code="invalid_url")
    parsed = urlsplit(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise DomainValidationError("url must be an absolute http(s) URL", code="invalid_url")
    if parsed.username or parsed.password:
        raise DomainValidationError("url must not contain credentials", code="invalid_url")
    return cleaned


def _safe_filename(value: str | None) -> str:
    if not value:
        raise DomainValidationError("filename is required", code="invalid_filename")
    name = value.replace("\\", "/").split("/")[-1].strip()
    name = "".join(char for char in name if char.isprintable())
    if not name or name in {".", ".."}:
        raise DomainValidationError("filename is invalid", code="invalid_filename")
    return name[:255]


class AttachmentService:
    def __init__(self, db: Database, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.root = settings.data_dir / "attachments"
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / ".tmp").mkdir(parents=True, exist_ok=True)

    def _view(self, attachment: Attachment, part_id: str, link: PartAttachment) -> AttachmentView:
        return AttachmentView(
            id=attachment.id,
            part_id=part_id,
            kind=attachment.kind,
            title=attachment.title,
            url=attachment.url,
            filename=attachment.filename,
            mime=attachment.mime,
            size_bytes=attachment.size_bytes,
            sha256=attachment.sha256,
            state=attachment.state,
            previewable=self._is_previewable(attachment),
            doc_type=link.doc_type,
            note=link.note,
            created_by=attachment.created_by,
            created_by_username=(
                attachment.uploader.username if attachment.uploader is not None else None
            ),
            created_at=attachment.created_at,
            updated_at=attachment.updated_at,
        )

    def _is_previewable(self, attachment: Attachment) -> bool:
        if (
            attachment.kind != "file"
            or attachment.state != "available"
            or not attachment.storage_key
        ):
            return False
        try:
            path = self._storage_path(attachment.storage_key)
        except NotFoundError:
            return False
        return path.is_file() and _detect_preview_mime(path) is not None

    def _storage_path(self, storage_key: str) -> Path:
        candidate = (self.root / storage_key[:2] / storage_key).resolve()
        root = self.root.resolve()
        if not candidate.is_relative_to(root):
            raise NotFoundError("Attachment file not found", code="attachment_not_found")
        return candidate

    def _part(self, session, part_id: str):  # type: ignore[no-untyped-def]
        part = session.get(Part, part_id)
        if part is None:
            raise NotFoundError("Part not found", code="part_not_found")
        return part

    def list_for_part(self, part_id: str) -> list[AttachmentView]:
        with self.db.session() as session:
            self._part(session, part_id)
            rows = session.execute(
                select(Attachment, PartAttachment)
                .join(PartAttachment, PartAttachment.attachment_id == Attachment.id)
                .where(PartAttachment.part_id == part_id)
                .order_by(Attachment.created_at, Attachment.id)
            ).all()
            return [self._view(attachment, part_id, link) for attachment, link in rows]

    def create_link(
        self,
        ctx: ServiceContext,
        part_id: str,
        *,
        title: str | None,
        url: str,
        doc_type: str | None,
        note: str | None,
    ) -> AttachmentView:
        cleaned_title = _clean_text(title, "title", 255)
        if cleaned_title is None:
            raise DomainValidationError("title is required for a link", code="invalid_title")
        cleaned_url = _clean_url(url)
        cleaned_doc_type = _clean_text(doc_type, "doc_type", 64)
        cleaned_note = _clean_text(note, "note", 2000)

        def operation(session) -> AttachmentView:  # type: ignore[no-untyped-def]
            part = self._part(session, part_id)
            if part.status == "archived":
                raise ConflictError("part_archived", "Restore an archived part before editing it")
            attachment = Attachment(
                kind="link",
                title=cleaned_title,
                url=cleaned_url,
                state="available",
                created_by=ctx.actor_id or "",
            )
            attachment.uploader = session.get(User, ctx.actor_id)  # type: ignore[assignment]
            session.add(attachment)
            session.flush()
            link = PartAttachment(
                part_id=part.id,
                attachment_id=attachment.id,
                doc_type=cleaned_doc_type,
                note=cleaned_note,
            )
            session.add(link)
            record_audit(
                session,
                ctx,
                action="attachment.link_create",
                target_type="attachment",
                target_id=attachment.id,
                summary="Added an external attachment link",
                details={"part_id": part.id},
            )
            session.flush()
            return self._view(attachment, part.id, link)

        return self.db.run_write(operation)

    def save_file(
        self,
        ctx: ServiceContext,
        part_id: str,
        *,
        upload: UploadFile,
        title: str | None,
        doc_type: str | None,
        note: str | None,
    ) -> AttachmentView:
        safe_filename = _safe_filename(upload.filename)
        extension = Path(safe_filename).suffix.lower()
        if extension not in self.settings.allowed_extensions:
            raise DomainValidationError(
                f"File type {extension or '(none)'} is not allowed",
                code="file_type_not_allowed",
            )
        cleaned_title = _clean_text(title, "title", 255) or safe_filename
        cleaned_doc_type = _clean_text(doc_type, "doc_type", 64)
        cleaned_note = _clean_text(note, "note", 2000)
        with self.db.session() as session:
            part = self._part(session, part_id)
            if part.status == "archived":
                raise ConflictError("part_archived", "Restore an archived part before editing it")
        storage_key = uuid4().hex
        final_path = self._storage_path(storage_key)
        final_path.parent.mkdir(parents=True, exist_ok=True)
        temp_path: Path | None = None
        digest = hashlib.sha256()
        size = 0
        try:
            with tempfile.NamedTemporaryFile(
                dir=self.root / ".tmp", prefix="upload-", delete=False
            ) as temp_handle:
                temp_path = Path(temp_handle.name)
                while chunk := upload.file.read(1024 * 1024):
                    size += len(chunk)
                    if size > self.settings.upload_max_size:
                        raise PayloadTooLargeError(
                            "Uploaded file exceeds the configured size limit"
                        )
                    digest.update(chunk)
                    temp_handle.write(chunk)
                temp_handle.flush()
                os.fsync(temp_handle.fileno())
            if size == 0:
                raise DomainValidationError("Uploaded file is empty", code="empty_file")
            os.replace(temp_path, final_path)
            temp_path = None
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
        sha256 = digest.hexdigest()
        mime = mimetypes.guess_type(safe_filename)[0] or (
            upload.content_type or "application/octet-stream"
        )
        mime = mime.split(";", 1)[0].strip()[:255].replace("\r", "").replace("\n", "")
        try:

            def operation(session) -> AttachmentView:  # type: ignore[no-untyped-def]
                part = self._part(session, part_id)
                if part.status == "archived":
                    raise ConflictError(
                        "part_archived", "Restore an archived part before editing it"
                    )
                attachment = Attachment(
                    kind="file",
                    title=cleaned_title,
                    storage_key=storage_key,
                    filename=safe_filename,
                    mime=mime,
                    size_bytes=size,
                    sha256=sha256,
                    state="available",
                    created_by=ctx.actor_id or "",
                )
                attachment.uploader = session.get(User, ctx.actor_id)  # type: ignore[assignment]
                session.add(attachment)
                session.flush()
                link = PartAttachment(
                    part_id=part.id,
                    attachment_id=attachment.id,
                    doc_type=cleaned_doc_type,
                    note=cleaned_note,
                )
                session.add(link)
                record_audit(
                    session,
                    ctx,
                    action="attachment.file_upload",
                    target_type="attachment",
                    target_id=attachment.id,
                    summary=f"Uploaded file {safe_filename}",
                    details={
                        "part_id": part.id,
                        "size_bytes": size,
                        "sha256": sha256,
                    },
                )
                session.flush()
                return self._view(attachment, part.id, link)

            return self.db.run_write(operation)
        except Exception:
            self._delete_storage_key(storage_key)
            raise

    def download_info(self, attachment_id: str) -> tuple[Path, str, str]:
        with self.db.session() as session:
            attachment = session.get(Attachment, attachment_id)
            if attachment is None or attachment.kind != "file":
                raise NotFoundError("Attachment file not found", code="attachment_not_found")
            if attachment.state != "available" or not attachment.storage_key:
                raise NotFoundError("Attachment file not found", code="attachment_not_found")
            path = self._storage_path(attachment.storage_key)
            if not path.is_file():
                raise NotFoundError("Attachment file not found", code="attachment_not_found")
            return (
                path,
                attachment.filename or attachment.title,
                attachment.mime or "application/octet-stream",
            )

    def preview_info(self, attachment_id: str) -> tuple[Path, str, str]:
        with self.db.session() as session:
            attachment = session.get(Attachment, attachment_id)
            if attachment is None or attachment.kind != "file":
                raise NotFoundError("Attachment file not found", code="attachment_not_found")
            if attachment.state != "available" or not attachment.storage_key:
                raise NotFoundError("Attachment file not found", code="attachment_not_found")
            path = self._storage_path(attachment.storage_key)
            if not path.is_file():
                raise NotFoundError("Attachment file not found", code="attachment_not_found")
            preview_mime = _detect_preview_mime(path)
            if preview_mime is None:
                raise UnsupportedMediaTypeError()
            return (
                path,
                attachment.filename or attachment.title,
                preview_mime,
            )

    def delete_for_part(self, ctx: ServiceContext, part_id: str, attachment_id: str) -> None:
        storage_key_to_delete: str | None = None

        def operation(session) -> None:  # type: ignore[no-untyped-def]
            nonlocal storage_key_to_delete
            attachment = session.scalar(
                select(Attachment)
                .join(PartAttachment, PartAttachment.attachment_id == Attachment.id)
                .where(
                    PartAttachment.part_id == part_id,
                    Attachment.id == attachment_id,
                )
            )
            if attachment is None:
                raise NotFoundError(
                    "Attachment not found for this part", code="attachment_not_found"
                )
            link = session.scalar(
                select(PartAttachment).where(
                    PartAttachment.part_id == part_id,
                    PartAttachment.attachment_id == attachment_id,
                )
            )
            if link is not None:
                session.delete(link)
                session.flush()
            remaining = (
                session.scalar(
                    select(func.count())
                    .select_from(PartAttachment)
                    .where(PartAttachment.attachment_id == attachment_id)
                )
                or 0
            )
            if remaining == 0:
                if attachment.storage_key:
                    storage_key_to_delete = attachment.storage_key
                session.delete(attachment)
            record_audit(
                session,
                ctx,
                action="attachment.delete",
                target_type="attachment",
                target_id=attachment_id,
                summary="Removed attachment link",
                details={"part_id": part_id, "file_deleted": remaining == 0},
            )
            session.flush()

        self.db.run_write(operation)
        if storage_key_to_delete:
            self._delete_storage_key(storage_key_to_delete)

    def _delete_storage_key(self, storage_key: str) -> None:
        try:
            self._storage_path(storage_key).unlink(missing_ok=True)
        except (OSError, NotFoundError):
            logger.warning("attachment_file_cleanup_failed", extra={"storage_key": storage_key})
