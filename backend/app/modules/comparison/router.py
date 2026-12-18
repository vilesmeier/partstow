from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app.api.deps import get_authenticated
from app.modules.comparison.schemas import ComparisonRequest, ComparisonResult
from app.modules.comparison.service import PartComparisonService

router = APIRouter(
    prefix="/compare",
    tags=["comparison"],
    dependencies=[Depends(get_authenticated)],
)


@router.post("/parts", response_model=ComparisonResult)
def compare_parts(payload: ComparisonRequest, request: Request) -> ComparisonResult:
    return PartComparisonService(request.app.state.database, request.app.state.settings).compare(
        part_ids=payload.part_ids,
        parameter_keys=payload.parameter_keys,
        criteria=payload.criteria,
        package=payload.package,
        min_available=payload.min_available,
    )
