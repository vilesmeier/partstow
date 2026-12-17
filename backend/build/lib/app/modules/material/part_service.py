"""Part application service: search, CRUD, channels, and bulk editing."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import delete, exists, func, or_, select, update
from sqlalchemy.orm import Session, selectinload

from app.core.codes import normalize_code
from app.core.context import ServiceContext
from app.core.db import Database
from app.core.errors import ConflictError, DomainValidationError, NotFoundError
from app.core.pagination import PageParams, resolve_sort
from app.core.schemas import Page, make_page
from app.core.units import (
    convert_decimal,
    format_scaled,
    get_unit_family,
    parse_scaled,
    parse_scaled_quantity,
)
from app.models import (
    Category,
    CodeSequence,
    Location,
    Manufacturer,
    ParameterDefinition,
    ParameterValue,
    Part,
    PartAttachment,
    StockItem,
    StockLot,
    Supplier,
    SupplierPart,
    Tag,
    part_tags,
)
from app.modules.audit.service import record_audit
from app.modules.category.service import (
    CategoryService,
    category_ancestor_chain,
    category_descendant_ids,
    definition_view,
    get_effective_definitions,
)
from app.modules.inventory.domain import stock_status
from app.modules.inventory.service import part_stock_quantities
from app.modules.material.schemas import (
    BulkEditCommitResult,
    BulkEditItemView,
    BulkEditPreview,
    BulkEditRequest,
    DuplicateCandidateView,
    ParameterFilter,
    PartCreate,
    PartDetail,
    PartParameterValueView,
    PartRead,
    PartRevisionRequest,
    PartUpdate,
    SupplierPartCreate,
    SupplierPartUpdate,
    SupplierPartView,
    TagView,
)
from app.modules.material.service import (
    _category_paths,
    _clean_required_text,
    _clean_text,
    _clean_url,
    _escape_like,
    _flush,
    _normalize_quantity_unit,
    _resolve_tags,
    _supplier_part_view,
    _validate_integer_unit,
    normalize_mpn,
)


def _decimal_input(value: str, field: str) -> Decimal:
    try:
        decimal_value = Decimal(value.strip())
    except (InvalidOperation, ValueError) as exc:
        raise DomainValidationError(f"{field} must be a valid decimal") from exc
    if not decimal_value.is_finite():
        raise DomainValidationError(f"{field} must be a finite decimal")
    return decimal_value


def _stock_subqueries():
    available = (
        select(
            StockLot.part_id.label("part_id"),
            func.coalesce(func.sum(StockItem.quantity), 0).label("available"),
        )
        .select_from(StockItem)
        .join(StockLot, StockLot.id == StockItem.lot_id)
        .join(Location, Location.id == StockItem.location_id)
        .where(Location.availability == "normal")
        .group_by(StockLot.part_id)
        .subquery()
    )
    physical = (
        select(
            StockLot.part_id.label("part_id"),
            func.coalesce(func.sum(StockItem.quantity), 0).label("physical"),
        )
        .select_from(StockItem)
        .join(StockLot, StockLot.id == StockItem.lot_id)
        .group_by(StockLot.part_id)
        .subquery()
    )
    return available, physical


def _part_read(
    part: Part,
    available: int,
    physical: int,
    category_paths: dict[str, list[str]],
) -> PartRead:
    return PartRead(
        id=part.id,
        internal_code=part.internal_code,
        name=part.name,
        category_id=part.category_id,
        category_name=part.category.name,
        category_path=category_paths.get(part.category_id, [part.category.name]),
        manufacturer_id=part.manufacturer_id,
        manufacturer_name=part.manufacturer.name if part.manufacturer else None,
        mpn=part.mpn,
        package=part.package,
        base_unit=part.base_unit,
        quantity_scale=part.quantity_scale,
        min_stock=(
            format_scaled(part.min_stock, part.quantity_scale)
            if part.min_stock is not None
            else None
        ),
        status=part.status,  # type: ignore[arg-type]
        revision=part.revision,
        tags=sorted(tag.name for tag in part.tags),
        available_stock=format_scaled(available, part.quantity_scale),
        physical_stock=format_scaled(physical, part.quantity_scale),
        stock_status=stock_status(available, part.min_stock),
        created_at=part.created_at,
        updated_at=part.updated_at,
    )


class PartService:
    SORTABLE = {
        "internal_code": Part.internal_code,
        "name": Part.name,
        "mpn": Part.mpn,
        "status": Part.status,
        "created_at": Part.created_at,
        "updated_at": Part.updated_at,
    }

    def __init__(self, db: Database) -> None:
        self.db = db

    # ------------------------------------------------------------------ loading helpers
    def _load_part(self, session: Session, part_id: str) -> Part:
        part = session.scalar(
            select(Part)
            .where(Part.id == part_id)
            .options(
                selectinload(Part.category),
                selectinload(Part.manufacturer),
                selectinload(Part.tags),
                selectinload(Part.supplier_parts).selectinload(SupplierPart.supplier),
                selectinload(Part.parameter_values).selectinload(ParameterValue.definition),
            )
        )
        if part is None:
            raise NotFoundError("Part not found", code="part_not_found")
        return part

    def _part_detail(self, session: Session, part: Part) -> PartDetail:
        quantities = part_stock_quantities(session, [part.id])
        available, physical = quantities.get(part.id, (0, 0))
        chain = category_ancestor_chain(session, part.category_id)
        category_paths = {part.category_id: [category.name for category in chain]}
        read = _part_read(part, available, physical, category_paths)
        values_by_definition = {value.definition_id: value for value in part.parameter_values}
        values_by_key: dict[str, ParameterValue] = {}
        for value in part.parameter_values:
            values_by_key.setdefault(value.definition.key, value)
        parameters: list[PartParameterValueView] = []
        for item in get_effective_definitions(session, part.category_id):
            view = definition_view(item)
            value = values_by_definition.get(view.id) or values_by_key.get(view.key)
            serialized: str | bool | None = None
            if value is not None:
                if view.data_type == "number":
                    serialized = (
                        format_scaled(value.value_number, view.scale)
                        if value.value_number is not None and view.scale is not None
                        else None
                    )
                elif view.data_type == "boolean":
                    serialized = value.value_bool
                elif view.data_type == "enum":
                    serialized = value.value_option
                else:
                    serialized = value.value_text
            parameters.append(
                PartParameterValueView(
                    definition_id=view.id,
                    key=view.key,
                    label=view.label,
                    data_type=view.data_type,
                    unit_family=view.unit_family,
                    base_unit=view.base_unit,
                    scale=view.scale,
                    required=view.required,
                    min_value=view.min_value,
                    max_value=view.max_value,
                    options=view.options,
                    inherited=view.inherited,
                    source_category_id=view.source_category_id,
                    source_category_name=view.source_category_name,
                    value=serialized,
                    value_unit=(view.base_unit if view.data_type == "number" else None),
                )
            )
        supplier_parts = sorted(
            (_supplier_part_view(row) for row in part.supplier_parts),
            key=lambda row: (row.supplier_name.casefold(), row.sku.casefold()),
        )
        return PartDetail(
            **read.model_dump(),
            description=part.description,
            parameters=parameters,
            supplier_parts=supplier_parts,
            duplicate_candidates=self._duplicate_candidates(
                session,
                part.manufacturer_id,
                part.mpn_normalized,
                exclude_part_id=part.id,
            ),
        )

    def _duplicate_candidates(
        self,
        session: Session,
        manufacturer_id: str | None,
        mpn_normalized: str | None,
        *,
        exclude_part_id: str | None = None,
    ) -> list[DuplicateCandidateView]:
        if not manufacturer_id or not mpn_normalized:
            return []
        statement = (
            select(Part)
            .where(
                Part.manufacturer_id == manufacturer_id,
                Part.mpn_normalized == mpn_normalized,
            )
            .options(selectinload(Part.manufacturer))
            .order_by(Part.internal_code, Part.id)
            .limit(20)
        )
        if exclude_part_id:
            statement = statement.where(Part.id != exclude_part_id)
        rows = session.scalars(statement).all()
        return [
            DuplicateCandidateView(
                id=row.id,
                internal_code=row.internal_code,
                name=row.name,
                mpn=row.mpn,
                manufacturer_id=row.manufacturer_id,
                manufacturer_name=(row.manufacturer.name if row.manufacturer is not None else None),
                status=row.status,
            )
            for row in rows
        ]

    def get_part(self, part_id: str) -> PartDetail:
        with self.db.session() as session:
            part = self._load_part(session, part_id)
            return self._part_detail(session, part)

    def duplicate_candidates(
        self,
        *,
        manufacturer_id: str | None,
        mpn: str | None,
        exclude_part_id: str | None = None,
    ) -> list[DuplicateCandidateView]:
        with self.db.session() as session:
            return self._duplicate_candidates(
                session,
                manufacturer_id,
                normalize_mpn(mpn),
                exclude_part_id=exclude_part_id,
            )

    # ------------------------------------------------------------------ search and list
    def _parameter_conditions(self, session: Session, filters: list[ParameterFilter]) -> list[Any]:
        result: list[Any] = []
        for spec in filters:
            if spec.min is None and spec.max is None:
                raise DomainValidationError(
                    "Each parameter filter needs min and/or max",
                    code="invalid_parameter_filter",
                )
            minimum = _decimal_input(spec.min, "min") if spec.min is not None else None
            maximum = _decimal_input(spec.max, "max") if spec.max is not None else None
            if minimum is not None and maximum is not None and minimum > maximum:
                raise DomainValidationError(
                    "Parameter filter min must not exceed max",
                    code="invalid_parameter_filter",
                )
            key = spec.key.strip().lower()
            definitions = session.scalars(
                select(ParameterDefinition).where(ParameterDefinition.key == key)
            ).all()
            if not definitions:
                raise DomainValidationError(
                    f"Unknown parameter key {spec.key!r}",
                    code="invalid_parameter_filter",
                )
            alternatives: list[Any] = []
            for definition in definitions:
                if definition.data_type != "number" or definition.scale is None:
                    continue
                if spec.unit is not None:
                    if definition.unit_family is None:
                        continue
                    try:
                        get_unit_family(definition.unit_family).base_unit(spec.unit)
                    except ValueError:
                        continue
                try:
                    low_scaled = None
                    high_scaled = None
                    if minimum is not None:
                        converted = minimum
                        if definition.unit_family:
                            converted = convert_decimal(
                                minimum,
                                spec.unit or definition.base_unit or "",
                                definition.base_unit or "",
                                definition.unit_family,
                            )
                        low_scaled = parse_scaled(converted, definition.scale, "min")
                    if maximum is not None:
                        converted = maximum
                        if definition.unit_family:
                            converted = convert_decimal(
                                maximum,
                                spec.unit or definition.base_unit or "",
                                definition.base_unit or "",
                                definition.unit_family,
                            )
                        high_scaled = parse_scaled(converted, definition.scale, "max")
                except ValueError as exc:
                    raise DomainValidationError(
                        f"Parameter filter {spec.key!r}: {exc}",
                        code="invalid_parameter_filter",
                    ) from exc
                conditions = [
                    ParameterValue.part_id == Part.id,
                    ParameterValue.definition_id == definition.id,
                ]
                if low_scaled is not None:
                    conditions.append(ParameterValue.value_number >= low_scaled)
                if high_scaled is not None:
                    conditions.append(ParameterValue.value_number <= high_scaled)
                alternatives.append(exists(select(1).where(*conditions)))
            if not alternatives:
                raise DomainValidationError(
                    f"Parameter filter {spec.key!r} does not match any numeric parameter",
                    code="invalid_parameter_filter",
                )
            result.append(or_(*alternatives))
        return result

    def list_parts(
        self,
        *,
        page: PageParams,
        q: str | None = None,
        category_id: str | None = None,
        manufacturer_id: str | None = None,
        tag: str | None = None,
        package: str | None = None,
        status: str | None = None,
        location_id: str | None = None,
        stock_status_filter: str | None = None,
        parameter_filters: list[ParameterFilter] | None = None,
        sort: str | None = None,
    ) -> Page[PartRead]:
        column, descending = resolve_sort(sort, self.SORTABLE, "internal_code")
        available_subq, physical_subq = _stock_subqueries()
        available_expr = func.coalesce(available_subq.c.available, 0)
        physical_expr = func.coalesce(physical_subq.c.physical, 0)
        conditions: list[Any] = []
        with self.db.session() as session:
            if status:
                if status not in {"active", "inactive", "archived"}:
                    raise DomainValidationError("status must be active, inactive, or archived")
                conditions.append(Part.status == status)
            else:
                conditions.append(Part.status != "archived")
            if category_id:
                if session.get(Category, category_id) is None:
                    raise NotFoundError("Category not found", code="category_not_found")
                conditions.append(
                    Part.category_id.in_(
                        [category_id] + category_descendant_ids(session, category_id)
                    )
                )
            if manufacturer_id:
                conditions.append(Part.manufacturer_id == manufacturer_id)
            if tag:
                normalized_tag = tag.strip().casefold()
                conditions.append(Part.tags.any(Tag.normalized_name == normalized_tag))
            if package:
                conditions.append(func.lower(Part.package) == package.strip().lower())
            if location_id:
                from app.modules.inventory.service import location_descendant_ids

                location_ids = [location_id] + location_descendant_ids(session, location_id)
                conditions.append(
                    exists(
                        select(1)
                        .select_from(StockItem)
                        .join(StockLot, StockLot.id == StockItem.lot_id)
                        .where(
                            StockLot.part_id == Part.id,
                            StockItem.location_id.in_(location_ids),
                            StockItem.quantity > 0,
                        )
                    )
                )
            if q and q.strip():
                pattern = f"%{_escape_like(q.strip().lower())}%"
                conditions.append(
                    or_(
                        func.lower(Part.internal_code).like(pattern, escape="\\"),
                        func.lower(Part.name).like(pattern, escape="\\"),
                        func.lower(func.coalesce(Part.mpn, "")).like(pattern, escape="\\"),
                        Part.tags.any(func.lower(Tag.name).like(pattern, escape="\\")),
                    )
                )
            if stock_status_filter:
                if stock_status_filter == "out_of_stock":
                    conditions.append(available_expr <= 0)
                elif stock_status_filter == "low_stock":
                    conditions.extend(
                        [
                            available_expr > 0,
                            Part.min_stock.is_not(None),
                            available_expr < Part.min_stock,
                        ]
                    )
                elif stock_status_filter == "in_stock":
                    conditions.append(available_expr > 0)
                else:
                    raise DomainValidationError(
                        "stock_status must be in_stock, low_stock, or out_of_stock",
                        code="invalid_stock_status",
                    )
            if parameter_filters:
                conditions.extend(self._parameter_conditions(session, parameter_filters))
            statement = (
                select(
                    Part,
                    available_expr.label("available"),
                    physical_expr.label("physical"),
                )
                .outerjoin(available_subq, available_subq.c.part_id == Part.id)
                .outerjoin(physical_subq, physical_subq.c.part_id == Part.id)
                .where(*conditions)
                .options(
                    selectinload(Part.category),
                    selectinload(Part.manufacturer),
                    selectinload(Part.tags),
                )
            )
            total = session.scalar(select(func.count()).select_from(statement.subquery())) or 0
            order = column.desc() if descending else column.asc()
            rows = session.execute(
                statement.order_by(order, Part.id).offset(page.offset).limit(page.page_size)
            ).all()
            categories = {
                category.id: category for category in session.scalars(select(Category)).all()
            }
            paths = _category_paths(categories)
            items = [
                _part_read(part, int(available), int(physical), paths)
                for part, available, physical in rows
            ]
            return make_page(items, total, page.page, page.page_size)

    # ------------------------------------------------------------------ create
    def create_part(self, ctx: ServiceContext, payload: PartCreate) -> PartDetail:
        name = _clean_required_text(payload.name, "name", 200)
        base_unit = _normalize_quantity_unit(payload.base_unit)
        _validate_integer_unit(base_unit, payload.quantity_scale)
        mpn = _clean_text(payload.mpn, "mpn", 200)
        mpn_normalized = normalize_mpn(mpn)

        def operation(session: Session) -> PartDetail:
            category = session.get(Category, payload.category_id)
            if category is None:
                raise NotFoundError("Category not found", code="category_not_found")
            if category.status != "active":
                raise ConflictError("category_disabled", "Parts must use an active category")
            if payload.manufacturer_id is not None:
                manufacturer = session.get(Manufacturer, payload.manufacturer_id)
                if manufacturer is None:
                    raise NotFoundError("Manufacturer not found", code="manufacturer_not_found")
                if manufacturer.status != "active":
                    raise ConflictError(
                        "manufacturer_disabled",
                        "Parts must use an active manufacturer",
                    )
            internal_code = None
            if payload.internal_code and payload.internal_code.strip():
                internal_code = normalize_code(payload.internal_code, field="internal_code")
                if session.scalar(select(Part.id).where(Part.internal_code == internal_code)):
                    raise ConflictError(
                        "internal_code_exists", "Internal part code is already in use"
                    )
            if internal_code is None:
                internal_code = self._generate_internal_code(session)
            try:
                min_stock = (
                    parse_scaled_quantity(
                        payload.min_stock,
                        payload.quantity_scale,
                        "min_stock",
                    )
                    if payload.min_stock is not None
                    else None
                )
            except ValueError as exc:
                raise DomainValidationError(str(exc), code="invalid_min_stock") from exc
            parameter_rows = CategoryService(self.db).validate_parameter_values(
                session, category.id, payload.parameters
            )
            tags = _resolve_tags(session, payload.tags)
            part = Part(
                internal_code=internal_code,
                name=name,
                category_id=category.id,
                manufacturer_id=payload.manufacturer_id,
                mpn=mpn,
                mpn_normalized=mpn_normalized,
                package=_clean_text(payload.package, "package", 100),
                description=_clean_text(payload.description, "description", 10000),
                base_unit=base_unit,
                quantity_scale=payload.quantity_scale,
                min_stock=min_stock,
                status=payload.status,
                revision=1,
            )
            session.add(part)
            _flush(session)
            part.tags = tags
            for row in parameter_rows:
                session.add(ParameterValue(part_id=part.id, **row))
            record_audit(
                session,
                ctx,
                action="part.create",
                target_type="part",
                target_id=part.id,
                summary=f"Created part {internal_code}",
                details={
                    "internal_code": internal_code,
                    "category_id": category.id,
                    "mpn": mpn,
                },
            )
            _flush(session)
            session.expire_all()
            created = self._load_part(session, part.id)
            return self._part_detail(session, created)

        return self.db.run_write(operation)

    def _generate_internal_code(self, session: Session) -> str:
        sequence = session.get(CodeSequence, "part", with_for_update=True)
        if sequence is None:
            sequence = CodeSequence(name="part", next_value=1)
            session.add(sequence)
            _flush(session)
        for _ in range(100000):
            code = f"P-{sequence.next_value:06d}"
            sequence.next_value += 1
            if not session.scalar(select(Part.id).where(Part.internal_code == code)):
                return code
        raise ConflictError("internal_code_exhausted", "Unable to allocate a unique internal code")

    def allocate_internal_code(self, session: Session) -> str:
        """Public session-level helper used by import jobs inside their transaction."""
        return self._generate_internal_code(session)

    # ------------------------------------------------------------------ update
    def update_part(self, ctx: ServiceContext, part_id: str, payload: PartUpdate) -> PartDetail:
        fields = payload.model_fields_set - {"revision"}

        def operation(session: Session) -> PartDetail:
            part = self._load_part(session, part_id)
            if payload.revision != part.revision:
                raise ConflictError(
                    "part_revision_conflict",
                    "Part was changed by another request; reload and try again",
                    details={"current_revision": part.revision},
                )
            if not fields:
                return self._part_detail(session, part)
            if part.status == "archived":
                raise ConflictError("part_archived", "Restore an archived part before editing it")

            new_name = part.name
            if "name" in fields:
                if payload.name is None:
                    raise DomainValidationError("name must not be null")
                new_name = _clean_required_text(payload.name, "name", 200)

            new_category = part.category
            if "category_id" in fields:
                if payload.category_id is None:
                    raise DomainValidationError("category_id must not be null")
                if payload.category_id != part.category_id:
                    candidate = session.get(Category, payload.category_id)
                    if candidate is None:
                        raise NotFoundError("Category not found", code="category_not_found")
                    if candidate.status != "active":
                        raise ConflictError(
                            "category_disabled", "A part cannot move to a disabled category"
                        )
                    if "parameters" not in fields:
                        raise DomainValidationError(
                            "parameters must be provided when changing category",
                            code="parameters_required_for_category_change",
                        )
                    new_category = candidate

            new_manufacturer_id = part.manufacturer_id
            if "manufacturer_id" in fields:
                new_manufacturer_id = payload.manufacturer_id
                if new_manufacturer_id is not None:
                    manufacturer = session.get(Manufacturer, new_manufacturer_id)
                    if manufacturer is None:
                        raise NotFoundError("Manufacturer not found", code="manufacturer_not_found")
                    if (
                        new_manufacturer_id != part.manufacturer_id
                        and manufacturer.status != "active"
                    ):
                        raise ConflictError(
                            "manufacturer_disabled",
                            "Parts must use an active manufacturer",
                        )

            new_mpn = part.mpn
            new_mpn_normalized = part.mpn_normalized
            if "mpn" in fields:
                new_mpn = _clean_text(payload.mpn, "mpn", 200)
                new_mpn_normalized = normalize_mpn(new_mpn)

            new_package = part.package
            if "package" in fields:
                new_package = _clean_text(payload.package, "package", 100)
            new_description = part.description
            if "description" in fields:
                new_description = _clean_text(payload.description, "description", 10000)

            new_base_unit = part.base_unit
            if "base_unit" in fields:
                if payload.base_unit is None:
                    raise DomainValidationError("base_unit must not be null")
                new_base_unit = _normalize_quantity_unit(payload.base_unit)
            new_scale = part.quantity_scale
            if "quantity_scale" in fields:
                if payload.quantity_scale is None:
                    raise DomainValidationError("quantity_scale must not be null")
                new_scale = payload.quantity_scale
            _validate_integer_unit(new_base_unit, new_scale)
            unit_changed = new_base_unit != part.base_unit or new_scale != part.quantity_scale
            if unit_changed:
                has_lot = session.scalar(
                    select(StockLot.id).where(StockLot.part_id == part.id).limit(1)
                )
                if has_lot:
                    raise ConflictError(
                        "part_has_stock_history",
                        "Base unit and quantity scale cannot change after stock history exists",
                    )
                if (
                    new_base_unit != part.base_unit
                    and part.min_stock is not None
                    and "min_stock" not in fields
                ):
                    raise DomainValidationError(
                        "min_stock must be provided when changing base_unit",
                        code="min_stock_required_for_unit_change",
                    )
            new_min_stock = part.min_stock
            if "min_stock" in fields:
                if payload.min_stock is None:
                    new_min_stock = None
                else:
                    try:
                        new_min_stock = parse_scaled_quantity(
                            payload.min_stock, new_scale, "min_stock"
                        )
                    except ValueError as exc:
                        raise DomainValidationError(str(exc), code="invalid_min_stock") from exc
            elif new_scale != part.quantity_scale and part.min_stock is not None:
                old_decimal = format_scaled(part.min_stock, part.quantity_scale)
                try:
                    new_min_stock = parse_scaled(old_decimal, new_scale, "min_stock")
                except ValueError as exc:
                    raise DomainValidationError(
                        "Existing min_stock cannot be represented with the new scale",
                        code="invalid_min_stock",
                    ) from exc

            new_status = part.status
            if "status" in fields:
                if payload.status is None:
                    raise DomainValidationError("status must not be null")
                new_status = payload.status
            if new_status == "active" and new_category.status != "active":
                raise ConflictError(
                    "category_disabled",
                    "An active part must belong to an active category",
                )

            parameter_rows = None
            if "parameters" in fields:
                if payload.parameters is None:
                    raise DomainValidationError("parameters must not be null")
                parameter_rows = CategoryService(self.db).validate_parameter_values(
                    session, new_category.id, payload.parameters
                )
            tags = None
            if "tags" in fields:
                if payload.tags is None:
                    raise DomainValidationError("tags must not be null")
                tags = _resolve_tags(session, payload.tags)

            part_updates: dict[str, Any] = {}
            if "name" in fields and new_name != part.name:
                part_updates["name"] = new_name
            if "category_id" in fields and new_category.id != part.category_id:
                part_updates["category_id"] = new_category.id
            if "manufacturer_id" in fields and new_manufacturer_id != part.manufacturer_id:
                part_updates["manufacturer_id"] = new_manufacturer_id
            if "mpn" in fields:
                part_updates["mpn"] = new_mpn
                part_updates["mpn_normalized"] = new_mpn_normalized
            if "package" in fields and new_package != part.package:
                part_updates["package"] = new_package
            if "description" in fields and new_description != part.description:
                part_updates["description"] = new_description
            if "base_unit" in fields and new_base_unit != part.base_unit:
                part_updates["base_unit"] = new_base_unit
            if "quantity_scale" in fields and new_scale != part.quantity_scale:
                part_updates["quantity_scale"] = new_scale
            if new_min_stock != part.min_stock:
                part_updates["min_stock"] = new_min_stock
            if "status" in fields and new_status != part.status:
                part_updates["status"] = new_status

            result = session.execute(
                update(Part)
                .where(Part.id == part.id, Part.revision == payload.revision)
                .values(revision=Part.revision + 1, **part_updates)
                .execution_options(synchronize_session=False)
            )
            if result.rowcount != 1:
                latest = session.get(Part, part.id, populate_existing=True)
                raise ConflictError(
                    "part_revision_conflict",
                    "Part was changed by another request; reload and try again",
                    details={"current_revision": latest.revision if latest is not None else None},
                )
            if tags is not None:
                session.execute(delete(part_tags).where(part_tags.c.part_id == part.id))
                if tags:
                    session.execute(
                        part_tags.insert(),
                        [{"part_id": part.id, "tag_id": tag.id} for tag in tags],
                    )
            if parameter_rows is not None:
                session.execute(delete(ParameterValue).where(ParameterValue.part_id == part.id))
                for row in parameter_rows:
                    session.add(ParameterValue(part_id=part.id, **row))
            record_audit(
                session,
                ctx,
                action="part.update",
                target_type="part",
                target_id=part.id,
                summary=f"Updated part {part.internal_code}",
                details={"changed": sorted(fields)},
            )
            _flush(session)
            session.expire_all()
            updated = self._load_part(session, part.id)
            return self._part_detail(session, updated)

        return self.db.run_write(operation)

    # ------------------------------------------------------------------ archive / restore / delete
    def archive_part(
        self, ctx: ServiceContext, part_id: str, payload: PartRevisionRequest
    ) -> PartDetail:
        def operation(session: Session) -> PartDetail:
            part = self._load_part(session, part_id)
            if payload.revision != part.revision:
                raise ConflictError(
                    "part_revision_conflict",
                    "Part was changed by another request; reload and try again",
                    details={"current_revision": part.revision},
                )
            if part.status == "archived":
                return self._part_detail(session, part)
            result = session.execute(
                update(Part)
                .where(Part.id == part.id, Part.revision == payload.revision)
                .values(status="archived", revision=Part.revision + 1)
                .execution_options(synchronize_session=False)
            )
            if result.rowcount != 1:
                raise ConflictError(
                    "part_revision_conflict",
                    "Part was changed by another request; reload and try again",
                )
            record_audit(
                session,
                ctx,
                action="part.archive",
                target_type="part",
                target_id=part.id,
                summary=f"Archived part {part.internal_code}",
            )
            _flush(session)
            session.expire_all()
            return self._part_detail(session, self._load_part(session, part.id))

        return self.db.run_write(operation)

    def unarchive_part(
        self, ctx: ServiceContext, part_id: str, payload: PartRevisionRequest
    ) -> PartDetail:
        def operation(session: Session) -> PartDetail:
            part = self._load_part(session, part_id)
            if payload.revision != part.revision:
                raise ConflictError(
                    "part_revision_conflict",
                    "Part was changed by another request; reload and try again",
                    details={"current_revision": part.revision},
                )
            if part.status != "archived":
                raise ConflictError("part_not_archived", "This part is not archived")
            result = session.execute(
                update(Part)
                .where(Part.id == part.id, Part.revision == payload.revision)
                .values(status="inactive", revision=Part.revision + 1)
                .execution_options(synchronize_session=False)
            )
            if result.rowcount != 1:
                raise ConflictError(
                    "part_revision_conflict",
                    "Part was changed by another request; reload and try again",
                )
            record_audit(
                session,
                ctx,
                action="part.unarchive",
                target_type="part",
                target_id=part.id,
                summary=f"Restored part {part.internal_code} as inactive",
            )
            _flush(session)
            session.expire_all()
            return self._part_detail(session, self._load_part(session, part.id))

        return self.db.run_write(operation)

    def delete_part(self, ctx: ServiceContext, part_id: str) -> None:
        def operation(session: Session) -> None:
            part = self._load_part(session, part_id)
            references = {
                "stock_lots": session.scalar(
                    select(func.count()).select_from(StockLot).where(StockLot.part_id == part.id)
                )
                or 0,
                "supplier_parts": session.scalar(
                    select(func.count())
                    .select_from(SupplierPart)
                    .where(SupplierPart.part_id == part.id)
                )
                or 0,
                "attachments": session.scalar(
                    select(func.count())
                    .select_from(PartAttachment)
                    .where(PartAttachment.part_id == part.id)
                )
                or 0,
            }
            active_refs = {key: value for key, value in references.items() if value}
            if active_refs:
                raise ConflictError(
                    "part_in_use",
                    "Parts with stock, supplier channels, or attachments cannot be deleted",
                    details=active_refs,
                )
            record_audit(
                session,
                ctx,
                action="part.delete",
                target_type="part",
                target_id=part.id,
                summary=f"Deleted unreferenced part {part.internal_code}",
                details={"internal_code": part.internal_code},
            )
            session.delete(part)
            _flush(session)

        self.db.run_write(operation)

    # ------------------------------------------------------------------ tags / channels
    def list_tags(self) -> list[TagView]:
        with self.db.session() as session:
            rows = session.scalars(select(Tag).order_by(func.lower(Tag.name), Tag.id)).all()
            return [TagView(id=row.id, name=row.name) for row in rows]

    def list_supplier_parts(self, part_id: str) -> list[SupplierPartView]:
        with self.db.session() as session:
            if session.get(Part, part_id) is None:
                raise NotFoundError("Part not found", code="part_not_found")
            rows = session.scalars(
                select(SupplierPart)
                .where(SupplierPart.part_id == part_id)
                .options(selectinload(SupplierPart.supplier))
                .order_by(SupplierPart.id)
            ).all()
            return sorted(
                (_supplier_part_view(row) for row in rows),
                key=lambda row: (row.supplier_name.casefold(), row.sku.casefold()),
            )

    def add_supplier_part(
        self, ctx: ServiceContext, part_id: str, payload: SupplierPartCreate
    ) -> SupplierPartView:
        sku = _clean_required_text(payload.sku, "sku", 128)
        url = _clean_url(payload.url, "url")

        def operation(session: Session) -> SupplierPartView:
            part = session.get(Part, part_id)
            if part is None:
                raise NotFoundError("Part not found", code="part_not_found")
            if part.status == "archived":
                raise ConflictError("part_archived", "Restore an archived part before editing it")
            supplier = session.get(Supplier, payload.supplier_id)
            if supplier is None:
                raise NotFoundError("Supplier not found", code="supplier_not_found")
            if supplier.status != "active":
                raise ConflictError("supplier_disabled", "Parts must use an active supplier")
            if session.scalar(
                select(SupplierPart.id).where(
                    SupplierPart.supplier_id == supplier.id,
                    SupplierPart.sku == sku,
                )
            ):
                raise ConflictError(
                    "supplier_sku_exists",
                    "This supplier SKU is already linked to a part",
                )
            row = SupplierPart(
                part_id=part.id,
                supplier_id=supplier.id,
                sku=sku,
                url=url,
                observed_at=payload.observed_at or datetime.now(UTC),
                supplier=supplier,
            )
            session.add(row)
            _flush(session)
            record_audit(
                session,
                ctx,
                action="supplier_part.create",
                target_type="supplier_part",
                target_id=row.id,
                summary=f"Added channel {sku} to part {part.internal_code}",
                details={"part_id": part.id, "supplier_id": supplier.id},
            )
            return _supplier_part_view(row)

        return self.db.run_write(operation)

    def update_supplier_part(
        self,
        ctx: ServiceContext,
        part_id: str,
        supplier_part_id: str,
        payload: SupplierPartUpdate,
    ) -> SupplierPartView:
        fields = payload.model_fields_set
        if not fields:
            with self.db.session() as session:
                row = self._load_supplier_part(session, part_id, supplier_part_id)
                return _supplier_part_view(row)

        def operation(session: Session) -> SupplierPartView:
            row = self._load_supplier_part(session, part_id, supplier_part_id)
            if "sku" in fields:
                if payload.sku is None:
                    raise DomainValidationError("sku must not be null")
                sku = _clean_required_text(payload.sku, "sku", 128)
                other = session.scalar(
                    select(SupplierPart.id).where(
                        SupplierPart.supplier_id == row.supplier_id,
                        SupplierPart.sku == sku,
                        SupplierPart.id != row.id,
                    )
                )
                if other:
                    raise ConflictError(
                        "supplier_sku_exists",
                        "This supplier SKU is already linked to a part",
                    )
                row.sku = sku
            if "url" in fields:
                row.url = _clean_url(payload.url, "url")
            if "observed_at" in fields:
                row.observed_at = payload.observed_at
            record_audit(
                session,
                ctx,
                action="supplier_part.update",
                target_type="supplier_part",
                target_id=row.id,
                summary="Updated supplier channel",
                details={"part_id": part_id, "changed": sorted(fields)},
            )
            _flush(session)
            return _supplier_part_view(row)

        return self.db.run_write(operation)

    def delete_supplier_part(
        self, ctx: ServiceContext, part_id: str, supplier_part_id: str
    ) -> None:
        def operation(session: Session) -> None:
            row = self._load_supplier_part(session, part_id, supplier_part_id)
            record_audit(
                session,
                ctx,
                action="supplier_part.delete",
                target_type="supplier_part",
                target_id=row.id,
                summary="Removed supplier channel",
                details={"part_id": part_id, "supplier_id": row.supplier_id},
            )
            session.delete(row)
            _flush(session)

        self.db.run_write(operation)

    def _load_supplier_part(
        self, session: Session, part_id: str, supplier_part_id: str
    ) -> SupplierPart:
        row = session.scalar(
            select(SupplierPart)
            .where(
                SupplierPart.id == supplier_part_id,
                SupplierPart.part_id == part_id,
            )
            .options(selectinload(SupplierPart.supplier))
        )
        if row is None:
            raise NotFoundError("Supplier channel not found", code="supplier_part_not_found")
        return row

    # ------------------------------------------------------------------ bulk edit
    def bulk_preview(self, payload: BulkEditRequest) -> BulkEditPreview:
        with self.db.session() as session:
            preview, _ = self._bulk_plan(session, payload)
            return preview

    def bulk_commit(self, ctx: ServiceContext, payload: BulkEditRequest) -> BulkEditCommitResult:
        def operation(session: Session) -> BulkEditCommitResult:
            preview, updates = self._bulk_plan(session, payload)
            if preview.invalid_count:
                raise ConflictError(
                    "bulk_edit_invalid",
                    "Bulk edit has invalid items; resolve preview errors first",
                    details=preview.model_dump(),
                )
            for part_id, revision, values in updates:
                result = session.execute(
                    update(Part)
                    .where(Part.id == part_id, Part.revision == revision)
                    .values(revision=Part.revision + 1, **values)
                    .execution_options(synchronize_session=False)
                )
                if result.rowcount != 1:
                    raise ConflictError(
                        "part_revision_conflict",
                        "A selected part changed while applying the bulk edit",
                        details={"part_id": part_id},
                    )
            record_audit(
                session,
                ctx,
                action="part.bulk_edit",
                target_type="part",
                summary=f"Bulk edited {len(updates)} parts",
                details={
                    "part_ids": [part_id for part_id, _, _ in updates],
                    "changed": sorted(payload.changes.model_fields_set),
                },
            )
            _flush(session)
            return BulkEditCommitResult(
                **preview.model_dump(),
                applied_count=len(updates),
            )

        return self.db.run_write(operation)

    def _bulk_plan(
        self, session: Session, payload: BulkEditRequest
    ) -> tuple[BulkEditPreview, list[tuple[str, int, dict[str, Any]]]]:
        change_fields = payload.changes.model_fields_set
        if not change_fields:
            raise DomainValidationError("At least one bulk change is required")
        seen: set[str] = set()
        for item in payload.items:
            if item.part_id in seen:
                raise DomainValidationError(
                    "A part may only appear once in a bulk edit",
                    code="duplicate_bulk_target",
                )
            seen.add(item.part_id)
        if "status" in change_fields and payload.changes.status is None:
            raise DomainValidationError("status must not be null")
        if "category_id" in change_fields and payload.changes.category_id is None:
            raise DomainValidationError("category_id must not be null")
        target_category = None
        if "category_id" in change_fields and payload.changes.category_id is not None:
            target_category = session.get(Category, payload.changes.category_id)
            if target_category is None:
                raise NotFoundError("Category not found", code="category_not_found")
            if target_category.status != "active":
                raise ConflictError("category_disabled", "Bulk edit target category is disabled")
        target_manufacturer = None
        if "manufacturer_id" in change_fields and payload.changes.manufacturer_id is not None:
            target_manufacturer = session.get(Manufacturer, payload.changes.manufacturer_id)
            if target_manufacturer is None:
                raise NotFoundError("Manufacturer not found", code="manufacturer_not_found")
            if target_manufacturer.status != "active":
                raise ConflictError(
                    "manufacturer_disabled", "Bulk edit target manufacturer is disabled"
                )
        target_package = None
        if "package" in change_fields:
            target_package = _clean_text(payload.changes.package, "package", 100)

        items: list[BulkEditItemView] = []
        updates: list[tuple[str, int, dict[str, Any]]] = []
        for target in payload.items:
            part = self._load_part(session, target.part_id)
            errors: list[str] = []
            before: dict[str, Any] = {}
            after: dict[str, Any] = {}
            new_values: dict[str, Any] = {}
            if target.revision != part.revision:
                errors.append("revision_conflict")
            if part.status == "archived":
                errors.append("part_archived")

            final_category = part.category
            if "category_id" in change_fields:
                before["category_id"] = part.category_id
                after["category_id"] = target_category.id if target_category else None
                if target_category is not None and target_category.id != part.category_id:
                    if part.parameter_values:
                        errors.append("category_change_requires_parameter_edit")
                    elif any(
                        item.definition.required
                        for item in get_effective_definitions(session, target_category.id)
                    ):
                        errors.append("required_parameters_missing")
                    else:
                        final_category = target_category
                        new_values["category_id"] = target_category.id
            if "manufacturer_id" in change_fields:
                before["manufacturer_id"] = part.manufacturer_id
                new_id = payload.changes.manufacturer_id
                after["manufacturer_id"] = new_id
                if new_id != part.manufacturer_id:
                    if new_id is not None and target_manufacturer is None:
                        errors.append("manufacturer_disabled")
                    else:
                        new_values["manufacturer_id"] = new_id
            if "package" in change_fields:
                before["package"] = part.package
                after["package"] = target_package
                if target_package != part.package:
                    new_values["package"] = target_package
            if "status" in change_fields:
                before["status"] = part.status
                after["status"] = payload.changes.status
                if payload.changes.status == "active" and final_category.status != "active":
                    errors.append("category_disabled")
                elif payload.changes.status != part.status:
                    new_values["status"] = payload.changes.status
            can_apply = not errors
            items.append(
                BulkEditItemView(
                    part_id=part.id,
                    internal_code=part.internal_code,
                    name=part.name,
                    revision=part.revision,
                    can_apply=can_apply,
                    errors=errors,
                    before=before,
                    after=after,
                )
            )
            if can_apply:
                updates.append((part.id, target.revision, new_values))
        preview = BulkEditPreview(
            items=items,
            valid_count=sum(1 for item in items if item.can_apply),
            invalid_count=sum(1 for item in items if not item.can_apply),
        )
        return preview, updates
