from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile, status
from fastapi.responses import FileResponse

from app.api.deps import (
    DatabaseDep,
    ServiceContextDep,
    SettingsDep,
    make_protected_router,
    require_permission,
)
from app.core.errors import DomainValidationError
from app.modules.attachment.schemas import AttachmentView
from app.modules.attachment.service import AttachmentService
from app.modules.auth.permissions import PERMISSION_MATERIAL_EDIT

read_router = make_protected_router(prefix="/parts", tags=["attachments"])
write_router = APIRouter(
    prefix="/parts",
    tags=["attachments"],
    dependencies=[Depends(require_permission(PERMISSION_MATERIAL_EDIT))],
)
download_router = make_protected_router(prefix="/attachments", tags=["attachments"])


@read_router.get("/{part_id}/attachments", response_model=list[AttachmentView])
def list_attachments(
    part_id: str,
    db: DatabaseDep,
    settings: SettingsDep,
) -> list[AttachmentView]:
    return AttachmentService(db, settings).list_for_part(part_id)


@write_router.post(
    "/{part_id}/attachments",
    response_model=AttachmentView,
    status_code=status.HTTP_201_CREATED,
)
def create_attachment(
    part_id: str,
    db: DatabaseDep,
    settings: SettingsDep,
    ctx: ServiceContextDep,
    file: UploadFile | None = File(default=None),
    title: str | None = Form(default=None, max_length=255),
    url: str | None = Form(default=None, max_length=2048),
    doc_type: str | None = Form(default=None, max_length=64),
    note: str | None = Form(default=None, max_length=2000),
) -> AttachmentView:
    service = AttachmentService(db, settings)
    if file is not None and url:
        raise DomainValidationError(
            "Provide either a file or a URL, not both", code="attachment_kind_conflict"
        )
    if file is None and not url:
        raise DomainValidationError("Provide a file or a URL", code="attachment_kind_required")
    if file is not None:
        return service.save_file(
            ctx, part_id, upload=file, title=title, doc_type=doc_type, note=note
        )
    return service.create_link(
        ctx,
        part_id,
        title=title,
        url=url or "",
        doc_type=doc_type,
        note=note,
    )


@write_router.delete(
    "/{part_id}/attachments/{attachment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_attachment(
    part_id: str,
    attachment_id: str,
    db: DatabaseDep,
    settings: SettingsDep,
    ctx: ServiceContextDep,
) -> Response:
    AttachmentService(db, settings).delete_for_part(ctx, part_id, attachment_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@download_router.get("/{attachment_id}/download")
def download_attachment(
    attachment_id: str,
    db: DatabaseDep,
    settings: SettingsDep,
) -> FileResponse:
    path, filename, mime = AttachmentService(db, settings).download_info(attachment_id)
    return FileResponse(
        path,
        media_type=mime,
        filename=filename,
    )


@download_router.get("/{attachment_id}/preview")
def preview_attachment(
    attachment_id: str,
    db: DatabaseDep,
    settings: SettingsDep,
) -> FileResponse:
    path, filename, mime = AttachmentService(db, settings).preview_info(attachment_id)
    return FileResponse(
        path,
        media_type=mime,
        filename=filename,
        content_disposition_type="inline",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'",
            "Cache-Control": "private, no-store",
        },
    )
