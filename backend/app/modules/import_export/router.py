from __future__ import annotations

import json
from datetime import datetime
from typing import Annotated

from fastapi import Depends, File, Form, Query, Response, UploadFile
from pydantic import TypeAdapter, ValidationError

from app.api.deps import (
    DatabaseDep,
    PageDep,
    ServiceContextDep,
    SettingsDep,
    get_authenticated,
    make_protected_router,
    require_permission,
)
from app.core.errors import DomainValidationError, ForbiddenError
from app.core.schemas import Page
from app.modules.auth.permissions import (
    PERMISSION_BOM_WRITE,
    PERMISSION_INVENTORY_WRITE,
    PERMISSION_MATERIAL_EDIT,
)
from app.modules.auth.service import AuthContext
from app.modules.import_export.export_service import ExportService
from app.modules.import_export.schemas import (
    ImportCommitRequest,
    ImportCommitResponse,
    ImportJobView,
    ImportPreviewResponse,
    ImportTemplateCreate,
    ImportTemplateView,
)
from app.modules.import_export.service import ImportService
from app.modules.import_export.templates import ImportTemplateService
from app.modules.material.schemas import ParameterFilter

router = make_protected_router(prefix="", tags=["imports"])
_filter_adapter = TypeAdapter(list[ParameterFilter])


def _require_import_permission(auth: AuthContext, import_type: str) -> None:
    required = {
        "parts": PERMISSION_MATERIAL_EDIT,
        "opening_stock": PERMISSION_INVENTORY_WRITE,
        "bom": PERMISSION_BOM_WRITE,
    }.get(import_type)
    if required is None:
        raise DomainValidationError(
            "import_type must be parts, opening_stock, or bom",
            code="invalid_import_type",
        )
    if required not in auth.user.permissions:
        raise ForbiddenError(
            "permission_denied",
            "You do not have permission to perform this import",
            details={"required_permission": required},
        )


def _parse_parameter_filters(raw: str | None) -> list[ParameterFilter]:
    if not raw:
        return []
    try:
        return _filter_adapter.validate_python(json.loads(raw))
    except (json.JSONDecodeError, ValidationError) as exc:
        raise DomainValidationError(
            "parameter_filters must be a JSON array of {key,min,max,unit}",
            code="invalid_parameter_filter",
        ) from exc


@router.post("/imports/preview", response_model=ImportPreviewResponse)
def preview_import(
    auth: Annotated[AuthContext, Depends(get_authenticated)],
    db: DatabaseDep,
    settings: SettingsDep,
    ctx: ServiceContextDep,
    import_type: str = Form(...),
    file: UploadFile = File(...),
    options: str | None = Form(default=None),
) -> ImportPreviewResponse:
    _require_import_permission(auth, import_type)
    return ImportService(db, settings).preview(
        ctx, import_type=import_type, upload=file, options_raw=options
    )


@router.post("/imports/{job_id}/commit", response_model=ImportCommitResponse)
def commit_import(
    job_id: str,
    payload: ImportCommitRequest,
    auth: Annotated[AuthContext, Depends(get_authenticated)],
    db: DatabaseDep,
    settings: SettingsDep,
    ctx: ServiceContextDep,
) -> ImportCommitResponse:
    service = ImportService(db, settings)
    job = service.get_job(job_id)
    _require_import_permission(auth, job.type)
    return service.commit(ctx, job_id, payload)


@router.get("/imports", response_model=Page[ImportJobView])
def list_imports(
    db: DatabaseDep,
    settings: SettingsDep,
    page: PageDep,
    import_type: str | None = Query(default=None, max_length=32),
    status_filter: str | None = Query(default=None, alias="status", max_length=16),
    actor_id: str | None = Query(default=None, max_length=36),
    sort: str | None = Query(default=None, max_length=40),
) -> Page[ImportJobView]:
    return ImportService(db, settings).list_jobs(
        page=page,
        import_type=import_type,
        status=status_filter,
        actor_id=actor_id,
        sort=sort,
    )


@router.get("/imports/{job_id}", response_model=ImportJobView)
def get_import(job_id: str, db: DatabaseDep, settings: SettingsDep) -> ImportJobView:
    return ImportService(db, settings).get_job(job_id)


@router.get("/import-templates", response_model=list[ImportTemplateView])
def list_import_templates(
    db: DatabaseDep,
    import_type: str = Query(default="bom", max_length=32),
) -> list[ImportTemplateView]:
    return ImportTemplateService(db).list_templates(import_type)


@router.post(
    "/import-templates",
    response_model=ImportTemplateView,
    status_code=201,
    dependencies=[Depends(require_permission(PERMISSION_BOM_WRITE))],
)
def create_import_template(
    payload: ImportTemplateCreate,
    db: DatabaseDep,
    ctx: ServiceContextDep,
) -> ImportTemplateView:
    return ImportTemplateService(db).create_template(ctx, payload)


@router.delete(
    "/import-templates/{template_id}",
    status_code=204,
    dependencies=[Depends(require_permission(PERMISSION_BOM_WRITE))],
)
def delete_import_template(
    template_id: str,
    db: DatabaseDep,
    ctx: ServiceContextDep,
) -> Response:
    ImportTemplateService(db).delete_template(ctx, template_id)
    return Response(status_code=204)


