from __future__ import annotations

from fastapi import APIRouter, Depends, Response, status

from app.api.deps import (
    DatabaseDep,
    ServiceContextDep,
    make_protected_router,
    require_permission,
)
from app.modules.auth.permissions import PERMISSION_MATERIAL_EDIT
from app.modules.category.schemas import (
    CategoryCreate,
    CategoryUpdate,
    CategoryView,
    ParameterDefinitionCreate,
    ParameterDefinitionUpdate,
    ParameterDefinitionView,
)
from app.modules.category.service import CategoryService

read_router = make_protected_router(prefix="/categories", tags=["categories"])
write_router = APIRouter(
    prefix="/categories",
    tags=["categories"],
    dependencies=[Depends(require_permission(PERMISSION_MATERIAL_EDIT))],
)


@read_router.get("", response_model=list[CategoryView])
def list_categories(db: DatabaseDep) -> list[CategoryView]:
    return CategoryService(db).list_categories()


@read_router.get("/{category_id}", response_model=CategoryView)
def get_category(category_id: str, db: DatabaseDep) -> CategoryView:
    return CategoryService(db).get_category(category_id)


@read_router.get("/{category_id}/parameters", response_model=list[ParameterDefinitionView])
def list_parameters(category_id: str, db: DatabaseDep) -> list[ParameterDefinitionView]:
    return CategoryService(db).list_effective_definitions(category_id)


@write_router.post("", response_model=CategoryView, status_code=status.HTTP_201_CREATED)
def create_category(
    payload: CategoryCreate,
    db: DatabaseDep,
    ctx: ServiceContextDep,
) -> CategoryView:
    return CategoryService(db).create_category(ctx, payload)


@write_router.patch("/{category_id}", response_model=CategoryView)
def update_category(
    category_id: str,
    payload: CategoryUpdate,
    db: DatabaseDep,
    ctx: ServiceContextDep,
) -> CategoryView:
    return CategoryService(db).update_category(ctx, category_id, payload)


@write_router.post(
    "/{category_id}/parameters",
    response_model=ParameterDefinitionView,
    status_code=status.HTTP_201_CREATED,
)
def create_parameter(
    category_id: str,
    payload: ParameterDefinitionCreate,
    db: DatabaseDep,
    ctx: ServiceContextDep,
) -> ParameterDefinitionView:
    return CategoryService(db).create_definition(ctx, category_id, payload)


@write_router.patch(
    "/{category_id}/parameters/{definition_id}",
    response_model=ParameterDefinitionView,
)
def update_parameter(
    category_id: str,
    definition_id: str,
    payload: ParameterDefinitionUpdate,
    db: DatabaseDep,
    ctx: ServiceContextDep,
) -> ParameterDefinitionView:
    return CategoryService(db).update_definition(ctx, category_id, definition_id, payload)


@write_router.delete(
    "/{category_id}/parameters/{definition_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_parameter(
    category_id: str,
    definition_id: str,
    db: DatabaseDep,
    ctx: ServiceContextDep,
) -> Response:
    CategoryService(db).delete_definition(ctx, category_id, definition_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
