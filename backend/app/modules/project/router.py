from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response, status

from app.api.deps import (
    DatabaseDep,
    PageDep,
    ServiceContextDep,
    make_protected_router,
    require_permission,
)
from app.core.schemas import Page
from app.modules.auth.permissions import PERMISSION_BOM_WRITE, PERMISSION_PURCHASE_WRITE
from app.modules.project.schemas import (
    BomChildVersionRef,
    BomCopyRequest,
    BomCreate,
    BomItemBatchRequest,
    BomItemBatchResult,
    BomItemCreate,
    BomItemUpdate,
    BomItemView,
    BomPlanAnalysisView,
    BomPlanRequest,
    BomTreeView,
    BomUpdate,
    BomVersionCreate,
    BomVersionDetail,
    BomVersionDiffView,
    BomVersionUpdate,
    BomVersionValidationView,
    BomView,
    ProjectCreate,
    ProjectDetail,
    ProjectOwnerOptionView,
    ProjectUpdate,
    ProjectView,
    ShortageConversionRequest,
    ShortageConversionResult,
    ShortageView,
    SubassemblyUpgradeView,
    SubBomUsageView,
    WhereUsedView,
)
from app.modules.project.service import ProjectService
from app.modules.purchase.service import PurchaseService

project_read = make_protected_router(prefix="/projects", tags=["projects"])
project_write = APIRouter(
    prefix="/projects",
    tags=["projects"],
    dependencies=[Depends(require_permission(PERMISSION_BOM_WRITE))],
)
bom_read = make_protected_router(prefix="/boms", tags=["projects"])
bom_write = APIRouter(
    prefix="/boms",
    tags=["projects"],
    dependencies=[Depends(require_permission(PERMISSION_BOM_WRITE))],
)
bom_version_read = make_protected_router(prefix="/bom-versions", tags=["projects"])
bom_version_write = APIRouter(
    prefix="/bom-versions",
    tags=["projects"],
    dependencies=[Depends(require_permission(PERMISSION_BOM_WRITE))],
)
bom_version_purchase_write = APIRouter(
    prefix="/bom-versions",
    tags=["purchase"],
    dependencies=[Depends(require_permission(PERMISSION_PURCHASE_WRITE))],
)
part_usage_read = make_protected_router(prefix="/parts", tags=["projects"])
shortage_plan_read = make_protected_router(prefix="/shortage-plans", tags=["projects"])


@project_read.get("", response_model=Page[ProjectView])
def list_projects(
    db: DatabaseDep,
    page: PageDep,
    q: str | None = Query(default=None, max_length=200),
    status_filter: str | None = Query(default=None, alias="status", max_length=16),
    owner_id: str | None = Query(default=None, max_length=36),
    sort: str | None = Query(default=None, max_length=40),
) -> Page[ProjectView]:
    return ProjectService(db).list_projects(
        page=page, q=q, status=status_filter, owner_id=owner_id, sort=sort
    )


@project_read.get(
    "/owner-options",
    response_model=list[ProjectOwnerOptionView],
    dependencies=[Depends(require_permission(PERMISSION_BOM_WRITE))],
)
def project_owner_options(db: DatabaseDep) -> list[ProjectOwnerOptionView]:
    return ProjectService(db).owner_options()


@project_read.get("/{project_id}", response_model=ProjectDetail)
def get_project(project_id: str, db: DatabaseDep) -> ProjectDetail:
    return ProjectService(db).get_project(project_id)


@project_read.get("/{project_id}/boms", response_model=list[BomView])
def list_project_boms(project_id: str, db: DatabaseDep) -> list[BomView]:
    return ProjectService(db).list_boms_for_project(project_id)


@bom_read.get("", response_model=Page[BomView])
def list_boms(
    db: DatabaseDep,
    page: PageDep,
    q: str | None = Query(default=None, max_length=200),
    project_id: str | None = Query(default=None, max_length=36),
    bom_type: str | None = Query(default=None, max_length=32),
    status_filter: str | None = Query(default=None, alias="status", max_length=16),
    sort: str | None = Query(default=None, max_length=40),
) -> Page[BomView]:
    return ProjectService(db).list_boms(
        page=page,
        q=q,
        project_id=project_id,
        bom_type=bom_type,
        status=status_filter,
        sort=sort,
    )


@bom_read.get("/{bom_id}", response_model=BomView)
def get_bom(bom_id: str, db: DatabaseDep) -> BomView:
    return ProjectService(db).get_bom(bom_id)