@router.get("/exports/{resource}")
def export_resource(
    resource: str,
    db: DatabaseDep,
    settings: SettingsDep,
    export_format: str = Query(default="csv", alias="format", pattern="^(csv|xlsx)$"),
    q: str | None = Query(default=None, max_length=200),
    category_id: str | None = Query(default=None, max_length=36),
    manufacturer_id: str | None = Query(default=None, max_length=36),
    tag: str | None = Query(default=None, max_length=64),
    package: str | None = Query(default=None, max_length=100),
    status_filter: str | None = Query(default=None, alias="status", max_length=16),
    location_id: str | None = Query(default=None, max_length=36),
    stock_status_filter: str | None = Query(default=None, alias="stock_status", max_length=32),
    parameter_filters: str | None = Query(default=None),
    part_id: str | None = Query(default=None, max_length=36),
    lot_id: str | None = Query(default=None, max_length=36),
    availability: str | None = Query(default=None, max_length=16),
    include_zero: bool = Query(default=True),
    actor_id: str | None = Query(default=None, max_length=36),
    movement_type: str | None = Query(default=None, alias="type", max_length=32),
    group_id: str | None = Query(default=None, max_length=36),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    project_id: str | None = Query(default=None, max_length=36),
    bom_version_id: str | None = Query(default=None, max_length=36),
    other_version_id: str | None = Query(default=None, max_length=36),
    bom_id: str | None = Query(default=None, max_length=36),
    include_subassemblies: bool = Query(default=True),
    bom_type: str | None = Query(default=None, max_length=32),
    version_scope: str | None = Query(default=None, max_length=16),
    reference_scope: str | None = Query(default=None, max_length=16),
    supplier_id: str | None = Query(default=None, max_length=36),
    state: str | None = Query(default=None, max_length=32),
    source_type: str | None = Query(default=None, max_length=16),
    planned_quantity: int | None = Query(default=None, ge=1),
    ordered_from: datetime | None = Query(default=None),
    ordered_to: datetime | None = Query(default=None),
) -> Response:
    filters: dict[str, object] = {}
    if resource == "parts":
        filters = {
            "q": q,
            "category_id": category_id,
            "manufacturer_id": manufacturer_id,
            "tag": tag,
            "package": package,
            "status": status_filter,
            "location_id": location_id,
            "stock_status_filter": stock_status_filter,
            "parameter_filters": _parse_parameter_filters(parameter_filters),
        }
    elif resource == "stock":
        filters = {
            "part_id": part_id,
            "location_id": location_id,
            "lot_id": lot_id,
            "availability": availability,
            "include_zero": include_zero,
            "q": q,
        }
    elif resource == "movements":
        filters = {
            "part_id": part_id,
            "lot_id": lot_id,
            "location_id": location_id,
            "actor_id": actor_id,
            "movement_type": movement_type,
            "group_id": group_id,
            "project_id": project_id,
            "bom_version_id": bom_version_id,
            "date_from": date_from,
            "date_to": date_to,
        }
    elif resource == "bom":
        if not bom_version_id:
            raise DomainValidationError(
                "bom_version_id is required for BOM export",
                code="export_filter_required",
            )
        filters = {"bom_version_id": bom_version_id}
    elif resource == "bom-hierarchy":
        if not bom_version_id:
            raise DomainValidationError(
                "bom_version_id is required for hierarchy BOM export",
                code="export_filter_required",
            )
        filters = {"bom_version_id": bom_version_id}
    elif resource in {"bom-exploded", "bom-aggregate"}:
        if not bom_version_id or planned_quantity is None:
            raise DomainValidationError(
                "bom_version_id and planned_quantity are required for usage exports",
                code="export_filter_required",
            )
        filters = {
            "bom_version_id": bom_version_id,
            "planned_quantity": planned_quantity,
        }
    elif resource == "bom-diff":
        if not bom_version_id or not other_version_id or planned_quantity is None:
            raise DomainValidationError(
                "bom_version_id, other_version_id, and planned_quantity are "
                "required for diff export",
                code="export_filter_required",
            )
        filters = {
            "bom_version_id": bom_version_id,
            "other_version_id": other_version_id,
            "planned_quantity": planned_quantity,
        }
    elif resource == "where-used":
        if not part_id:
            raise DomainValidationError(
                "part_id is required for where-used export",
                code="export_filter_required",
            )
        filters = {
            "part_id": part_id,
            "project_id": project_id,
            "bom_id": bom_id,
            "state": state,
            "bom_type": bom_type,
            "version_scope": version_scope,
            "reference_scope": reference_scope,
            "include_subassemblies": include_subassemblies,
        }
    elif resource == "shortage":
        if not bom_version_id or planned_quantity is None:
            raise DomainValidationError(
                "bom_version_id and planned_quantity are required for shortage export",
                code="export_filter_required",
            )
        filters = {
            "bom_version_id": bom_version_id,
            "planned_quantity": planned_quantity,
        }
    elif resource == "purchase-orders":
        filters = {
            "q": q,
            "state": state,
            "supplier_id": supplier_id,
            "part_id": part_id,
            "ordered_from": ordered_from,
            "ordered_to": ordered_to,
        }
    elif resource == "purchase-requests":
        filters = {
            "q": q,
            "state": state,
            "source_type": source_type,
            "project_id": project_id,
            "bom_version_id": bom_version_id,
            "part_id": part_id,
        }
    output = ExportService(db, settings).export(resource, export_format, filters)
    return Response(
        content=output.content,
        media_type=output.media_type,
        headers={"Content-Disposition": f'attachment; filename="{output.filename}"'},
    )
