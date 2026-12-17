from __future__ import annotations

from fastapi import Query

from app.api.deps import DatabaseDep, make_protected_router
from app.core.pagination import PageParams
from app.core.schemas import Page
from app.modules.material.part_service import PartService
from app.modules.material.schemas import PartRead
from app.modules.report.schemas import DashboardView
from app.modules.report.service import DashboardService

router = make_protected_router(prefix="", tags=["search"])


@router.get("/search", response_model=Page[PartRead])
def global_search(
    db: DatabaseDep,
    q: str = Query(min_length=1, max_length=200),
    limit: int = Query(default=10, ge=1, le=50),
) -> Page[PartRead]:
    return PartService(db).list_parts(
        page=PageParams(page=1, page_size=limit),
        q=q,
        sort="internal_code",
    )


@router.get("/dashboard", response_model=DashboardView)
def dashboard(db: DatabaseDep) -> DashboardView:
    return DashboardService(db).dashboard()
