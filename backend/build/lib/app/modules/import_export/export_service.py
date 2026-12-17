"""Filtered CSV/XLSX exports for parts, stock, and movements."""

from __future__ import annotations

import csv
import io
import json
from datetime import UTC, datetime
from typing import Any

from openpyxl import Workbook
from sqlalchemy import select

from app.core.config import Settings
from app.core.db import Database
from app.core.errors import DomainValidationError, NotFoundError
from app.core.pagination import PageParams
from app.core.units import format_scaled
from app.models import Category, ParameterDefinition, ParameterValue, Part
from app.modules.import_export.schemas import ImportOptions  # noqa: F401
from app.modules.inventory.service import InventoryService
from app.modules.material.part_service import PartService


class ExportFile:
    def __init__(self, content: bytes, media_type: str, filename: str) -> None:
        self.content = content
        self.media_type = media_type
        self.filename = filename


def _safe_cell(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    if value.startswith(("=", "+", "-", "@")):
        stripped = value.lstrip("+-")
        try:
            float(stripped)
        except ValueError:
            return "'" + value
    return value


def _build_export(headers: list[str], rows: list[list[Any]], fmt: str, resource: str) -> ExportFile:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    stem = f"partstow-{resource}-{stamp}"
    if fmt == "csv":
        output = io.StringIO()
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(headers)
        for row in rows:
            writer.writerow([_safe_cell(value) for value in row])
        return ExportFile(
            ("\ufeff" + output.getvalue()).encode("utf-8"),
            "text/csv; charset=utf-8",
            stem + ".csv",
        )
    if fmt == "xlsx":
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = resource
        sheet.append(headers)
        for row in rows:
            sheet.append([_safe_cell(value) for value in row])
        buffer = io.BytesIO()
        workbook.save(buffer)
        return ExportFile(
            buffer.getvalue(),
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            stem + ".xlsx",
        )
    raise DomainValidationError("format must be csv or xlsx", code="invalid_export_format")


class ExportService:
    def __init__(self, db: Database, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    def export(
        self,
        resource: str,
        fmt: str,
        filters: dict[str, Any],
    ) -> ExportFile:
        if resource == "parts":
            return self._export_parts(fmt, **filters)
        if resource == "stock":
            return self._export_stock(fmt, **filters)
        if resource == "movements":
            return self._export_movements(fmt, **filters)
        raise NotFoundError("Unknown export resource", code="export_resource_not_found")

    def _large_page(self) -> PageParams:
        return PageParams(page=1, page_size=1_000_000)

    def _export_parts(self, fmt: str, **filters: Any) -> ExportFile:
        page = PartService(self.db).list_parts(page=self._large_page(), **filters)
        if page.total > len(page.items):
            raise DomainValidationError(
                "Part export exceeds the supported single-file size",
                code="export_too_large",
            )
        ids = [part.id for part in page.items]
        descriptions: dict[str, str | None] = {}
        category_codes: dict[str, str] = {}
        parameter_map: dict[str, dict[str, str]] = {}
        if ids:
            with self.db.session() as session:
                descriptions = {
                    part_id: description
                    for part_id, description in session.execute(
                        select(Part.id, Part.description).where(Part.id.in_(ids))
                    ).all()
                }
                category_codes = {
                    category_id: code
                    for category_id, code in session.execute(
                        select(Category.id, Category.code)
                    ).all()
                }
                parameter_rows = session.execute(
                    select(
                        ParameterValue.part_id,
                        ParameterDefinition.key,
                        ParameterDefinition.data_type,
                        ParameterDefinition.scale,
                        ParameterDefinition.base_unit,
                        ParameterValue.value_text,
                        ParameterValue.value_number,
                        ParameterValue.value_bool,
                        ParameterValue.value_option,
                    )
                    .join(
                        ParameterDefinition,
                        ParameterDefinition.id == ParameterValue.definition_id,
                    )
                    .where(ParameterValue.part_id.in_(ids))
                    .order_by(ParameterValue.part_id, ParameterDefinition.key)
                ).all()
                for (
                    part_id,
                    key,
                    data_type,
                    scale,
                    base_unit,
                    value_text,
                    value_number,
                    value_bool,
                    value_option,
                ) in parameter_rows:
                    if data_type == "number":
                        value = (
                            format_scaled(value_number, scale)
                            if value_number is not None and scale is not None
                            else ""
                        )
                        if base_unit:
                            value += f" {base_unit}"
                    elif data_type == "boolean":
                        value = "true" if value_bool else ("false" if value_bool is False else "")
                    elif data_type == "enum":
                        value = value_option or ""
                    else:
                        value = value_text or ""
                    parameter_map.setdefault(part_id, {})[key] = value
        headers = [
            "internal_code",
            "name",
            "category_code",
            "category_path",
            "manufacturer",
            "mpn",
            "package",
            "description",
            "base_unit",
            "quantity_scale",
            "min_stock",
            "status",
            "tags",
            "parameters",
            "available_stock",
            "physical_stock",
            "stock_status",
            "updated_at",
        ]
        rows = []
        for part in page.items:
            rows.append(
                [
                    part.internal_code,
                    part.name,
                    category_codes.get(part.category_id, ""),
                    " / ".join(part.category_path),
                    part.manufacturer_name or "",
                    part.mpn or "",
                    part.package or "",
                    descriptions.get(part.id) or "",
                    part.base_unit,
                    part.quantity_scale,
                    part.min_stock or "",
                    part.status,
                    "; ".join(part.tags),
                    json.dumps(
                        parameter_map.get(part.id, {}),
                        ensure_ascii=False,
                        sort_keys=True,
                    ),
                    part.available_stock,
                    part.physical_stock,
                    part.stock_status,
                    part.updated_at.isoformat(),
                ]
            )
        return _build_export(headers, rows, fmt, "parts")

    def _export_stock(self, fmt: str, **filters: Any) -> ExportFile:
        page = InventoryService(self.db).list_stock(page=self._large_page(), **filters)
        if page.total > len(page.items):
            raise DomainValidationError(
                "Stock export exceeds the supported single-file size",
                code="export_too_large",
            )
        headers = [
            "internal_code",
            "part_name",
            "lot_code",
            "external_lot",
            "location_code",
            "location_name",
            "location_availability",
            "quantity",
            "base_unit",
            "quantity_scale",
            "revision",
            "updated_at",
        ]
        rows = [
            [
                item.part_internal_code,
                item.part_name,
                item.lot_code,
                item.external_lot or "",
                item.location_code,
                item.location_name,
                item.location_availability,
                item.quantity,
                item.base_unit,
                item.quantity_scale,
                item.revision,
                item.updated_at.isoformat(),
            ]
            for item in page.items
        ]
        return _build_export(headers, rows, fmt, "stock")

    def _export_movements(self, fmt: str, **filters: Any) -> ExportFile:
        page = InventoryService(self.db).list_movements(page=self._large_page(), **filters)
        if page.total > len(page.items):
            raise DomainValidationError(
                "Movement export exceeds the supported single-file size",
                code="export_too_large",
            )
        headers = [
            "occurred_at",
            "type",
            "internal_code",
            "part_name",
            "lot_code",
            "location_code",
            "location_name",
            "location_availability",
            "delta_qty",
            "before_qty",
            "after_qty",
            "base_unit",
            "quantity_scale",
            "actor",
            "reason",
            "group_id",
            "reversal_of_id",
            "import_job_id",
            "import_row_number",
        ]
        rows = [
            [
                item.occurred_at.isoformat(),
                item.type,
                item.part_internal_code,
                item.part_name,
                item.lot_code,
                item.location_code,
                item.location_name,
                item.location_availability,
                item.delta_qty,
                item.before_qty,
                item.after_qty,
                item.base_unit,
                item.quantity_scale,
                item.actor_username or "",
                item.reason or "",
                item.group_id,
                item.reversal_of_id or "",
                item.import_job_id or "",
                item.import_row_number if item.import_row_number is not None else "",
            ]
            for item in page.items
        ]
        return _build_export(headers, rows, fmt, "movements")
