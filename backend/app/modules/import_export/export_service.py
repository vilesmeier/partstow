"""Filtered CSV/XLSX exports for parts, stock, and movements."""

from __future__ import annotations

import csv
import io
import json
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from openpyxl import Workbook
from sqlalchemy import select

from app.core.config import Settings
from app.core.db import Database
from app.core.errors import DomainValidationError, NotFoundError
from app.core.pagination import PageParams
from app.core.units import convert_inventory_decimal, format_scaled
from app.models import BomItem, Category, ParameterDefinition, ParameterValue, Part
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
        if resource == "bom-hierarchy":
            return self._export_bom_exploded(fmt, **filters)
        if resource == "bom-exploded":
            return self._export_bom_leaves(fmt, **filters)
        if resource == "bom-aggregate":
            return self._export_bom_aggregate(fmt, **filters)
        if resource == "bom-diff":
            return self._export_bom_diff(fmt, **filters)
        if resource == "where-used":
            return self._export_where_used(fmt, **filters)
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
        service = ProjectService(self.db)
        version = service.get_version(bom_version_id)
        bom = service.get_bom(version.bom_id)
        headers = [
            "bom_version_id",
            "project_code",
            "project_name",
            "bom_code",
            "bom_name",
            "bom_type",
            "bom_status",
            "bom_description",
            "maintainer",
            "current_bom_version",
            "version",
            "state",
            "version_note",
            "previous_version",
            "version_design_revision",
            "version_revision",
            "doc_url",
            "bom_design_revision",
            "bom_pcb_revision",
            "bom_git_url",
            "bom_eda_url",
            "bom_doc_url",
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
            "raw_description",
            "raw_supplier",
            "raw_supplier_sku",
            "snapshot_json",
            "dnp",
            "enabled",
            "note",
            "source",
            "line_no",
            "origin_item_id",
            "designator_count",
            "designator_list",
            "is_subassembly",
            "child_bom_version_id",
            "child_bom_code",
            "child_bom_name",
            "child_bom_version",
            "child_bom_state",
            "child_snapshot_json",
        ]
        rows: list[list[Any]] = []
        for item in version.items:
            part = item.part
            child = item.child_version
            rows.append(
                [
                    version.id,
                    version.project_code,
                    version.project_name,
                    version.bom_code,
                    version.bom_name,
                    bom.bom_type,
                    bom.status,
                    bom.description or "",
                    bom.maintainer_username or "",
                    bom.current_version or "",
                    version.version,
                    version.state,
                    version.note or "",
                    version.previous_version or "",
                    version.design_revision or "",
                    version.revision,
                    version.doc_url or "",
                    bom.design_revision or "",
                    bom.pcb_revision or "",
                    bom.git_url or "",
                    bom.eda_url or "",
                    bom.doc_url or "",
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
                    item.raw_description or "",
                    item.raw_supplier or "",
                    item.raw_supplier_sku or "",
                    (
                        json.dumps(
                            item.snapshot.model_dump(mode="json"),
                            ensure_ascii=False,
                            sort_keys=True,
                        )
                        if item.snapshot is not None
                        else ""
                    ),
                    item.dnp,
                    item.enabled,
                    item.note or "",
                    item.source or "",
                    item.line_no if item.line_no is not None else "",
                    item.origin_item_id or "",
                    item.designator_count,
                    "; ".join(item.designator_list),
                    item.child_bom_version_id is not None,
                    item.child_bom_version_id or "",
                    child.bom_code if child else "",
                    child.bom_name if child else "",
                    child.version if child else "",
                    child.state if child else "",
                    (
                        json.dumps(
                            item.child_snapshot.model_dump(mode="json"),
                            ensure_ascii=False,
                            sort_keys=True,
                        )
                        if item.child_snapshot is not None
                        else ""
                    ),
                ]
            )
        return _build_export(headers, rows, fmt, "bom")

    def _export_bom_exploded(self, fmt: str, *, bom_version_id: str) -> ExportFile:
        service = ProjectService(self.db)
        root = service.get_version(bom_version_id)
        headers = [
            "root_bom_version_id",
            "project_id",
            "project_code",
            "project_name",
            "root_bom_id",
            "root_bom_code",
            "root_bom_name",
            "root_version",
            "root_state",
            "level",
            "path_bom_versions",
            "path_designators",
            "source_bom_version_id",
            "source_bom_id",
            "source_bom_code",
            "source_bom_name",
            "source_bom_version",
            "source_bom_state",
            "item_id",
            "sort_order",
            "designators",
            "designator_count",
            "quantity",
            "unit",
            "quantity_scale",
            "dnp",
            "item_type",
            "child_bom_version_id",
            "child_bom_code",
            "child_bom_name",
            "child_bom_version",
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
            "raw_description",
            "raw_supplier",
            "raw_supplier_sku",
            "enabled",
            "source",
            "line_no",
            "origin_item_id",
            "per_root_quantity",
            "note",
        ]
        rows: list[list[Any]] = []
        version_cache: dict[str, Any] = {root.id: root}

        def load_version(version_id: str) -> Any:
            if version_id not in version_cache:
                version_cache[version_id] = service.get_version(version_id)
            return version_cache[version_id]

        def walk(
            source: Any,
            *,
            level: int,
            parent_labels: list[str],
            parent_designators: list[str],
            multiplier: Decimal,
            visited: set[str],
        ) -> None:
            for item in source.items:
                label = f"{source.bom_code}@{source.version}"
                path_labels = [*parent_labels, label]
                path_designators = [*parent_designators, item.designators or ""]
                note = ""
                per_root = ""
                if item.child_bom_version_id is not None:
                    item_type = "subassembly"
                    child = item.child_version
                    if child is not None and item.child_bom_version_id in visited:
                        note = "subassembly_cycle"
                    elif child is not None and child.state not in {"released", "archived"}:
                        note = "child_bom_version_not_locked"
                    elif child is not None and level >= 32:
                        note = "subassembly_depth_exceeded"
                    elif child is not None:
                        child_qty = Decimal(item.quantity).scaleb(-item.quantity_scale)
                        walk(
                            load_version(item.child_bom_version_id),
                            level=level + 1,
                            parent_labels=path_labels,
                            parent_designators=path_designators,
                            multiplier=multiplier * child_qty,
                            visited=visited | {item.child_bom_version_id},
                        )
                elif item.part is not None:
                    item_type = "part"
                    quantity = Decimal(item.quantity).scaleb(-item.quantity_scale)
                    try:
                        converted = convert_inventory_decimal(
                            quantity, item.unit, item.part.base_unit
                        )
                        per_root = format(converted * multiplier, "f")
                    except ValueError:
                        note = "unit_incompatible"
                else:
                    item_type = "unmatched"
                part = item.part
                child = item.child_version
                rows.append(
                    [
                        root.id,
                        root.project_id,
                        root.project_code,
                        root.project_name,
                        root.bom_id,
                        root.bom_code,
                        root.bom_name,
                        root.version,
                        root.state,
                        level,
                        " > ".join(path_labels),
                        " > ".join(path_designators),
                        source.id,
                        source.bom_id,
                        source.bom_code,
                        source.bom_name,
                        source.version,
                        source.state,
                        item.id,
                        item.sort_order,
                        item.designators or "",
                        item.designator_count,
                        item.quantity,
                        item.unit,
                        item.quantity_scale,
                        item.dnp,
                        item_type,
                        item.child_bom_version_id or "",
                        child.bom_code if child else "",
                        child.bom_name if child else "",
                        child.version if child else "",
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
                        item.raw_description or "",
                        item.raw_supplier or "",
                        item.raw_supplier_sku or "",
                        item.enabled,
                        item.source or "",
                        item.line_no if item.line_no is not None else "",
                        item.origin_item_id or "",
                        per_root,
                        note,
                    ]
                )

        walk(
            root,
            level=1,
            parent_labels=[],
            parent_designators=[],
            multiplier=Decimal(1),
            visited={root.id},
        )
        return _build_export(headers, rows, fmt, "bom-exploded")

    def _export_bom_leaves(
        self,
        fmt: str,
        *,
        bom_version_id: str,
        planned_quantity: int,
    ) -> ExportFile:
        shortage = ProjectService(self.db).get_shortage(bom_version_id, planned_quantity)
        leaf_ids = {source.leaf_bom_item_id for part in shortage.parts for source in part.sources}
        leaf_items: dict[str, BomItem] = {}
        if leaf_ids:
            with self.db.session() as session:
                leaf_items = {
                    item.id: item
                    for item in session.scalars(
                        select(BomItem).where(BomItem.id.in_(sorted(leaf_ids)))
                    ).all()
                }
        headers = [
            "root_bom_version_id",
            "project_code",
            "project_name",
            "bom_code",
            "bom_name",
            "version",
            "state",
            "planned_quantity",
            "calculated_at",
            "row_type",
            "level",
            "path_bom_versions",
            "path_designators",
            "source_bom_version_id",
            "source_bom_code",
            "source_bom_version",
            "bom_item_id",
            "designators",
            "quantity",
            "quantity_scale",
            "unit",
            "dnp",
            "enabled",
            "raw_internal_code",
            "raw_manufacturer",
            "raw_mpn",
            "raw_name",
            "raw_package",
            "raw_description",
            "raw_supplier",
            "raw_supplier_sku",
            "part_id",
            "part_internal_code",
            "part_name",
            "manufacturer",
            "part_mpn",
            "part_base_unit",
            "part_quantity_scale",
            "root_multiplier",
            "source_per_unit_quantity",
            "source_requirement",
            "part_per_unit_quantity",
            "part_requirement",
            "available_stock",
            "in_transit",
            "realtime_shortage",
            "projected_shortage",
            "reason",
            "message",
        ]
        rows: list[list[Any]] = []
        calculated_at = shortage.calculated_at.isoformat()
        for part in shortage.parts:
            for source in part.sources:
                leaf_step = source.path[-1]
                leaf_item = leaf_items.get(leaf_step.bom_item_id)
                source_requirement = Decimal(source.per_unit_quantity) * planned_quantity
                rows.append(
                    [
                        shortage.bom_version_id,
                        shortage.project_code,
                        shortage.project_name,
                        shortage.bom_code,
                        shortage.bom_name,
                        shortage.version,
                        shortage.state,
                        planned_quantity,
                        calculated_at,
                        "part",
                        source.level,
                        " > ".join(f"{step.bom_code}@{step.version}" for step in source.path),
                        " > ".join(step.designators or "" for step in source.path),
                        leaf_step.bom_version_id,
                        leaf_step.bom_code,
                        leaf_step.version,
                        leaf_step.bom_item_id,
                        leaf_item.designators if leaf_item else leaf_step.designators or "",
                        (
                            format_scaled(leaf_item.quantity, leaf_item.quantity_scale)
                            if leaf_item
                            else leaf_step.quantity
                        ),
                        leaf_item.quantity_scale if leaf_item else leaf_step.quantity_scale,
                        leaf_item.unit if leaf_item else leaf_step.unit,
                        leaf_item.dnp if leaf_item else leaf_step.dnp,
                        leaf_item.enabled if leaf_item else leaf_step.enabled,
                        (leaf_item.raw_internal_code if leaf_item else None) or "",
                        (leaf_item.raw_manufacturer if leaf_item else None) or "",
                        (leaf_item.raw_mpn if leaf_item else None) or "",
                        (leaf_item.raw_name if leaf_item else None) or "",
                        (leaf_item.raw_package if leaf_item else None) or "",
                        (leaf_item.raw_description if leaf_item else None) or "",
                        (leaf_item.raw_supplier if leaf_item else None) or "",
                        (leaf_item.raw_supplier_sku if leaf_item else None) or "",
                        part.part_id,
                        part.internal_code,
                        part.name,
                        part.manufacturer_name or "",
                        part.mpn or "",
                        part.base_unit,
                        part.quantity_scale,
                        source.root_multiplier,
                        source.per_unit_quantity,
                        format(source_requirement, "f"),
                        part.per_unit_quantity,
                        part.requirement,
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
                    shortage.bom_version_id,
                    shortage.project_code,
                    shortage.project_name,
                    shortage.bom_code,
                    shortage.bom_name,
                    shortage.version,
                    shortage.state,
                    planned_quantity,
                    calculated_at,
                    "pending",
                    len(pending.path),
                    " > ".join(f"{step.bom_code}@{step.version}" for step in pending.path),
                    " > ".join(step.designators or "" for step in pending.path),
                    pending.path[-1].bom_version_id if pending.path else "",
                    pending.path[-1].bom_code if pending.path else "",
                    pending.path[-1].version if pending.path else "",
                    pending.bom_item_id,
                    pending.designators or "",
                    pending.quantity,
                    pending.quantity_scale,
                    pending.unit,
                    bool(pending.path[-1].dnp) if pending.path else False,
                    bool(pending.path[-1].enabled) if pending.path else True,
                    pending.raw_internal_code or "",
                    pending.raw_manufacturer or "",
                    pending.raw_mpn or "",
                    pending.raw_name or "",
                    pending.raw_package or "",
                    "",
                    "",
                    "",
                    pending.part_id or "",
                    pending.part_internal_code or "",
                    pending.part_name or "",
                    "",
                    "",
                    pending.part_base_unit or "",
                    pending.part_quantity_scale or "",
                    "",
                    "",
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
        return _build_export(headers, rows, fmt, "bom-exploded")

    def _export_bom_aggregate(
        self,
        fmt: str,
        *,
        bom_version_id: str,
        planned_quantity: int,
    ) -> ExportFile:
        shortage = ProjectService(self.db).get_shortage(bom_version_id, planned_quantity)
        headers = [
            "root_bom_version_id",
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
            "requirement",
            "per_unit_quantity",
            "physical_stock",
            "available_stock",
            "in_transit",
            "realtime_shortage",
            "projected_shortage",
            "designators",
            "source_count",
            "reason",
            "message",
        ]
        rows: list[list[Any]] = []
        calculated_at = shortage.calculated_at.isoformat()
        for part in shortage.parts:
            rows.append(
                [
                    shortage.bom_version_id,
                    shortage.project_code,
                    shortage.project_name,
                    shortage.bom_code,
                    shortage.bom_name,
                    shortage.version,
                    shortage.state,
                    planned_quantity,
                    calculated_at,
                    "part",
                    part.part_id,
                    part.internal_code,
                    part.name,
                    part.manufacturer_name or "",
                    part.mpn or "",
                    part.package or "",
                    part.base_unit,
                    part.quantity_scale,
                    part.requirement,
                    part.per_unit_quantity,
                    part.physical_stock,
                    part.available_stock,
                    part.in_transit,
                    part.realtime_shortage,
                    part.projected_shortage,
                    "; ".join(part.designators),
                    len(part.sources),
                    "",
                    "",
                ]
            )
        for pending in shortage.pending:
            rows.append(
                [
                    shortage.bom_version_id,
                    shortage.project_code,
                    shortage.project_name,
                    shortage.bom_code,
                    shortage.bom_name,
                    shortage.version,
                    shortage.state,
                    planned_quantity,
                    calculated_at,
                    "pending",
                    pending.part_id or "",
                    pending.part_internal_code or "",
                    pending.part_name or "",
                    "",
                    pending.raw_mpn or "",
                    pending.raw_package or "",
                    pending.part_base_unit or "",
                    pending.part_quantity_scale or "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    pending.designators or "",
                    1,
                    pending.reason,
                    pending.message,
                ]
            )
        return _build_export(headers, rows, fmt, "bom-aggregate")

    def _export_bom_diff(
        self,
        fmt: str,
        *,
        bom_version_id: str,
        other_version_id: str,
        planned_quantity: int,
    ) -> ExportFile:
        diff = ProjectService(self.db).get_version_diff(
            bom_version_id, other_version_id, planned_quantity
        )
        headers = [
            "base_bom_version_id",
            "base_version",
            "other_bom_version_id",
            "other_version",
            "base_bom_code",
            "other_bom_code",
            "project_code",
            "planned_quantity",
            "compared_at",
            "row_type",
            "change_type",
            "changed_fields",
            "base_designators",
            "base_part_internal_code",
            "base_part_name",
            "base_quantity",
            "base_unit",
            "base_dnp",
            "base_enabled",
            "base_child_bom_version_id",
            "other_designators",
            "other_part_internal_code",
            "other_part_name",
            "other_quantity",
            "other_unit",
            "other_dnp",
            "other_enabled",
            "other_child_bom_version_id",
            "base_requirement",
            "other_requirement",
            "delta_requirement",
            "base_realtime_shortage",
            "other_realtime_shortage",
            "base_projected_shortage",
            "other_projected_shortage",
            "new_shortage",
            "detail_json",
        ]
        rows: list[list[Any]] = []
        compared_at = diff.compared_at.isoformat()

        def detail(change_type: str, base: Any, other: Any) -> list[Any]:
            return [
                diff.base_version_id,
                diff.base_version,
                diff.other_version_id,
                diff.other_version,
                diff.base_bom_code,
                diff.other_bom_code,
                diff.project_code,
                diff.planned_quantity,
                compared_at,
                "line",
                change_type,
                "",
                base.designators if base is not None else "",
                base.part.internal_code if base is not None and base.part else "",
                base.part.name if base is not None and base.part else "",
                base.quantity if base is not None else "",
                base.unit if base is not None else "",
                base.dnp if base is not None else "",
                base.enabled if base is not None else "",
                (base.child_bom_version_id or "") if base is not None else "",
                other.designators if other is not None else "",
                other.part.internal_code if other is not None and other.part else "",
                other.part.name if other is not None and other.part else "",
                other.quantity if other is not None else "",
                other.unit if other is not None else "",
                other.dnp if other is not None else "",
                other.enabled if other is not None else "",
                (other.child_bom_version_id or "") if other is not None else "",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
            ]

        for change in diff.changes:
            row = detail(change.change_type, change.base, change.other)
            row[11] = ", ".join(change.changed_fields)
            rows.append(row)
        if diff.impact is not None:
            for part in diff.impact.parts:
                rows.append(
                    [
                        diff.base_version_id,
                        diff.base_version,
                        diff.other_version_id,
                        diff.other_version,
                        diff.base_bom_code,
                        diff.other_bom_code,
                        diff.project_code,
                        diff.planned_quantity,
                        compared_at,
                        "requirement",
                        part.change,
                        "",
                        "",
                        part.internal_code,
                        part.name,
                        "",
                        "",
                        "",
                        "",
                        "",
                        "",
                        part.internal_code,
                        part.name,
                        "",
                        "",
                        "",
                        "",
                        "",
                        part.base_requirement,
                        part.other_requirement,
                        part.delta_requirement,
                        part.base_realtime_shortage,
                        part.other_realtime_shortage,
                        part.base_projected_shortage,
                        part.other_projected_shortage,
                        part.new_shortage,
                        json.dumps(
                            part.model_dump(mode="json"),
                            ensure_ascii=False,
                            sort_keys=True,
                        ),
                    ]
                )
            for reference in diff.impact.parent_references:
                rows.append(
                    [
                        diff.base_version_id,
                        diff.base_version,
                        diff.other_version_id,
                        diff.other_version,
                        diff.base_bom_code,
                        diff.other_bom_code,
                        diff.project_code,
                        diff.planned_quantity,
                        compared_at,
                        "parent_reference",
                        "changed",
                        "",
                        "",
                        "",
                        "",
                        "",
                        "",
                        "",
                        "",
                        "",
                        "",
                        "",
                        "",
                        "",
                        "",
                        "",
                        "",
                        "",
                        "",
                        "",
                        "",
                        "",
                        "",
                        "",
                        "",
                        "",
                        json.dumps(
                            reference.model_dump(mode="json"),
                            ensure_ascii=False,
                            sort_keys=True,
                        ),
                    ]
                )
            for request in diff.impact.purchase_requests:
                rows.append(
                    [
                        diff.base_version_id,
                        diff.base_version,
                        diff.other_version_id,
                        diff.other_version,
                        diff.base_bom_code,
                        diff.other_bom_code,
                        diff.project_code,
                        diff.planned_quantity,
                        compared_at,
                        "purchase_request",
                        request.state,
                        "",
                        "",
                        "",
                        "",
                        "",
                        "",
                        "",
                        "",
                        "",
                        "",
                        request.part_internal_code,
                        request.part_name,
                        "",
                        "",
                        "",
                        "",
                        "",
                        "",
                        "",
                        "",
                        "",
                        "",
                        "",
                        "",
                        request.source_type,
                        json.dumps(
                            request.model_dump(mode="json"),
                            ensure_ascii=False,
                            sort_keys=True,
                        ),
                    ]
                )
        return _build_export(headers, rows, fmt, "bom-diff")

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
            "multi_level",
            "dnp",
            "sources_json",
            "path",
        ]
        rows: list[list[Any]] = []

        def path_label(path: list[Any]) -> str:
            return " > ".join(
                f"{step.project_code}/{step.bom_code}@{step.version}[{step.designators or ''}]"
                for step in path
            )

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
                    shortage.is_multi_level,
                    False,
                    json.dumps(
                        [source.model_dump(mode="json") for source in part.sources],
                        ensure_ascii=False,
                        sort_keys=True,
                    ),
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
                    shortage.is_multi_level,
                    False,
                    "",
                    path_label(pending.path),
                ]
            )
        for excluded in shortage.excluded:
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
                    "excluded",
                    excluded.part_id or "",
                    excluded.part_internal_code or "",
                    excluded.part_name or "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    excluded.designators or "",
                    excluded.raw_internal_code or "",
                    excluded.raw_manufacturer or "",
                    excluded.raw_mpn or "",
                    excluded.raw_name or "",
                    excluded.raw_package or "",
                    excluded.quantity,
                    excluded.unit,
                    excluded.quantity_scale,
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    excluded.reason,
                    excluded.message,
                    shortage.is_multi_level,
                    True,
                    "",
                    path_label(excluded.path),
                ]
            )
        return _build_export(headers, rows, fmt, "shortage")

    def _export_where_used(
        self,
        fmt: str,
        *,
        part_id: str,
        project_id: str | None = None,
        bom_id: str | None = None,
        state: str | None = None,
        bom_type: str | None = None,
        version_scope: str | None = None,
        reference_scope: str | None = None,
        include_subassemblies: bool = True,
    ) -> ExportFile:
        page = ProjectService(self.db).where_used(
            part_id,
            page=self._large_page(),
            project_id=project_id,
            bom_id=bom_id,
            state=state,
            bom_type=bom_type,
            version_scope=version_scope,
            reference_scope=reference_scope,
            include_subassemblies=include_subassemblies,
        )
        if page.total > len(page.items):
            raise DomainValidationError(
                "Where-used export exceeds the supported single-file size",
                code="export_too_large",
            )
        headers = [
            "part_id",
            "part_internal_code",
            "part_name",
            "base_unit",
            "quantity_scale",
            "project_id",
            "project_code",
            "project_name",
            "bom_id",
            "bom_code",
            "bom_name",
            "bom_type",
            "bom_version_id",
            "version",
            "state",
            "is_current_version",
            "bom_item_id",
            "designators",
            "quantity",
            "unit",
            "dnp",
            "enabled",
            "direct",
            "level",
            "per_root_quantity",
            "quantity_issue",
            "path_bom_versions",
            "path_designators",
            "path_json",
        ]
        rows: list[list[Any]] = []
        for entry in page.items:
            rows.append(
                [
                    entry.part_id,
                    entry.internal_code,
                    entry.name,
                    entry.base_unit,
                    entry.quantity_scale,
                    entry.project_id,
                    entry.project_code,
                    entry.project_name,
                    entry.bom_id,
                    entry.bom_code,
                    entry.bom_name,
                    entry.bom_type,
                    entry.bom_version_id,
                    entry.version,
                    entry.state,
                    entry.is_current_version,
                    entry.bom_item_id,
                    entry.designators or "",
                    entry.quantity,
                    entry.unit,
                    entry.dnp,
                    entry.enabled,
                    entry.direct,
                    entry.level,
                    entry.per_root_quantity or "",
                    entry.quantity_issue or "",
                    " > ".join(f"{step.bom_code}@{step.version}" for step in entry.path),
                    " > ".join(step.designators or "" for step in entry.path),
                    json.dumps(
                        [step.model_dump(mode="json") for step in entry.path],
                        ensure_ascii=False,
                        sort_keys=True,
                    ),
                ]
            )
        return _build_export(headers, rows, fmt, "where-used")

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
