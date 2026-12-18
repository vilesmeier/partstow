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
from app.modules.project.service import ProjectService
from app.modules.purchase.service import PurchaseService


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
        if resource == "bom":
            return self._export_bom(fmt, **filters)
        if resource == "shortage":
            return self._export_shortage(fmt, **filters)
        if resource == "purchase-orders":
            return self._export_purchase_orders(fmt, **filters)
        if resource == "purchase-requests":
            return self._export_purchase_requests(fmt, **filters)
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
            "project_code",
            "bom_version",
            "bom_code",
            "receipt_item_id",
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
                item.project_code or "",
                item.bom_version or "",
                item.bom_code or "",
                item.receipt_item_id or "",
            ]
            for item in page.items
        ]
        return _build_export(headers, rows, fmt, "movements")

    def _export_bom(self, fmt: str, *, bom_version_id: str) -> ExportFile:
        version = ProjectService(self.db).get_version(bom_version_id)
        headers = [
            "bom_version_id",
            "project_code",
            "project_name",
            "bom_code",
            "bom_name",
            "version",
            "state",
            "item_id",
            "sort_order",
            "designators",
            "quantity",
            "unit",
            "quantity_scale",
            "part_id",
            "part_internal_code",
            "part_name",
            "part_manufacturer",
            "part_mpn",
            "part_base_unit",
            "raw_internal_code",
            "raw_manufacturer",
            "raw_mpn",
            "raw_name",
            "raw_package",
            "snapshot_json",
        ]
        rows: list[list[Any]] = []
        for item in version.items:
            part = item.part
            rows.append(
                [
                    version.id,
                    version.project_code,
                    version.project_name,
                    version.bom_code,
                    version.bom_name,
                    version.version,
                    version.state,
                    item.id,
                    item.sort_order,
                    item.designators or "",
                    item.quantity,
                    item.unit,
                    item.quantity_scale,
                    part.id if part else "",
                    part.internal_code if part else "",
                    part.name if part else "",
                    (part.manufacturer_name if part else None) or "",
                    (part.mpn if part else None) or "",
                    (part.base_unit if part else None) or "",
                    item.raw_internal_code or "",
                    item.raw_manufacturer or "",
                    item.raw_mpn or "",
                    item.raw_name or "",
                    item.raw_package or "",
                    (
                        json.dumps(
                            item.snapshot.model_dump(mode="json"),
                            ensure_ascii=False,
                            sort_keys=True,
                        )
                        if item.snapshot is not None
                        else ""
                    ),
                ]
            )
        return _build_export(headers, rows, fmt, "bom")

    def _export_shortage(
        self,
        fmt: str,
        *,
        bom_version_id: str,
        planned_quantity: int,
    ) -> ExportFile:
        shortage = ProjectService(self.db).get_shortage(bom_version_id, planned_quantity)
        headers = [
            "project_code",
            "project_name",
            "bom_code",
            "bom_name",
            "version",
            "state",
            "planned_quantity",
            "calculated_at",
            "row_type",
            "part_id",
            "part_internal_code",
            "part_name",
            "manufacturer",
            "mpn",
            "package",
            "base_unit",
            "quantity_scale",
            "designators",
            "raw_internal_code",
            "raw_manufacturer",
            "raw_mpn",
            "raw_name",
            "raw_package",
            "line_quantity",
            "line_unit",
            "line_quantity_scale",
            "per_unit_quantity",
            "requirement",
            "physical_stock",
            "available_stock",
            "in_transit",
            "realtime_shortage",
            "projected_shortage",
            "reason",
            "message",
        ]
        rows: list[list[Any]] = []
        for part in shortage.parts:
            rows.append(
                [
                    shortage.project_code,
                    shortage.project_name,
                    shortage.bom_code,
                    shortage.bom_name,
                    shortage.version,
                    shortage.state,
                    shortage.planned_quantity,
                    shortage.calculated_at.isoformat(),
                    "part",
                    part.part_id,
                    part.internal_code,
                    part.name,
                    part.manufacturer_name or "",
                    part.mpn or "",
                    part.package or "",
                    part.base_unit,
                    part.quantity_scale,
                    "; ".join(part.designators),
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    part.per_unit_quantity,
                    part.requirement,
                    part.physical_stock,
                    part.available_stock,
                    part.in_transit,
                    part.realtime_shortage,
                    part.projected_shortage,
                    "",
                    "",
                ]
            )
        for pending in shortage.pending:
            rows.append(
                [
                    shortage.project_code,
                    shortage.project_name,
                    shortage.bom_code,
                    shortage.bom_name,
                    shortage.version,
                    shortage.state,
                    shortage.planned_quantity,
                    shortage.calculated_at.isoformat(),
                    "pending",
                    pending.part_id or "",
                    pending.part_internal_code or "",
                    pending.part_name or "",
                    "",
                    "",
                    "",
                    pending.part_base_unit or "",
                    pending.part_quantity_scale if pending.part_quantity_scale is not None else "",
                    pending.designators or "",
                    pending.raw_internal_code or "",
                    pending.raw_manufacturer or "",
                    pending.raw_mpn or "",
                    pending.raw_name or "",
                    pending.raw_package or "",
                    pending.quantity,
                    pending.unit,
                    pending.quantity_scale,
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    pending.reason,
                    pending.message,
                ]
            )
        return _build_export(headers, rows, fmt, "shortage")

    def _export_purchase_orders(self, fmt: str, **filters: Any) -> ExportFile:
        service = PurchaseService(self.db)
        page = service.list_orders(page=self._large_page(), **filters)
        if page.total > len(page.items):
            raise DomainValidationError(
                "Purchase order export exceeds the supported single-file size",
                code="export_too_large",
            )
        headers = [
            "order_id",
            "order_no",
            "supplier_id",
            "supplier_name",
            "order_state",
            "ordered_at",
            "closed_at",
            "cancelled_at",
            "notes",
            "item_id",
            "sort_order",
            "part_id",
            "part_internal_code",
            "part_name",
            "supplier_part_id",
            "supplier_sku",
            "url",
            "qty_ordered",
            "qty_received",
            "qty_cancelled",
            "qty_pending",
            "base_unit",
            "quantity_scale",
            "allocation_sources",
            "request_ids",
        ]
        rows: list[list[Any]] = []
        for summary in page.items:
            detail = service.get_order(summary.id)
            for item in detail.items:
                source_json = json.dumps(
                    [allocation.model_dump(mode="json") for allocation in item.allocations],
                    ensure_ascii=False,
                    sort_keys=True,
                )
                request_ids = sorted(
                    {allocation.purchase_request_id for allocation in item.allocations}
                )
                rows.append(
                    [
                        detail.id,
                        detail.order_no or "",
                        detail.supplier_id,
                        detail.supplier_name,
                        detail.state,
                        detail.ordered_at.isoformat() if detail.ordered_at else "",
                        detail.closed_at.isoformat() if detail.closed_at else "",
                        detail.cancelled_at.isoformat() if detail.cancelled_at else "",
                        detail.notes or "",
                        item.id,
                        item.sort_order,
                        item.part_id,
                        item.part_internal_code,
                        item.part_name,
                        item.supplier_part_id or "",
                        item.supplier_sku or "",
                        item.url or "",
                        item.qty_ordered,
                        item.qty_received,
                        item.qty_cancelled,
                        item.qty_pending,
                        item.part_base_unit,
                        item.part_quantity_scale,
                        source_json,
                        "; ".join(request_ids),
                    ]
                )
        return _build_export(headers, rows, fmt, "purchase-orders")

    def _export_purchase_requests(self, fmt: str, **filters: Any) -> ExportFile:
        service = PurchaseService(self.db)
        page = service.list_requests(page=self._large_page(), **filters)
        if page.total > len(page.items):
            raise DomainValidationError(
                "Purchase request export exceeds the supported single-file size",
                code="export_too_large",
            )
        headers = [
            "request_id",
            "part_id",
            "part_internal_code",
            "part_name",
            "base_unit",
            "quantity_scale",
            "source_type",
            "state",
            "source_demand_qty",
            "requested_qty",
            "allocated_qty",
            "remaining_qty",
            "project_id",
            "project_code",
            "project_name",
            "bom_version_id",
            "bom_version",
            "bom_code",
            "bom_name",
            "planned_quantity",
            "basis",
            "notes",
            "confirmed_at",
            "cancelled_at",
            "created_at",
            "updated_at",
            "source_ref_json",
        ]
        rows: list[list[Any]] = []
        for item in page.items:
            rows.append(
                [
                    item.id,
                    item.part_id,
                    item.part_internal_code,
                    item.part_name,
                    item.part_base_unit,
                    item.part_quantity_scale,
                    item.source_type,
                    item.state,
                    item.source_demand_qty,
                    item.requested_qty,
                    item.allocated_qty,
                    item.remaining_qty,
                    item.project_id or "",
                    item.project_code or "",
                    item.project_name or "",
                    item.bom_version_id or "",
                    item.bom_version or "",
                    item.bom_code or "",
                    item.bom_name or "",
                    item.planned_quantity if item.planned_quantity is not None else "",
                    item.basis or "",
                    item.notes or "",
                    item.confirmed_at.isoformat() if item.confirmed_at else "",
                    item.cancelled_at.isoformat() if item.cancelled_at else "",
                    item.created_at.isoformat(),
                    item.updated_at.isoformat(),
                    (
                        json.dumps(item.source_ref, ensure_ascii=False, sort_keys=True)
                        if item.source_ref is not None
                        else ""
                    ),
                ]
            )
        return _build_export(headers, rows, fmt, "purchase-requests")
