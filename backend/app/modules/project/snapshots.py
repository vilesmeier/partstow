"""Immutable BOM item snapshots captured at version release."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.types import utcnow
from app.core.units import format_scaled
from app.models import ParameterValue, Part
from app.modules.category.service import definition_view, get_effective_definitions


def build_part_snapshot(session: Session, part_id: str) -> dict[str, Any]:
    part = session.scalar(
        select(Part)
        .options(
            joinedload(Part.category),
            joinedload(Part.manufacturer),
            selectinload(Part.parameter_values).joinedload(ParameterValue.definition),
            selectinload(Part.tags),
        )
        .where(Part.id == part_id)
    )
    if part is None:
        raise RuntimeError("BOM item references a missing part")

    values_by_definition = {value.definition_id: value for value in part.parameter_values}
    values_by_key = {value.definition.key: value for value in part.parameter_values}
    parameters: list[dict[str, Any]] = []
    for effective in get_effective_definitions(session, part.category_id):
        view = definition_view(effective)
        value = values_by_definition.get(view.id) or values_by_key.get(view.key)
        serialized: str | bool | None = None
        value_unit: str | None = None
        if value is not None:
            if view.data_type == "number":
                if value.value_number is not None and view.scale is not None:
                    serialized = format_scaled(value.value_number, view.scale)
                    value_unit = view.base_unit
            elif view.data_type == "boolean":
                serialized = value.value_bool
            elif view.data_type == "enum":
                serialized = value.value_option
            else:
                serialized = value.value_text
        parameters.append(
            {
                "definition_id": view.id,
                "key": view.key,
                "label": view.label,
                "data_type": view.data_type,
                "unit_family": view.unit_family,
                "base_unit": view.base_unit,
                "scale": view.scale,
                "value": serialized,
                "value_unit": value_unit,
                "inherited": view.inherited,
                "source_category_name": view.source_category_name,
            }
        )

    return {
        "captured_at": utcnow().isoformat(),
        "part": {
            "id": part.id,
            "internal_code": part.internal_code,
            "name": part.name,
            "category_id": part.category_id,
            "category_name": part.category.name,
            "manufacturer_id": part.manufacturer_id,
            "manufacturer_name": part.manufacturer.name if part.manufacturer else None,
            "mpn": part.mpn,
            "package": part.package,
            "description": part.description,
            "base_unit": part.base_unit,
            "quantity_scale": part.quantity_scale,
            "status": part.status,
            "tags": sorted(tag.name for tag in part.tags),
        },
        "parameters": parameters,
    }