@bom_read.get("/{bom_id}/where-used", response_model=Page[SubBomUsageView])
def get_sub_bom_where_used(
    bom_id: str,
    db: DatabaseDep,
    page: PageDep,
    version_id: str | None = Query(default=None, max_length=36),
    project_id: str | None = Query(default=None, max_length=36),
    state_filter: str | None = Query(default=None, alias="state", max_length=16),
    bom_type: str | None = Query(default=None, max_length=32),
    include_indirect: bool = Query(default=True),
    outdated_only: bool = Query(default=False),
) -> Page[SubBomUsageView]:
    return ProjectService(db).sub_bom_where_used(
        bom_id,
        version_id=version_id,
        page=page,
        project_id=project_id,
        state=state_filter,
        bom_type=bom_type,
        include_indirect=include_indirect,
        outdated_only=outdated_only,
    )


@bom_version_read.get("/options", response_model=list[BomChildVersionRef])
def list_bom_version_options(
    db: DatabaseDep,
    q: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=50, ge=1, le=100),
    exclude_version_id: str | None = Query(default=None, max_length=36),
) -> list[BomChildVersionRef]:
    return ProjectService(db).child_version_options(
        q=q, limit=limit, exclude_version_id=exclude_version_id
    )


@bom_version_read.get("/{version_id}", response_model=BomVersionDetail)
def get_bom_version(version_id: str, db: DatabaseDep) -> BomVersionDetail:
    return ProjectService(db).get_version(version_id)


@bom_version_read.get("/{version_id}/shortage", response_model=ShortageView)
def get_bom_shortage(
    version_id: str,
    db: DatabaseDep,
    planned_quantity: int = Query(ge=1, le=2_147_483_647),
) -> ShortageView:
    return ProjectService(db).get_shortage(version_id, planned_quantity)


@bom_version_read.get("/{version_id}/validation", response_model=BomVersionValidationView)
def validate_bom_version(version_id: str, db: DatabaseDep) -> BomVersionValidationView:
    return ProjectService(db).validate_version(version_id)


@bom_version_read.get("/{version_id}/tree", response_model=BomTreeView)
def get_bom_tree(
    version_id: str,
    db: DatabaseDep,
    planned_quantity: int | None = Query(default=None, ge=1, le=2_147_483_647),
) -> BomTreeView:
    return ProjectService(db).get_tree(version_id, planned_quantity)


@bom_version_read.get(
    "/{version_id}/subassembly-upgrades", response_model=list[SubassemblyUpgradeView]
)
def get_bom_subassembly_upgrades(version_id: str, db: DatabaseDep) -> list[SubassemblyUpgradeView]:
    return ProjectService(db).get_subassembly_upgrades(version_id)


@bom_version_read.get("/{version_id}/diff", response_model=BomVersionDiffView)
def diff_bom_version(
    version_id: str,
    db: DatabaseDep,
    other_version_id: str = Query(min_length=1, max_length=36),
    planned_quantity: int = Query(default=1, ge=1, le=2_147_483_647),
) -> BomVersionDiffView:
    return ProjectService(db).get_version_diff(version_id, other_version_id, planned_quantity)


@part_usage_read.get("/{part_id}/where-used", response_model=Page[WhereUsedView])
def get_part_where_used(
    part_id: str,
    db: DatabaseDep,
    page: PageDep,
    project_id: str | None = Query(default=None, max_length=36),
    bom_id: str | None = Query(default=None, max_length=36),
    state_filter: str | None = Query(default=None, alias="state", max_length=16),
    bom_type: str | None = Query(default=None, max_length=32),
    version_scope: str | None = Query(default=None, max_length=16),
    reference_scope: str | None = Query(default=None, max_length=16),
    include_subassemblies: bool = Query(default=True),
) -> Page[WhereUsedView]:
    return ProjectService(db).where_used(
        part_id,
        page=page,
        project_id=project_id,
        bom_id=bom_id,
        state=state_filter,
        bom_type=bom_type,
        version_scope=version_scope,
        reference_scope=reference_scope,
        include_subassemblies=include_subassemblies,
    )


@shortage_plan_read.post("/analyze", response_model=BomPlanAnalysisView)
def analyze_bom_plan(payload: BomPlanRequest, db: DatabaseDep) -> BomPlanAnalysisView:
    return ProjectService(db).analyze_plan(payload)


@project_write.post("", response_model=ProjectDetail, status_code=status.HTTP_201_CREATED)
def create_project(
    payload: ProjectCreate, db: DatabaseDep, ctx: ServiceContextDep
) -> ProjectDetail:
    return ProjectService(db).create_project(ctx, payload)


@project_write.patch("/{project_id}", response_model=ProjectDetail)
def update_project(
    project_id: str,
    payload: ProjectUpdate,
    db: DatabaseDep,
    ctx: ServiceContextDep,
) -> ProjectDetail:
    return ProjectService(db).update_project(ctx, project_id, payload)


@project_write.post("/{project_id}/archive", response_model=ProjectDetail)
def archive_project(project_id: str, db: DatabaseDep, ctx: ServiceContextDep) -> ProjectDetail:
    return ProjectService(db).archive_project(ctx, project_id)


