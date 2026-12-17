"""Category tree and dynamic parameter template rules."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.codes import normalize_code
from app.core.context import ServiceContext
from app.core.db import Database
from app.core.errors import ConflictError, DomainValidationError, NotFoundError
from app.core.units import (
    convert_decimal,
    format_scaled,
    get_unit_family,
    parse_scaled,
)
from app.models import (
    Category,
    ParameterDefinition,
    ParameterValue,
    Part,
)
from app.modules.audit.service import record_audit
from app.modules.category.schemas import (
    CategoryCreate,
    CategoryUpdate,
    CategoryView,
    ParameterDefinitionCreate,
    ParameterDefinitionUpdate,
    ParameterDefinitionView,
    ParameterValueInput,
)

_KEY_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_]{0,63}$")


@dataclass(frozen=True)
class EffectiveDefinition:
    definition: ParameterDefinition
    source_category: Category
    inherited: bool


@dataclass
class _DefinitionFields:
    key: str
    label: str
    data_type: str
    unit_family: str | None
    base_unit: str | None
    scale: int | None
    required: bool
    min_value: int | None
    max_value: int | None
    options: list[str] | None
    description: str | None
    sort_order: int


def normalize_parameter_key(value: str) -> str:
    key = value.strip().lower()
    if not _KEY_PATTERN.fullmatch(key):
        raise DomainValidationError(
            "parameter key must start with a lowercase letter or digit and contain only "
            "lowercase letters, digits, or '_'",
            code="invalid_parameter_key",
        )
    return key


def category_ancestor_chain(session: Session, category_id: str) -> list[Category]:
    category = session.get(Category, category_id)
    if category is None:
        raise NotFoundError("Category not found", code="category_not_found")
    chain = [category]
    seen = {category.id}
    current = category
    while current.parent_id is not None:
        parent = session.get(Category, current.parent_id)
        if parent is None:
            raise DomainValidationError("Category parent is missing", code="category_tree_invalid")
        if parent.id in seen:
            raise DomainValidationError("Category tree contains a cycle", code="category_cycle")
        seen.add(parent.id)
        chain.append(parent)
        current = parent
    chain.reverse()
    return chain


def category_descendant_ids(session: Session, category_id: str) -> list[str]:
    all_rows = session.execute(select(Category.id, Category.parent_id)).all()
    children: dict[str | None, list[str]] = {}
    for row_id, parent_id in all_rows:
        children.setdefault(parent_id, []).append(row_id)
    result: list[str] = []
    stack = [category_id]
    while stack:
        current = stack.pop()
        for child in children.get(current, []):
            if child not in result:
                result.append(child)
                stack.append(child)
    return result


def get_effective_definitions(session: Session, category_id: str) -> list[EffectiveDefinition]:
    chain = category_ancestor_chain(session, category_id)
    target_id = chain[-1].id
    merged: dict[str, EffectiveDefinition] = {}
    for category in chain:
        definitions = session.scalars(
            select(ParameterDefinition)
            .where(ParameterDefinition.category_id == category.id)
            .order_by(ParameterDefinition.sort_order, ParameterDefinition.label)
        ).all()
        for definition in definitions:
            merged[definition.key] = EffectiveDefinition(
                definition=definition,
                source_category=category,
                inherited=category.id != target_id,
            )
    return sorted(
        merged.values(),
        key=lambda item: (
            item.definition.sort_order,
            item.definition.label.casefold(),
            item.definition.key,
        ),
    )


def _definition_view(item: EffectiveDefinition) -> ParameterDefinitionView:
    definition = item.definition
    return ParameterDefinitionView(
        id=definition.id,
        category_id=definition.category_id,
        key=definition.key,
        label=definition.label,
        data_type=definition.data_type,
        unit_family=definition.unit_family,
        base_unit=definition.base_unit,
        scale=definition.scale,
        required=definition.required,
        min_value=(
            format_scaled(definition.min_value, definition.scale)
            if definition.data_type == "number"
            and definition.scale is not None
            and definition.min_value is not None
            else None
        ),
        max_value=(
            format_scaled(definition.max_value, definition.scale)
            if definition.data_type == "number"
            and definition.scale is not None
            and definition.max_value is not None
            else None
        ),
        options=list(definition.options_json or []),
        description=definition.description,
        sort_order=definition.sort_order,
        inherited=item.inherited,
        source_category_id=item.source_category.id,
        source_category_name=item.source_category.name,
    )


def definition_view(item: EffectiveDefinition) -> ParameterDefinitionView:
    """Public wrapper for stable parameter-definition response serialization."""
    return _definition_view(item)


def _clean_definition_text(
    *,
    data_type: str,
    unit_family: str | None,
    base_unit: str | None,
    scale: int | None,
    min_value: int | None,
    max_value: int | None,
    options: list[str] | None,
) -> None:
    if data_type == "number":
        if scale is None:
            raise DomainValidationError(
                "number parameters require scale", code="invalid_parameter_definition"
            )
        if unit_family is not None:
            if base_unit is None:
                raise DomainValidationError(
                    "unit_family requires base_unit", code="invalid_parameter_definition"
                )
            family = get_unit_family(unit_family)
            family.base_unit(base_unit)
        elif base_unit is not None:
            raise DomainValidationError(
                "base_unit requires unit_family", code="invalid_parameter_definition"
            )
        if options:
            raise DomainValidationError(
                "number parameters cannot have options", code="invalid_parameter_definition"
            )
        if min_value is not None and max_value is not None and min_value > max_value:
            raise DomainValidationError(
                "min_value must not exceed max_value",
                code="invalid_parameter_definition",
            )
        return
    if scale is not None or base_unit is not None or unit_family is not None:
        raise DomainValidationError(
            "only number parameters can define units or scale",
            code="invalid_parameter_definition",
        )
    if min_value is not None or max_value is not None:
        raise DomainValidationError(
            "only number parameters can define numeric bounds",
            code="invalid_parameter_definition",
        )
    if data_type == "enum":
        if not options:
            raise DomainValidationError(
                "enum parameters require at least one option",
                code="invalid_parameter_definition",
            )
        cleaned = [option.strip() for option in options]
        if any(not option or len(option) > 255 for option in cleaned):
            raise DomainValidationError(
                "enum options must be non-empty and at most 255 characters",
                code="invalid_parameter_definition",
            )
        if len(set(cleaned)) != len(cleaned):
            raise DomainValidationError(
                "enum options must be unique", code="invalid_parameter_definition"
            )
    elif options:
        raise DomainValidationError(
            "only enum parameters can have options",
            code="invalid_parameter_definition",
        )


def _create_fields(payload: ParameterDefinitionCreate) -> _DefinitionFields:
    key = normalize_parameter_key(payload.key)
    label = payload.label.strip()
    if not label:
        raise DomainValidationError("label must not be empty", code="invalid_parameter_definition")
    data_type = payload.data_type
    unit_family = payload.unit_family
    base_unit = payload.base_unit
    if unit_family is not None:
        try:
            family = get_unit_family(unit_family)
            base_unit = family.base_unit(base_unit or "")
        except ValueError as exc:
            raise DomainValidationError(str(exc), code="invalid_parameter_definition") from exc
    min_value = (
        parse_scaled(payload.min_value, payload.scale or 0, "min_value")
        if payload.min_value is not None and payload.scale is not None
        else None
    )
    max_value = (
        parse_scaled(payload.max_value, payload.scale or 0, "max_value")
        if payload.max_value is not None and payload.scale is not None
        else None
    )
    if data_type != "number" and (payload.min_value is not None or payload.max_value is not None):
        raise DomainValidationError(
            "only number parameters can define numeric bounds",
            code="invalid_parameter_definition",
        )
    _clean_definition_text(
        data_type=data_type,
        unit_family=unit_family,
        base_unit=base_unit,
        scale=payload.scale,
        min_value=min_value,
        max_value=max_value,
        options=payload.options,
    )
    options = None
    if data_type == "enum":
        options = [option.strip() for option in (payload.options or [])]
    return _DefinitionFields(
        key=key,
        label=label,
        data_type=data_type,
        unit_family=unit_family,
        base_unit=base_unit,
        scale=payload.scale,
        required=payload.required,
        min_value=min_value,
        max_value=max_value,
        options=options,
        description=payload.description.strip() if payload.description else None,
        sort_order=payload.sort_order,
    )


def _assert_override_compatible(parent: ParameterDefinition, child: _DefinitionFields) -> None:
    if parent.data_type != child.data_type:
        raise DomainValidationError(
            "A category parameter override must keep the parent data type",
            code="parameter_override_incompatible",
        )
    if child.data_type == "number":
        if (
            parent.unit_family != child.unit_family
            or parent.base_unit != child.base_unit
            or parent.scale != child.scale
        ):
            raise DomainValidationError(
                "A numeric parameter override must keep the parent unit family, "
                "base unit, and scale",
                code="parameter_override_incompatible",
            )
        if parent.min_value is not None and (
            child.min_value is None or child.min_value < parent.min_value
        ):
            raise DomainValidationError(
                "An override min_value must be within the parent range",
                code="parameter_override_incompatible",
            )
        if parent.max_value is not None and (
            child.max_value is None or child.max_value > parent.max_value
        ):
            raise DomainValidationError(
                "An override max_value must be within the parent range",
                code="parameter_override_incompatible",
            )
    if child.data_type == "enum":
        parent_options = set(parent.options_json or [])
        if not set(child.options or []).issubset(parent_options):
            raise DomainValidationError(
                "Enum override options must be a subset of the parent options",
                code="parameter_override_incompatible",
            )


class CategoryService:
    def __init__(self, db: Database) -> None:
        self.db = db

    # ------------------------------------------------------------------ categories
    def list_categories(self) -> list[CategoryView]:
        with self.db.session() as session:
            categories = list(
                session.scalars(
                    select(Category).order_by(Category.sort_order, Category.name, Category.id)
                ).all()
            )
            by_id = {category.id: category for category in categories}
            child_counts = {
                row[0]: row[1]
                for row in session.execute(
                    select(Category.parent_id, func.count())
                    .where(Category.parent_id.is_not(None))
                    .group_by(Category.parent_id)
                ).all()
            }
            part_counts = {
                row[0]: row[1]
                for row in session.execute(
                    select(Part.category_id, func.count()).group_by(Part.category_id)
                ).all()
            }
            views = [
                self._category_view(
                    category,
                    by_id,
                    child_count=child_counts.get(category.id, 0),
                    part_count=part_counts.get(category.id, 0),
                )
                for category in categories
            ]
            views.sort(
                key=lambda view: (
                    tuple(part.casefold() for part in view.path),
                    view.sort_order,
                    view.code,
                )
            )
            return views

    def get_category(self, category_id: str) -> CategoryView:
        with self.db.session() as session:
            category = session.get(Category, category_id)
            if category is None:
                raise NotFoundError("Category not found", code="category_not_found")
            all_categories = {row.id: row for row in session.scalars(select(Category)).all()}
            child_count = (
                session.scalar(
                    select(func.count())
                    .select_from(Category)
                    .where(Category.parent_id == category_id)
                )
                or 0
            )
            part_count = (
                session.scalar(
                    select(func.count()).select_from(Part).where(Part.category_id == category_id)
                )
                or 0
            )
            return self._category_view(
                category, all_categories, child_count=child_count, part_count=part_count
            )

    def _category_view(
        self,
        category: Category,
        by_id: dict[str, Category],
        *,
        child_count: int,
        part_count: int,
    ) -> CategoryView:
        names: list[str] = [category.name]
        ids: list[str] = [category.id]
        current = category
        seen = {category.id}
        while current.parent_id is not None:
            parent = by_id.get(current.parent_id)
            if parent is None or parent.id in seen:
                break
            seen.add(parent.id)
            names.append(parent.name)
            ids.append(parent.id)
            current = parent
        names.reverse()
        ids.reverse()
        return CategoryView(
            id=category.id,
            parent_id=category.parent_id,
            code=category.code,
            name=category.name,
            status=category.status,
            sort_order=category.sort_order,
            path=names,
            path_ids=ids,
            child_count=child_count,
            part_count=part_count,
        )

    def create_category(self, ctx: ServiceContext, payload: CategoryCreate) -> CategoryView:
        code = normalize_code(payload.code, field="category_code")
        name = payload.name.strip()
        if not name:
            raise DomainValidationError("name must not be empty", code="invalid_category")

        def operation(session: Session) -> CategoryView:
            if session.scalar(select(Category.id).where(Category.code == code)):
                raise ConflictError("category_code_exists", "Category code is already in use")
            if payload.parent_id is not None:
                parent = session.get(Category, payload.parent_id)
                if parent is None:
                    raise NotFoundError("Parent category not found", code="category_not_found")
                if parent.status != "active":
                    raise ConflictError(
                        "category_parent_disabled",
                        "A category cannot be created under a disabled parent",
                    )
            self._assert_sibling_name_unique(session, parent_id=payload.parent_id, name=name)
            category = Category(
                parent_id=payload.parent_id,
                code=code,
                name=name,
                status=payload.status,
                sort_order=payload.sort_order,
            )
            session.add(category)
            session.flush()
            record_audit(
                session,
                ctx,
                action="category.create",
                target_type="category",
                target_id=category.id,
                summary=f"Created category {code}",
                details={"code": code, "parent_id": category.parent_id},
            )
            by_id = {category.id: category}
            if category.parent_id:
                parent = session.get(Category, category.parent_id)
                if parent is not None:
                    by_id[parent.id] = parent
            return self._category_view(category, by_id, child_count=0, part_count=0)

        return self.db.run_write(operation)

    def update_category(
        self, ctx: ServiceContext, category_id: str, payload: CategoryUpdate
    ) -> CategoryView:
        fields = payload.model_fields_set
        if not fields:
            return self.get_category(category_id)

        def operation(session: Session) -> CategoryView:
            category = session.get(Category, category_id)
            if category is None:
                raise NotFoundError("Category not found", code="category_not_found")
            changes: dict[str, Any] = {}
            new_parent_id = category.parent_id
            if "parent_id" in fields:
                new_parent_id = payload.parent_id
                if new_parent_id == category.id:
                    raise ConflictError("category_cycle", "A category cannot be its own parent")
                if new_parent_id is not None:
                    parent = session.get(Category, new_parent_id)
                    if parent is None:
                        raise NotFoundError("Parent category not found", code="category_not_found")
                    if parent.status != "active":
                        raise ConflictError(
                            "category_parent_disabled",
                            "A category cannot be moved under a disabled parent",
                        )
                    if new_parent_id in category_descendant_ids(session, category.id):
                        raise ConflictError(
                            "category_cycle", "A category cannot be moved under its descendant"
                        )
            if "status" in fields:
                if payload.status is None:
                    raise DomainValidationError("status must not be null")
                if payload.status == "disabled" and category.status != "disabled":
                    active_children = (
                        session.scalar(
                            select(func.count())
                            .select_from(Category)
                            .where(
                                Category.parent_id == category.id,
                                Category.status == "active",
                            )
                        )
                        or 0
                    )
                    if active_children:
                        raise ConflictError(
                            "category_has_active_children",
                            "Disable active child categories first",
                        )
                    active_parts = (
                        session.scalar(
                            select(func.count())
                            .select_from(Part)
                            .where(
                                Part.category_id == category.id,
                                Part.status == "active",
                            )
                        )
                        or 0
                    )
                    if active_parts:
                        raise ConflictError(
                            "category_has_active_parts",
                            "Move or deactivate active parts before disabling this category",
                        )
                if payload.status == "active":
                    parent = (
                        session.get(Category, new_parent_id) if new_parent_id is not None else None
                    )
                    if parent is not None and parent.status != "active":
                        raise ConflictError(
                            "category_parent_disabled",
                            "A category cannot be active under a disabled parent",
                        )
                if payload.status != category.status:
                    category.status = payload.status
                    changes["status"] = payload.status
            if "parent_id" in fields and new_parent_id != category.parent_id:
                if category.status == "active" and new_parent_id is not None:
                    parent = session.get(Category, new_parent_id)
                    if parent is not None and parent.status != "active":
                        raise ConflictError(
                            "category_parent_disabled",
                            "An active category cannot move under a disabled parent",
                        )
                self._assert_sibling_name_unique(
                    session,
                    parent_id=new_parent_id,
                    name=category.name,
                    exclude_id=category.id,
                )
                category.parent_id = new_parent_id
                changes["parent_id"] = new_parent_id
            if "code" in fields:
                if payload.code is None:
                    raise DomainValidationError("code must not be null")
                code = normalize_code(payload.code, field="category_code")
                other = session.scalar(
                    select(Category.id).where(Category.code == code, Category.id != category.id)
                )
                if other:
                    raise ConflictError("category_code_exists", "Category code is already in use")
                if code != category.code:
                    category.code = code
                    changes["code"] = code
            if "name" in fields:
                if payload.name is None:
                    raise DomainValidationError("name must not be null")
                name = payload.name.strip()
                if not name:
                    raise DomainValidationError("name must not be empty", code="invalid_category")
                self._assert_sibling_name_unique(
                    session,
                    parent_id=new_parent_id,
                    name=name,
                    exclude_id=category.id,
                )
                if name != category.name:
                    category.name = name
                    changes["name"] = name
            if "sort_order" in fields:
                if payload.sort_order is None:
                    raise DomainValidationError("sort_order must not be null")
                if payload.sort_order != category.sort_order:
                    category.sort_order = payload.sort_order
                    changes["sort_order"] = payload.sort_order
            if not changes:
                return self.get_category(category_id)
            record_audit(
                session,
                ctx,
                action="category.update",
                target_type="category",
                target_id=category.id,
                summary=f"Updated category {category.code}",
                details={"changed": sorted(changes)},
            )
            session.flush()
            session.expire(category)
            category = session.get(Category, category_id)
            assert category is not None
            all_categories = {row.id: row for row in session.scalars(select(Category)).all()}
            child_count = (
                session.scalar(
                    select(func.count())
                    .select_from(Category)
                    .where(Category.parent_id == category_id)
                )
                or 0
            )
            part_count = (
                session.scalar(
                    select(func.count()).select_from(Part).where(Part.category_id == category_id)
                )
                or 0
            )
            return self._category_view(
                category, all_categories, child_count=child_count, part_count=part_count
            )

        return self.db.run_write(operation)

    def _assert_sibling_name_unique(
        self,
        session: Session,
        *,
        parent_id: str | None,
        name: str,
        exclude_id: str | None = None,
    ) -> None:
        stmt = select(Category).where(
            Category.parent_id.is_(None) if parent_id is None else Category.parent_id == parent_id
        )
        for existing in session.scalars(stmt).all():
            if exclude_id and existing.id == exclude_id:
                continue
            if existing.name.casefold() == name.casefold():
                raise ConflictError(
                    "category_name_exists",
                    "A sibling category with this name already exists",
                )

    # ------------------------------------------------------------------ parameter templates
    def list_effective_definitions(self, category_id: str) -> list[ParameterDefinitionView]:
        with self.db.session() as session:
            items = get_effective_definitions(session, category_id)
            return [_definition_view(item) for item in items]

    def create_definition(
        self,
        ctx: ServiceContext,
        category_id: str,
        payload: ParameterDefinitionCreate,
    ) -> ParameterDefinitionView:
        fields = _create_fields(payload)

        def operation(session: Session) -> ParameterDefinitionView:
            category = session.get(Category, category_id)
            if category is None:
                raise NotFoundError("Category not found", code="category_not_found")
            if category.status != "active":
                raise ConflictError(
                    "category_disabled", "Cannot edit parameters of a disabled category"
                )
            if session.scalar(
                select(ParameterDefinition.id).where(
                    ParameterDefinition.category_id == category_id,
                    ParameterDefinition.key == fields.key,
                )
            ):
                raise ConflictError(
                    "parameter_key_exists",
                    "This category already defines this parameter key",
                )
            ancestors = category_ancestor_chain(session, category_id)[:-1]
            parent_definition = None
            for ancestor in reversed(ancestors):
                candidate = session.scalar(
                    select(ParameterDefinition).where(
                        ParameterDefinition.category_id == ancestor.id,
                        ParameterDefinition.key == fields.key,
                    )
                )
                if candidate is not None:
                    parent_definition = candidate
                    break
            if parent_definition is not None:
                _assert_override_compatible(parent_definition, fields)
            descendants = category_descendant_ids(session, category_id)
            if descendants and session.scalar(
                select(ParameterDefinition.id)
                .where(
                    ParameterDefinition.category_id.in_(descendants),
                    ParameterDefinition.key == fields.key,
                )
                .limit(1)
            ):
                raise ConflictError(
                    "parameter_key_used_by_descendant",
                    "A descendant category already uses this parameter key",
                )
            definition = ParameterDefinition(
                category_id=category_id,
                key=fields.key,
                label=fields.label,
                data_type=fields.data_type,
                unit_family=fields.unit_family,
                base_unit=fields.base_unit,
                scale=fields.scale,
                required=fields.required,
                min_value=fields.min_value,
                max_value=fields.max_value,
                options_json=fields.options,
                description=fields.description,
                sort_order=fields.sort_order,
            )
            session.add(definition)
            session.flush()
            record_audit(
                session,
                ctx,
                action="parameter_definition.create",
                target_type="parameter_definition",
                target_id=definition.id,
                summary=f"Created parameter {fields.key}",
                details={"category_id": category_id, "key": fields.key},
            )
            return _definition_view(
                EffectiveDefinition(
                    definition=definition,
                    source_category=category,
                    inherited=False,
                )
            )

        return self.db.run_write(operation)

    def update_definition(
        self,
        ctx: ServiceContext,
        category_id: str,
        definition_id: str,
        payload: ParameterDefinitionUpdate,
    ) -> ParameterDefinitionView:
        fields = payload.model_fields_set
        if not fields:
            with self.db.session() as session:
                items = get_effective_definitions(session, category_id)
                match = next((item for item in items if item.definition.id == definition_id), None)
                if match is None or match.definition.category_id != category_id:
                    raise NotFoundError(
                        "Parameter definition not found", code="parameter_definition_not_found"
                    )
                return _definition_view(match)

        def operation(session: Session) -> ParameterDefinitionView:
            definition = session.scalar(
                select(ParameterDefinition).where(
                    ParameterDefinition.id == definition_id,
                    ParameterDefinition.category_id == category_id,
                )
            )
            if definition is None:
                raise NotFoundError(
                    "Parameter definition not found", code="parameter_definition_not_found"
                )
            if "label" in fields:
                if payload.label is None or not payload.label.strip():
                    raise DomainValidationError(
                        "label must not be empty", code="invalid_parameter_definition"
                    )
                definition.label = payload.label.strip()
            if "required" in fields:
                if payload.required is None:
                    raise DomainValidationError("required must not be null")
                definition.required = payload.required
            if "description" in fields:
                definition.description = (
                    payload.description.strip() if payload.description else None
                )
            if "sort_order" in fields:
                if payload.sort_order is None:
                    raise DomainValidationError("sort_order must not be null")
                definition.sort_order = payload.sort_order

            if definition.data_type == "number":
                new_min = definition.min_value
                new_max = definition.max_value
                if "min_value" in fields:
                    if payload.min_value is None:
                        new_min = None
                    else:
                        if definition.scale is None:
                            raise DomainValidationError(
                                "number parameter is missing scale",
                                code="invalid_parameter_definition",
                            )
                        new_min = parse_scaled(payload.min_value, definition.scale, "min_value")
                if "max_value" in fields:
                    if payload.max_value is None:
                        new_max = None
                    else:
                        if definition.scale is None:
                            raise DomainValidationError(
                                "number parameter is missing scale",
                                code="invalid_parameter_definition",
                            )
                        new_max = parse_scaled(payload.max_value, definition.scale, "max_value")
                if "options" in fields and payload.options:
                    raise DomainValidationError(
                        "number parameters cannot have options",
                        code="invalid_parameter_definition",
                    )
                if new_min is not None and new_max is not None and new_min > new_max:
                    raise DomainValidationError(
                        "min_value must not exceed max_value",
                        code="invalid_parameter_definition",
                    )
                parent = self._nearest_ancestor_definition(session, category_id, definition.key)
                check = _DefinitionFields(
                    key=definition.key,
                    label=definition.label,
                    data_type=definition.data_type,
                    unit_family=definition.unit_family,
                    base_unit=definition.base_unit,
                    scale=definition.scale,
                    required=definition.required,
                    min_value=new_min,
                    max_value=new_max,
                    options=definition.options_json,
                    description=definition.description,
                    sort_order=definition.sort_order,
                )
                if parent is not None:
                    _assert_override_compatible(parent, check)
                if new_min != definition.min_value or new_max != definition.max_value:
                    self._assert_existing_values_in_range(
                        session, definition, new_min=new_min, new_max=new_max
                    )
                    self._assert_descendant_definitions_compatible(session, definition, check)
                    definition.min_value = new_min
                    definition.max_value = new_max
            elif definition.data_type == "enum":
                if "options" in fields:
                    if payload.options is None:
                        raise DomainValidationError(
                            "enum parameters require at least one option",
                            code="invalid_parameter_definition",
                        )
                    cleaned = [option.strip() for option in payload.options]
                    if (
                        not cleaned
                        or any(not option or len(option) > 255 for option in cleaned)
                        or len(set(cleaned)) != len(cleaned)
                    ):
                        raise DomainValidationError(
                            "enum options must be unique, non-empty, and at most 255 characters",
                            code="invalid_parameter_definition",
                        )
                    self._assert_existing_enum_values(session, definition, cleaned)
                    check = _DefinitionFields(
                        key=definition.key,
                        label=definition.label,
                        data_type=definition.data_type,
                        unit_family=None,
                        base_unit=None,
                        scale=None,
                        required=definition.required,
                        min_value=None,
                        max_value=None,
                        options=cleaned,
                        description=definition.description,
                        sort_order=definition.sort_order,
                    )
                    parent = self._nearest_ancestor_definition(session, category_id, definition.key)
                    if parent is not None:
                        _assert_override_compatible(parent, check)
                    self._assert_descendant_definitions_compatible(session, definition, check)
                    definition.options_json = cleaned
                if "min_value" in fields or "max_value" in fields:
                    if payload.min_value is not None or payload.max_value is not None:
                        raise DomainValidationError(
                            "enum parameters cannot define numeric bounds",
                            code="invalid_parameter_definition",
                        )
            else:
                if "min_value" in fields and payload.min_value is not None:
                    raise DomainValidationError(
                        "only number parameters can define numeric bounds",
                        code="invalid_parameter_definition",
                    )
                if "max_value" in fields and payload.max_value is not None:
                    raise DomainValidationError(
                        "only number parameters can define numeric bounds",
                        code="invalid_parameter_definition",
                    )
                if "options" in fields and payload.options:
                    raise DomainValidationError(
                        "only enum parameters can have options",
                        code="invalid_parameter_definition",
                    )
            record_audit(
                session,
                ctx,
                action="parameter_definition.update",
                target_type="parameter_definition",
                target_id=definition.id,
                summary=f"Updated parameter {definition.key}",
                details={"category_id": category_id, "changed": sorted(fields)},
            )
            session.flush()
            category = session.get(Category, category_id)
            assert category is not None
            return _definition_view(
                EffectiveDefinition(
                    definition=definition,
                    source_category=category,
                    inherited=False,
                )
            )

        return self.db.run_write(operation)

    def delete_definition(self, ctx: ServiceContext, category_id: str, definition_id: str) -> None:
        def operation(session: Session) -> None:
            definition = session.scalar(
                select(ParameterDefinition).where(
                    ParameterDefinition.id == definition_id,
                    ParameterDefinition.category_id == category_id,
                )
            )
            if definition is None:
                raise NotFoundError(
                    "Parameter definition not found", code="parameter_definition_not_found"
                )
            if session.scalar(
                select(ParameterValue.id)
                .where(ParameterValue.definition_id == definition.id)
                .limit(1)
            ):
                raise ConflictError(
                    "parameter_definition_in_use",
                    "Parameter definition has recorded values",
                )
            descendants = category_descendant_ids(session, category_id)
            if descendants and session.scalar(
                select(ParameterDefinition.id)
                .where(
                    ParameterDefinition.category_id.in_(descendants),
                    ParameterDefinition.key == definition.key,
                )
                .limit(1)
            ):
                raise ConflictError(
                    "parameter_definition_in_use",
                    "A descendant category overrides this parameter",
                )
            session.delete(definition)
            record_audit(
                session,
                ctx,
                action="parameter_definition.delete",
                target_type="parameter_definition",
                target_id=definition.id,
                summary=f"Deleted parameter {definition.key}",
                details={"category_id": category_id, "key": definition.key},
            )

        self.db.run_write(operation)

    def _nearest_ancestor_definition(
        self, session: Session, category_id: str, key: str
    ) -> ParameterDefinition | None:
        chain = category_ancestor_chain(session, category_id)[:-1]
        for ancestor in reversed(chain):
            definition = session.scalar(
                select(ParameterDefinition).where(
                    ParameterDefinition.category_id == ancestor.id,
                    ParameterDefinition.key == key,
                )
            )
            if definition is not None:
                return definition
        return None

    def _assert_existing_values_in_range(
        self,
        session: Session,
        definition: ParameterDefinition,
        *,
        new_min: int | None,
        new_max: int | None,
    ) -> None:
        conditions = []
        if new_min is not None:
            conditions.append(ParameterValue.value_number < new_min)
        if new_max is not None:
            conditions.append(ParameterValue.value_number > new_max)
        if conditions:
            count = (
                session.scalar(
                    select(func.count())
                    .select_from(ParameterValue)
                    .where(
                        ParameterValue.definition_id == definition.id,
                        ParameterValue.value_number.is_not(None),
                        *conditions,
                    )
                )
                or 0
            )
            if count:
                raise ConflictError(
                    "parameter_range_conflict",
                    "Existing parameter values fall outside the new range",
                    details={"outside_range": count},
                )

    def _assert_existing_enum_values(
        self, session: Session, definition: ParameterDefinition, options: list[str]
    ) -> None:
        count = (
            session.scalar(
                select(func.count())
                .select_from(ParameterValue)
                .where(
                    ParameterValue.definition_id == definition.id,
                    ParameterValue.value_option.is_not(None),
                    ParameterValue.value_option.not_in(options),
                )
            )
            or 0
        )
        if count:
            raise ConflictError(
                "parameter_option_conflict",
                "Existing parameter values use removed options",
                details={"invalid_values": count},
            )

    def _assert_descendant_definitions_compatible(
        self,
        session: Session,
        definition: ParameterDefinition,
        parent_fields: _DefinitionFields,
    ) -> None:
        descendants = category_descendant_ids(session, definition.category_id)
        if not descendants:
            return
        children = session.scalars(
            select(ParameterDefinition).where(
                ParameterDefinition.category_id.in_(descendants),
                ParameterDefinition.key == definition.key,
            )
        ).all()
        for child in children:
            child_fields = _DefinitionFields(
                key=child.key,
                label=child.label,
                data_type=child.data_type,
                unit_family=child.unit_family,
                base_unit=child.base_unit,
                scale=child.scale,
                required=child.required,
                min_value=child.min_value,
                max_value=child.max_value,
                options=child.options_json,
                description=child.description,
                sort_order=child.sort_order,
            )
            # Use a lightweight object with the expected attributes.
            temp = ParameterDefinition(
                category_id=definition.category_id,
                key=parent_fields.key,
                label=parent_fields.label,
                data_type=parent_fields.data_type,
                unit_family=parent_fields.unit_family,
                base_unit=parent_fields.base_unit,
                scale=parent_fields.scale,
                required=parent_fields.required,
                min_value=parent_fields.min_value,
                max_value=parent_fields.max_value,
                options_json=parent_fields.options,
            )
            try:
                _assert_override_compatible(temp, child_fields)
            except DomainValidationError as exc:
                raise ConflictError(
                    "parameter_override_conflict",
                    "A descendant category parameter would become incompatible",
                ) from exc

    # ------------------------------------------------------------------ parameter values
    def validate_parameter_values(
        self,
        session: Session,
        category_id: str,
        inputs: list[ParameterValueInput],
        *,
        require_required: bool = True,
    ) -> list[dict[str, Any]]:
        items = get_effective_definitions(session, category_id)
        by_id = {item.definition.id: item for item in items}
        seen: set[str] = set()
        rows: list[dict[str, Any]] = []
        for item in inputs:
            if item.definition_id in seen:
                raise DomainValidationError(
                    "Duplicate parameter definition in request",
                    code="duplicate_parameter_value",
                    details={"definition_id": item.definition_id},
                )
            seen.add(item.definition_id)
            effective = by_id.get(item.definition_id)
            if effective is None:
                raise DomainValidationError(
                    "Parameter definition does not belong to this category template",
                    code="unknown_parameter_definition",
                    details={"definition_id": item.definition_id},
                )
            definition = effective.definition
            row: dict[str, Any] = {
                "definition_id": definition.id,
                "value_text": None,
                "value_number": None,
                "value_bool": None,
                "value_option": None,
            }
            value = item.value
            if definition.data_type == "text":
                if not isinstance(value, str) or not value.strip():
                    raise DomainValidationError(
                        f"{definition.label} must be a non-empty text value",
                        code="invalid_parameter_value",
                        details={"definition_id": definition.id},
                    )
                if len(value) > 4000:
                    raise DomainValidationError(
                        f"{definition.label} is too long",
                        code="invalid_parameter_value",
                        details={"definition_id": definition.id},
                    )
                row["value_text"] = value.strip()
            elif definition.data_type == "boolean":
                if not isinstance(value, bool):
                    raise DomainValidationError(
                        f"{definition.label} must be a boolean",
                        code="invalid_parameter_value",
                        details={"definition_id": definition.id},
                    )
                row["value_bool"] = value
            elif definition.data_type == "enum":
                if not isinstance(value, str) or value not in (definition.options_json or []):
                    raise DomainValidationError(
                        f"{definition.label} must be one of the configured options",
                        code="invalid_parameter_value",
                        details={"definition_id": definition.id},
                    )
                row["value_option"] = value
            elif definition.data_type == "number":
                if not isinstance(value, str):
                    raise DomainValidationError(
                        f"{definition.label} must be provided as a decimal string",
                        code="invalid_parameter_value",
                        details={"definition_id": definition.id},
                    )
                if definition.scale is None:
                    raise DomainValidationError(
                        f"{definition.label} is missing a numeric scale",
                        code="invalid_parameter_definition",
                    )
                try:
                    source_unit = item.unit or definition.base_unit
                    if definition.unit_family:
                        if source_unit is None:
                            raise ValueError("unit is required")
                        decimal_value = convert_decimal(
                            parse_decimal(value, definition.label),
                            source_unit,
                            definition.base_unit or "",
                            definition.unit_family,
                        )
                    else:
                        if item.unit is not None:
                            raise ValueError("unit is not defined for this parameter")
                        decimal_value = parse_decimal(value, definition.label)
                    number = parse_scaled(decimal_value, definition.scale, definition.label)
                except ValueError as exc:
                    raise DomainValidationError(
                        f"{definition.label}: {exc}",
                        code="invalid_parameter_value",
                        details={"definition_id": definition.id},
                    ) from exc
                if definition.min_value is not None and number < definition.min_value:
                    raise DomainValidationError(
                        f"{definition.label} is below the minimum",
                        code="invalid_parameter_value",
                        details={"definition_id": definition.id},
                    )
                if definition.max_value is not None and number > definition.max_value:
                    raise DomainValidationError(
                        f"{definition.label} is above the maximum",
                        code="invalid_parameter_value",
                        details={"definition_id": definition.id},
                    )
                row["value_number"] = number
            rows.append(row)
        if require_required:
            missing = [
                {
                    "definition_id": item.definition.id,
                    "key": item.definition.key,
                    "label": item.definition.label,
                }
                for item in items
                if item.definition.required and item.definition.id not in seen
            ]
            if missing:
                raise DomainValidationError(
                    "Required category parameters are missing",
                    code="required_parameters_missing",
                    details={"missing": missing},
                )
        return rows

    def find_category_by_code(self, session: Session, code: str) -> Category | None:
        normalized = code.strip().upper()
        return session.scalar(select(Category).where(Category.code == normalized))


def parse_decimal(value: str, field: str):  # type: ignore[no-untyped-def]
    from decimal import Decimal, InvalidOperation

    try:
        decimal_value = Decimal(value.strip())
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("must be a valid decimal") from exc
    if not decimal_value.is_finite():
        raise ValueError("must be a finite decimal")
    return decimal_value
