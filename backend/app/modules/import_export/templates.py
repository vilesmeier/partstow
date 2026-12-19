"""Field-mapping presets for BOM imports (built-in and saved templates)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.context import ServiceContext
from app.core.db import Database
from app.core.errors import ConflictError, DomainValidationError, NotFoundError
from app.models import ImportTemplate
from app.modules.audit.service import record_audit
from app.modules.import_export.fields import BOM_FIELDS
from app.modules.import_export.schemas import ImportTemplateCreate, ImportTemplateView
from app.modules.material.service import _clean_text, _flush

BUILTIN_BOM_TEMPLATES: tuple[dict[str, Any], ...] = (
    {
        "id": "builtin:altium",
        "name": "Altium Designer",
        "description": (
            "Altium Designer 常见 BOM 列（Designator/Comment/Description/Footprint/"
            "Quantity/Manufacturer 1/Manufacturer Part Number 1/DNP 等）"
        ),
        "mapping": {
            "Designator": "designators",
            "Comment": "name",
            "Description": "raw_description",
            "Footprint": "package",
            "Quantity": "quantity",
            "Manufacturer 1": "manufacturer",
            "Manufacturer Part Number 1": "mpn",
            "Supplier 1": "supplier",
            "Supplier Part Number 1": "supplier_sku",
            "DNP": "dnp",
            "Internal Code": "internal_code",
            "Note": "note",
            "Unit": "unit",
        },
    },
    {
        "id": "builtin:kicad",
        "name": "KiCad",
        "description": "KiCad 常见 BOM 列（Reference/Value/Footprint/Qty/DNP/MPN/Manufacturer 等）",
        "mapping": {
            "Reference": "designators",
            "Value": "name",
            "Description": "raw_description",
            "Footprint": "package",
            "Qty": "quantity",
            "DNP": "dnp",
            "MPN": "mpn",
            "Manufacturer": "manufacturer",
            "Supplier": "supplier",
            "Supplier Part Number": "supplier_sku",
            "Internal Code": "internal_code",
            "Unit": "unit",
        },
    },
    {
        "id": "builtin:partstow",
        "name": "PartStow 标准 BOM",
        "description": (
            "PartStow 标准 BOM 列（内部编号/名称/位号/封装/数量/单位/制造商/MPN/"
            "供应商/供应商料号/DNP 等）"
        ),
        "mapping": {
            "Internal Code": "internal_code",
            "Name": "name",
            "Description": "raw_description",
            "Package": "package",
            "Designator": "designators",
            "Quantity": "quantity",
            "Unit": "unit",
            "Manufacturer": "manufacturer",
            "MPN": "mpn",
            "Supplier": "supplier",
            "Supplier Part Number": "supplier_sku",
            "DNP": "dnp",
            "Note": "note",
            "Source": "source",
        },
    },
    {
        "id": "builtin:generic",
        "name": "通用 CSV/XLSX（自动映射）",
        "description": "使用内置中英文列名别名自动映射；可另存为自定义模板",
        "mapping": {},
    },
)


class ImportTemplateService:
    def __init__(self, db: Database) -> None:
        self.db = db

    def _builtin_view(self, builtin: dict[str, Any]) -> ImportTemplateView:
        return ImportTemplateView(
            id=builtin["id"],
            import_type="bom",
            name=builtin["name"],
            description=builtin["description"],
            mapping=dict(builtin["mapping"]),
            builtin=True,
            created_by=None,
            created_at=None,
            updated_at=None,
        )

    def _saved_view(self, template: ImportTemplate) -> ImportTemplateView:
        return ImportTemplateView(
            id=template.id,
            import_type=template.import_type,
            name=template.name,
            description=template.description,
            mapping=dict(template.mapping_json or {}),
            builtin=False,
            created_by=template.created_by,
            created_at=template.created_at,
            updated_at=template.updated_at,
        )

    def _validate_mapping(self, mapping: dict[str, str]) -> dict[str, str]:
        if not mapping:
            raise DomainValidationError(
                "field_mapping must not be empty", code="invalid_field_mapping"
            )
        cleaned: dict[str, str] = {}
        seen_targets: set[str] = set()
        for source, target in mapping.items():
            clean_source = source.strip()
            clean_target = target.strip()
            if not clean_source or len(clean_source) > 200:
                raise DomainValidationError(
                    "Template mapping source columns must be 1-200 characters",
                    code="invalid_field_mapping",
                )
            if clean_target not in BOM_FIELDS:
                raise DomainValidationError(
                    f"Target field {clean_target!r} is not supported for BOM import",
                    code="invalid_field_mapping",
                )
            if clean_target in seen_targets:
                raise DomainValidationError(
                    "A target field may only be mapped once",
                    code="invalid_field_mapping",
                )
            if clean_source in cleaned:
                raise DomainValidationError(
                    "A source column may only be mapped once",
                    code="invalid_field_mapping",
                )
            cleaned[clean_source] = clean_target
            seen_targets.add(clean_target)
        return cleaned

    def list_templates(self, import_type: str = "bom") -> list[ImportTemplateView]:
        if import_type != "bom":
            return []
        views = [self._builtin_view(item) for item in BUILTIN_BOM_TEMPLATES]
        with self.db.session() as session:
            saved = session.scalars(
                select(ImportTemplate)
                .where(ImportTemplate.import_type == import_type)
                .order_by(ImportTemplate.name, ImportTemplate.id)
            ).all()
            views.extend(self._saved_view(item) for item in saved)
        return views

    def resolve(self, template_id: str, import_type: str = "bom") -> ImportTemplateView:
        if import_type != "bom":
            raise DomainValidationError(
                "Import templates are currently available for BOM imports only",
                code="invalid_import_type",
            )
        for builtin in BUILTIN_BOM_TEMPLATES:
            if builtin["id"] == template_id:
                return self._builtin_view(builtin)
        with self.db.session() as session:
            template = session.get(ImportTemplate, template_id)
            if template is None or template.import_type != import_type:
                raise DomainValidationError(
                    "Import template not found", code="import_template_not_found"
                )
            return self._saved_view(template)

    def create_template(
        self, ctx: ServiceContext, payload: ImportTemplateCreate
    ) -> ImportTemplateView:
        if not ctx.actor_id:
            raise DomainValidationError("An authenticated actor is required", code="actor_required")
        name = _clean_text(payload.name, "name", 120)
        if not name:
            raise DomainValidationError("Template name is required", code="invalid_name")
        description = _clean_text(payload.description, "description", 500)
        mapping = self._validate_mapping(payload.field_mapping)
        builtin_names = {item["name"].casefold() for item in BUILTIN_BOM_TEMPLATES}

        def operation(session: Session) -> ImportTemplateView:
            if name.casefold() in builtin_names or session.scalar(
                select(ImportTemplate.id).where(
                    ImportTemplate.import_type == "bom",
                    func.lower(ImportTemplate.name) == name.lower(),
                )
            ):
                raise ConflictError(
                    "import_template_exists", "An import template with this name already exists"
                )
            template = ImportTemplate(
                import_type="bom",
                name=name,
                description=description,
                mapping_json=mapping,
                created_by=ctx.actor_id,
            )
            session.add(template)
            _flush(session)
            record_audit(
                session,
                ctx,
                action="import_template.create",
                target_type="import_template",
                target_id=template.id,
                summary=f"Saved BOM import template {template.name}",
                details={"columns": len(mapping)},
            )
            _flush(session)
            return self._saved_view(template)

        return self.db.run_write(operation)

    def delete_template(self, ctx: ServiceContext, template_id: str) -> None:
        if template_id.startswith("builtin:"):
            raise DomainValidationError(
                "Built-in import templates cannot be deleted",
                code="builtin_template_locked",
            )
        if not ctx.actor_id:
            raise DomainValidationError("An authenticated actor is required", code="actor_required")

        def operation(session: Session) -> None:
            template = session.get(ImportTemplate, template_id)
            if template is None or template.import_type != "bom":
                raise NotFoundError("Import template not found", code="import_template_not_found")
            record_audit(
                session,
                ctx,
                action="import_template.delete",
                target_type="import_template",
                target_id=template.id,
                summary=f"Deleted BOM import template {template.name}",
            )
            session.delete(template)
            _flush(session)

        self.db.run_write(operation)