@project_write.post("/{project_id}/unarchive", response_model=ProjectDetail)
def unarchive_project(project_id: str, db: DatabaseDep, ctx: ServiceContextDep) -> ProjectDetail:
    return ProjectService(db).unarchive_project(ctx, project_id)


@project_write.post(
    "/{project_id}/boms", response_model=BomView, status_code=status.HTTP_201_CREATED
)
def create_bom(
    project_id: str,
    payload: BomCreate,
    db: DatabaseDep,
    ctx: ServiceContextDep,
) -> BomView:
    return ProjectService(db).create_bom(ctx, project_id, payload)


@bom_write.patch("/{bom_id}", response_model=BomView)
def update_bom(bom_id: str, payload: BomUpdate, db: DatabaseDep, ctx: ServiceContextDep) -> BomView:
    return ProjectService(db).update_bom(ctx, bom_id, payload)


@bom_write.post("/{bom_id}/archive", response_model=BomView)
def archive_bom(bom_id: str, db: DatabaseDep, ctx: ServiceContextDep) -> BomView:
    return ProjectService(db).archive_bom(ctx, bom_id)


@bom_write.post("/{bom_id}/unarchive", response_model=BomView)
def unarchive_bom(bom_id: str, db: DatabaseDep, ctx: ServiceContextDep) -> BomView:
    return ProjectService(db).unarchive_bom(ctx, bom_id)


@bom_write.post("/{bom_id}/copy", response_model=BomView, status_code=status.HTTP_201_CREATED)
def copy_bom(
    bom_id: str,
    payload: BomCopyRequest,
    db: DatabaseDep,
    ctx: ServiceContextDep,
) -> BomView:
    return ProjectService(db).copy_bom(ctx, bom_id, payload)


@bom_write.post(
    "/{bom_id}/versions",
    response_model=BomVersionDetail,
    status_code=status.HTTP_201_CREATED,
)
def create_bom_version(
    bom_id: str,
    payload: BomVersionCreate,
    db: DatabaseDep,
    ctx: ServiceContextDep,
) -> BomVersionDetail:
    return ProjectService(db).create_version(ctx, bom_id, payload)


@bom_version_write.patch("/{version_id}", response_model=BomVersionDetail)
def update_bom_version(
    version_id: str,
    payload: BomVersionUpdate,
    db: DatabaseDep,
    ctx: ServiceContextDep,
) -> BomVersionDetail:
    return ProjectService(db).update_version(ctx, version_id, payload)


@bom_version_write.post(
    "/{version_id}/items", response_model=BomItemView, status_code=status.HTTP_201_CREATED
)
def create_bom_item(
    version_id: str,
    payload: BomItemCreate,
    db: DatabaseDep,
    ctx: ServiceContextDep,
) -> BomItemView:
    return ProjectService(db).create_item(ctx, version_id, payload)


@bom_version_write.post(
    "/{version_id}/items/batch",
    response_model=BomItemBatchResult,
    status_code=status.HTTP_200_OK,
)
def batch_edit_bom_items(
    version_id: str,
    payload: BomItemBatchRequest,
    db: DatabaseDep,
    ctx: ServiceContextDep,
) -> BomItemBatchResult:
    return ProjectService(db).batch_update_items(ctx, version_id, payload)


@bom_version_write.patch("/{version_id}/items/{item_id}", response_model=BomItemView)
def update_bom_item(
    version_id: str,
    item_id: str,
    payload: BomItemUpdate,
    db: DatabaseDep,
    ctx: ServiceContextDep,
) -> BomItemView:
    return ProjectService(db).update_item(ctx, version_id, item_id, payload)


@bom_version_write.delete("/{version_id}/items/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_bom_item(
    version_id: str, item_id: str, db: DatabaseDep, ctx: ServiceContextDep
) -> Response:
    ProjectService(db).delete_item(ctx, version_id, item_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@bom_version_write.post("/{version_id}/release", response_model=BomVersionDetail)
def release_bom_version(
    version_id: str, db: DatabaseDep, ctx: ServiceContextDep
) -> BomVersionDetail:
    return ProjectService(db).release_version(ctx, version_id)


@bom_version_write.post("/{version_id}/archive", response_model=BomVersionDetail)
def archive_bom_version(
    version_id: str, db: DatabaseDep, ctx: ServiceContextDep
) -> BomVersionDetail:
    return ProjectService(db).archive_version(ctx, version_id)


@bom_version_purchase_write.post(
    "/{version_id}/purchase-requests",
    response_model=ShortageConversionResult,
    status_code=status.HTTP_201_CREATED,
)
def convert_shortage_to_purchase_requests(
    version_id: str,
    payload: ShortageConversionRequest,
    db: DatabaseDep,
    ctx: ServiceContextDep,
) -> ShortageConversionResult:
    return PurchaseService(db).create_requests_from_shortage(ctx, version_id, payload)
