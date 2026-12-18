from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import TypeAdapter, ValidationError

from app.api.deps import (
    DatabaseDep,
    PageDep,
    ServiceContextDep,
    make_protected_router,
    require_permission,
)
from app.core.errors import DomainValidationError
from app.core.schemas import Page
from app.models import Manufacturer, Supplier
from app.modules.auth.permissions import PERMISSION_MATERIAL_EDIT
from app.modules.material.part_service import PartService
from app.modules.material.schemas import (
    AlternativePartCreate,
    AlternativePartUpdate,
    AlternativePartView,
    BulkEditCommitResult,
    BulkEditPreview,
    BulkEditRequest,
    DuplicateCandidateView,
    ManufacturerCreate,
    ManufacturerUpdate,
    ManufacturerView,
    ParameterFilter,
    PartCreate,
    PartDetail,
    PartRead,
    PartRevisionRequest,
    PartUpdate,
    SupplierCreate,
    SupplierPartCreate,
    SupplierPartUpdate,
    SupplierPartView,
    SupplierUpdate,
    SupplierView,
    TagView,
)
from app.modules.material.service import DirectoryService

part_read = make_protected_router(prefix="/parts", tags=["parts"])
part_write = APIRouter(
    prefix="/parts",
    tags=["parts"],
    dependencies=[Depends(require_permission(PERMISSION_MATERIAL_EDIT))],
)
manufacturer_read = make_protected_router(prefix="/manufacturers", tags=["directory"])
manufacturer_write = APIRouter(
    prefix="/manufacturers",
    tags=["directory"],
    dependencies=[Depends(require_permission(PERMISSION_MATERIAL_EDIT))],
)
supplier_read = make_protected_router(prefix="/suppliers", tags=["directory"])
supplier_write = APIRouter(
    prefix="/suppliers",
    tags=["directory"],
    dependencies=[Depends(require_permission(PERMISSION_MATERIAL_EDIT))],
)
tag_read = make_protected_router(prefix="/tags", tags=["parts"])

_parameter_filters_adapter = TypeAdapter(list[ParameterFilter])


def _parse_parameter_filters(raw: str | None) -> list[ParameterFilter]:
    if not raw:
        return []
    try:
        return _parameter_filters_adapter.validate_python(json.loads(raw))
    except (json.JSONDecodeError, ValidationError) as exc:
        raise DomainValidationError(
            "parameter_filters must be a JSON array of {key,min,max,unit}",
            code="invalid_parameter_filter",
        ) from exc


def _manufacturer_service(db: DatabaseDep) -> DirectoryService:
    return DirectoryService(
        db,
        model=Manufacturer,
        view_type=ManufacturerView,
        label="manufacturer",
    )


def _supplier_service(db: DatabaseDep) -> DirectoryService:
    return DirectoryService(
        db,
        model=Supplier,
        view_type=SupplierView,
        label="supplier",
    )


# ------------------------------------------------------------------ parts: read
@part_read.get("", response_model=Page[PartRead])
def list_parts(
    db: DatabaseDep,
    page: PageDep,
    q: str | None = Query(default=None, max_length=200),
    category_id: str | None = Query(default=None, max_length=36),
    manufacturer_id: str | None = Query(default=None, max_length=36),
    tag: str | None = Query(default=None, max_length=64),
    package: str | None = Query(default=None, max_length=100),
    status_filter: str | None = Query(default=None, alias="status", max_length=16),
    location_id: str | None = Query(default=None, max_length=36),
    stock_status_filter: str | None = Query(default=None, alias="stock_status", max_length=32),
    parameter_filters: str | None = Query(default=None),
    sort: str | None = Query(default=None, max_length=40),
) -> Page[PartRead]:
    return PartService(db).list_parts(
        page=page,
        q=q,
        category_id=category_id,
        manufacturer_id=manufacturer_id,
        tag=tag,
        package=package,
        status=status_filter,
        location_id=location_id,
        stock_status_filter=stock_status_filter,
        parameter_filters=_parse_parameter_filters(parameter_filters),
        sort=sort,
    )


