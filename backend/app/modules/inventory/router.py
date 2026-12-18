from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Header, Query

from app.api.deps import (
    DatabaseDep,
    PageDep,
    ServiceContextDep,
    make_protected_router,
    require_permission,
)
from app.core.schemas import Page
from app.modules.auth.permissions import (
    PERMISSION_INVENTORY_WRITE,
    PERMISSION_MATERIAL_EDIT,
)
from app.modules.inventory.schemas import (
    AdjustRequest,
    AdjustResponse,
    IssueRequest,
    IssueResponse,
    LocationCreate,
    LocationUpdate,
    LocationView,
    LotView,
    MovementView,
    ReceiveRequest,
    ReceiveResponse,
    ReverseRequest,
    ReverseResponse,
    StockItemView,
    TransferRequest,
    TransferResponse,
)
from app.modules.inventory.service import InventoryService, LocationService

read_router = make_protected_router(prefix="", tags=["inventory"])
location_write = APIRouter(
    prefix="/locations",
    tags=["inventory"],
    dependencies=[Depends(require_permission(PERMISSION_MATERIAL_EDIT))],
)
lot_write = APIRouter(
    prefix="/lots",
    tags=["inventory"],
    dependencies=[Depends(require_permission(PERMISSION_MATERIAL_EDIT))],
)
inventory_write = APIRouter(
    prefix="/inventory",
    tags=["inventory"],
    dependencies=[Depends(require_permission(PERMISSION_INVENTORY_WRITE))],
)


@read_router.get("/locations", response_model=list[LocationView])
def list_locations(db: DatabaseDep) -> list[LocationView]:
    return LocationService(db).list_locations()


@read_router.get("/locations/{location_id}", response_model=LocationView)
def get_location(location_id: str, db: DatabaseDep) -> LocationView:
    return LocationService(db).get_location(location_id)


@location_write.post("", response_model=LocationView, status_code=201)
def create_location(
    payload: LocationCreate, db: DatabaseDep, ctx: ServiceContextDep
) -> LocationView:
    return LocationService(db).create_location(ctx, payload)


@location_write.patch("/{location_id}", response_model=LocationView)
def update_location(
    location_id: str,
    payload: LocationUpdate,
    db: DatabaseDep,
    ctx: ServiceContextDep,
) -> LocationView:
    return LocationService(db).update_location(ctx, location_id, payload)


@read_router.get("/lots", response_model=Page[LotView])
def list_lots(
    db: DatabaseDep,
    page: PageDep,
    part_id: str | None = Query(default=None, max_length=36),
    status_filter: str | None = Query(default=None, alias="status", max_length=16),
    q: str | None = Query(default=None, max_length=200),
    sort: str | None = Query(default=None, max_length=40),
) -> Page[LotView]:
    return InventoryService(db).list_lots(
        page=page, part_id=part_id, status=status_filter, q=q, sort=sort
    )


@read_router.get("/lots/{lot_id}", response_model=LotView)
def get_lot(lot_id: str, db: DatabaseDep) -> LotView:
    return InventoryService(db).get_lot(lot_id)


@lot_write.post("/{lot_id}/archive", response_model=LotView)
def archive_lot(lot_id: str, db: DatabaseDep, ctx: ServiceContextDep) -> LotView:
    return InventoryService(db).archive_lot(ctx, lot_id)


@read_router.get("/stock", response_model=Page[StockItemView])
def list_stock(
    db: DatabaseDep,
    page: PageDep,
    part_id: str | None = Query(default=None, max_length=36),
    location_id: str | None = Query(default=None, max_length=36),
    lot_id: str | None = Query(default=None, max_length=36),
    availability: str | None = Query(default=None, max_length=16),
    include_zero: bool = Query(default=True),
    q: str | None = Query(default=None, max_length=200),
    sort: str | None = Query(default=None, max_length=40),
) -> Page[StockItemView]:
    return InventoryService(db).list_stock(
        page=page,
        part_id=part_id,
        location_id=location_id,
        lot_id=lot_id,
        availability=availability,
        include_zero=include_zero,
        q=q,
        sort=sort,
    )


@read_router.get("/stock/{stock_item_id}", response_model=StockItemView)
def get_stock_item(stock_item_id: str, db: DatabaseDep) -> StockItemView:
    return InventoryService(db).get_stock_item(stock_item_id)


@read_router.get("/movements", response_model=Page[MovementView])
def list_movements(
    db: DatabaseDep,
    page: PageDep,
    part_id: str | None = Query(default=None, max_length=36),
    lot_id: str | None = Query(default=None, max_length=36),
    location_id: str | None = Query(default=None, max_length=36),
    actor_id: str | None = Query(default=None, max_length=36),
    movement_type: str | None = Query(default=None, alias="type", max_length=32),
    group_id: str | None = Query(default=None, max_length=36),
    project_id: str | None = Query(default=None, max_length=36),
    bom_version_id: str | None = Query(default=None, max_length=36),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    sort: str | None = Query(default=None, max_length=40),
) -> Page[MovementView]:
    return InventoryService(db).list_movements(
        page=page,
        part_id=part_id,
        lot_id=lot_id,
        location_id=location_id,
        actor_id=actor_id,
        movement_type=movement_type,
        group_id=group_id,
        project_id=project_id,
        bom_version_id=bom_version_id,
        date_from=date_from,
        date_to=date_to,
        sort=sort,
    )


@read_router.get("/movements/{movement_id}", response_model=MovementView)
def get_movement(movement_id: str, db: DatabaseDep) -> MovementView:
    return InventoryService(db).get_movement(movement_id)


@inventory_write.post("/receive", response_model=ReceiveResponse)
def receive_stock(
    payload: ReceiveRequest,
    db: DatabaseDep,
    ctx: ServiceContextDep,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=200),
) -> ReceiveResponse:
    return InventoryService(db).receive(ctx, payload, idempotency_key=idempotency_key)


@inventory_write.post("/issue", response_model=IssueResponse)
def issue_stock(
    payload: IssueRequest,
    db: DatabaseDep,
    ctx: ServiceContextDep,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=200),
) -> IssueResponse:
    return InventoryService(db).issue(ctx, payload, idempotency_key=idempotency_key)


@inventory_write.post("/transfer", response_model=TransferResponse)
def transfer_stock(
    payload: TransferRequest,
    db: DatabaseDep,
    ctx: ServiceContextDep,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=200),
) -> TransferResponse:
    return InventoryService(db).transfer(ctx, payload, idempotency_key=idempotency_key)


@inventory_write.post("/adjust", response_model=AdjustResponse)
def adjust_stock(
    payload: AdjustRequest,
    db: DatabaseDep,
    ctx: ServiceContextDep,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=200),
) -> AdjustResponse:
    return InventoryService(db).adjust(ctx, payload, idempotency_key=idempotency_key)


@inventory_write.post("/reverse", response_model=ReverseResponse)
def reverse_movement(
    payload: ReverseRequest,
    db: DatabaseDep,
    ctx: ServiceContextDep,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=200),
) -> ReverseResponse:
    return InventoryService(db).reverse(ctx, payload, idempotency_key=idempotency_key)