@part_read.get("/duplicate-candidates", response_model=list[DuplicateCandidateView])
def duplicate_candidates(
    db: DatabaseDep,
    manufacturer_id: str | None = Query(default=None, max_length=36),
    mpn: str | None = Query(default=None, max_length=200),
    exclude_part_id: str | None = Query(default=None, max_length=36),
) -> list[DuplicateCandidateView]:
    return PartService(db).duplicate_candidates(
        manufacturer_id=manufacturer_id,
        mpn=mpn,
        exclude_part_id=exclude_part_id,
    )


@part_read.get("/{part_id}", response_model=PartDetail)
def get_part(part_id: str, db: DatabaseDep) -> PartDetail:
    return PartService(db).get_part(part_id)


@part_read.get("/{part_id}/supplier-parts", response_model=list[SupplierPartView])
def list_part_supplier_parts(part_id: str, db: DatabaseDep) -> list[SupplierPartView]:
    return PartService(db).list_supplier_parts(part_id)


@part_read.get("/{part_id}/alternatives", response_model=list[AlternativePartView])
def list_part_alternatives(part_id: str, db: DatabaseDep) -> list[AlternativePartView]:
    return PartService(db).list_alternatives(part_id)


@tag_read.get("", response_model=list[TagView])
def list_tags(db: DatabaseDep) -> list[TagView]:
    return PartService(db).list_tags()


# ------------------------------------------------------------------ parts: write
@part_write.post("", response_model=PartDetail, status_code=status.HTTP_201_CREATED)
def create_part(payload: PartCreate, db: DatabaseDep, ctx: ServiceContextDep) -> PartDetail:
    return PartService(db).create_part(ctx, payload)


@part_write.post("/bulk-edit/preview", response_model=BulkEditPreview)
def bulk_edit_preview(payload: BulkEditRequest, db: DatabaseDep) -> BulkEditPreview:
    return PartService(db).bulk_preview(payload)


@part_write.post("/bulk-edit", response_model=BulkEditCommitResult)
def bulk_edit_commit(
    payload: BulkEditRequest, db: DatabaseDep, ctx: ServiceContextDep
) -> BulkEditCommitResult:
    return PartService(db).bulk_commit(ctx, payload)


@part_write.patch("/{part_id}", response_model=PartDetail)
def update_part(
    part_id: str,
    payload: PartUpdate,
    db: DatabaseDep,
    ctx: ServiceContextDep,
) -> PartDetail:
    return PartService(db).update_part(ctx, part_id, payload)


@part_write.post("/{part_id}/archive", response_model=PartDetail)
def archive_part(
    part_id: str,
    payload: PartRevisionRequest,
    db: DatabaseDep,
    ctx: ServiceContextDep,
) -> PartDetail:
    return PartService(db).archive_part(ctx, part_id, payload)


@part_write.post("/{part_id}/unarchive", response_model=PartDetail)
def unarchive_part(
    part_id: str,
    payload: PartRevisionRequest,
    db: DatabaseDep,
    ctx: ServiceContextDep,
) -> PartDetail:
    return PartService(db).unarchive_part(ctx, part_id, payload)


@part_write.delete("/{part_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_part(part_id: str, db: DatabaseDep, ctx: ServiceContextDep) -> Response:
    PartService(db).delete_part(ctx, part_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@part_write.post(
    "/{part_id}/supplier-parts",
    response_model=SupplierPartView,
    status_code=status.HTTP_201_CREATED,
)
def add_supplier_part(
    part_id: str,
    payload: SupplierPartCreate,
    db: DatabaseDep,
    ctx: ServiceContextDep,
) -> SupplierPartView:
    return PartService(db).add_supplier_part(ctx, part_id, payload)


@part_write.patch(
    "/{part_id}/supplier-parts/{supplier_part_id}",
    response_model=SupplierPartView,
)
def update_supplier_part(
    part_id: str,
    supplier_part_id: str,
    payload: SupplierPartUpdate,
    db: DatabaseDep,
    ctx: ServiceContextDep,
) -> SupplierPartView:
    return PartService(db).update_supplier_part(ctx, part_id, supplier_part_id, payload)


@part_write.delete(
    "/{part_id}/supplier-parts/{supplier_part_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_supplier_part(
    part_id: str,
    supplier_part_id: str,
    db: DatabaseDep,
    ctx: ServiceContextDep,
) -> Response:
    PartService(db).delete_supplier_part(ctx, part_id, supplier_part_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@part_write.post(
    "/{part_id}/alternatives",
    response_model=AlternativePartView,
    status_code=status.HTTP_201_CREATED,
)
def add_alternative(
    part_id: str,
    payload: AlternativePartCreate,
    db: DatabaseDep,
    ctx: ServiceContextDep,
) -> AlternativePartView:
    return PartService(db).add_alternative(ctx, part_id, payload)


@part_write.patch("/{part_id}/alternatives/{alternative_id}", response_model=AlternativePartView)
def update_alternative(
    part_id: str,
    alternative_id: str,
    payload: AlternativePartUpdate,
    db: DatabaseDep,
    ctx: ServiceContextDep,
) -> AlternativePartView:
    return PartService(db).update_alternative(ctx, part_id, alternative_id, payload)


@part_write.delete(
    "/{part_id}/alternatives/{alternative_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_alternative(
    part_id: str,
    alternative_id: str,
    db: DatabaseDep,
    ctx: ServiceContextDep,
) -> Response:
    PartService(db).delete_alternative(ctx, part_id, alternative_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ------------------------------------------------------------------ manufacturers
@manufacturer_read.get("", response_model=Page[ManufacturerView])
def list_manufacturers(
    db: DatabaseDep,
    page: PageDep,
    q: str | None = Query(default=None, max_length=160),
    status_filter: str | None = Query(default=None, alias="status", max_length=16),
    sort: str | None = Query(default=None, max_length=40),
) -> Page[ManufacturerView]:
    return _manufacturer_service(db).list(page=page, q=q, status=status_filter, sort=sort)


@manufacturer_read.get("/{manufacturer_id}", response_model=ManufacturerView)
def get_manufacturer(manufacturer_id: str, db: DatabaseDep) -> ManufacturerView:
    return _manufacturer_service(db).get(manufacturer_id)


@manufacturer_write.post("", response_model=ManufacturerView, status_code=status.HTTP_201_CREATED)
def create_manufacturer(
    payload: ManufacturerCreate,
    db: DatabaseDep,
    ctx: ServiceContextDep,
) -> ManufacturerView:
    return _manufacturer_service(db).create(
        ctx,
        name=payload.name,
        website=payload.website,
        status=payload.status,
    )


@manufacturer_write.patch("/{manufacturer_id}", response_model=ManufacturerView)
def update_manufacturer(
    manufacturer_id: str,
    payload: ManufacturerUpdate,
    db: DatabaseDep,
    ctx: ServiceContextDep,
) -> ManufacturerView:
    return _manufacturer_service(db).update(ctx, manufacturer_id, payload)


# ------------------------------------------------------------------ suppliers
@supplier_read.get("", response_model=Page[SupplierView])
def list_suppliers(
    db: DatabaseDep,
    page: PageDep,
    q: str | None = Query(default=None, max_length=160),
    status_filter: str | None = Query(default=None, alias="status", max_length=16),
    sort: str | None = Query(default=None, max_length=40),
) -> Page[SupplierView]:
    return _supplier_service(db).list(page=page, q=q, status=status_filter, sort=sort)


@supplier_read.get("/{supplier_id}", response_model=SupplierView)
def get_supplier(supplier_id: str, db: DatabaseDep) -> SupplierView:
    return _supplier_service(db).get(supplier_id)


@supplier_write.post("", response_model=SupplierView, status_code=status.HTTP_201_CREATED)
def create_supplier(
    payload: SupplierCreate,
    db: DatabaseDep,
    ctx: ServiceContextDep,
) -> SupplierView:
    return _supplier_service(db).create(
        ctx,
        name=payload.name,
        website=payload.website,
        status=payload.status,
    )


@supplier_write.patch("/{supplier_id}", response_model=SupplierView)
def update_supplier(
    supplier_id: str,
    payload: SupplierUpdate,
    db: DatabaseDep,
    ctx: ServiceContextDep,
) -> SupplierView:
    return _supplier_service(db).update(ctx, supplier_id, payload)
