"""Parts, manufacturers, suppliers, tags, channels, and bulk edit services."""

from __future__ import annotations

import unicodedata
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.context import ServiceContext
from app.core.db import Database
from app.core.errors import ConflictError, DomainValidationError, NotFoundError
from app.core.pagination import PageParams, resolve_sort
from app.core.schemas import Page, make_page
from app.core.units import (
    normalize_unit,
)
from app.models import (
    Category,
    Manufacturer,
    Supplier,
    SupplierPart,
    Tag,
)
from app.modules.audit.service import record_audit
from app.modules.material.schemas import (
    ManufacturerUpdate,
    SupplierPartView,
    SupplierUpdate,
)

INTEGER_UNITS = frozenset({"pcs", "set", "pair", "box", "tube", "tray", "sheet", "roll"})


def normalize_mpn(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = unicodedata.normalize("NFKC", value)
    normalized = "".join(normalized.split()).upper()
    return normalized or None


def _normalize_party_name(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value)
    normalized = " ".join(normalized.split()).casefold()
    return normalized


def _clean_text(value: str | None, field: str, max_length: int) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > max_length:
        raise DomainValidationError(f"{field} must be at most {max_length} characters")
    return cleaned


def _clean_required_text(value: str, field: str, max_length: int) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise DomainValidationError(f"{field} must not be empty")
    if len(cleaned) > max_length:
        raise DomainValidationError(f"{field} must be at most {max_length} characters")
    return cleaned


def _clean_url(value: str | None, field: str) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > 2048:
        raise DomainValidationError(f"{field} must be at most 2048 characters")
    parsed = urlsplit(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise DomainValidationError(f"{field} must be an absolute http(s) URL", code="invalid_url")
    if parsed.username or parsed.password:
        raise DomainValidationError(f"{field} must not contain credentials", code="invalid_url")
    return cleaned


def _normalize_quantity_unit(value: str) -> str:
    unit = normalize_unit(value).strip()
    if not unit:
        raise DomainValidationError("base_unit must not be empty")
    if len(unit) > 32:
        raise DomainValidationError("base_unit must be at most 32 characters")
    return unit


def _validate_integer_unit(unit: str, scale: int) -> None:
    if unit in INTEGER_UNITS and scale != 0:
        raise DomainValidationError(
            f"base_unit {unit!r} requires quantity_scale 0",
            code="invalid_quantity_scale",
        )


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _tag_payload(names: list[str]) -> list[tuple[str, str]]:
    result: list[tuple[str, str]] = []
    seen: set[str] = set()
    for raw in names:
        name = raw.strip()
        if not name:
            continue
        if len(name) > 64:
            raise DomainValidationError("Tag names must be at most 64 characters")
        normalized = unicodedata.normalize("NFKC", name).casefold()
        if normalized in seen:
            continue
        seen.add(normalized)
        result.append((name, normalized))
    if len(result) > 50:
        raise DomainValidationError("A part can have at most 50 tags")
    return result


def _resolve_tags(session: Session, names: list[str]) -> list[Tag]:
    tags: list[Tag] = []
    for name, normalized in _tag_payload(names):
        tag = session.scalar(select(Tag).where(Tag.normalized_name == normalized))
        if tag is None:
            tag = Tag(name=name, normalized_name=normalized)
            session.add(tag)
            _flush(session)
        tags.append(tag)
    return tags


def _flush(session: Session) -> None:
    try:
        session.flush()
    except IntegrityError as exc:
        raise ConflictError(
            "constraint_conflict", "The change conflicts with existing data"
        ) from exc


def _party_view(row: Manufacturer | Supplier, view_type: type[Any]) -> Any:
    return view_type(
        id=row.id,
        name=row.name,
        website=row.website,
        status=row.status,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


class DirectoryService:
    """Shared CRUD rules for manufacturers and suppliers (both are reference data)."""

    def __init__(
        self,
        db: Database,
        *,
        model: type[Manufacturer] | type[Supplier],
        view_type: type[Any],
        label: str,
    ) -> None:
        self.db = db
        self.model = model
        self.view_type = view_type
        self.label = label

    def list(
        self,
        *,
        page: PageParams,
        q: str | None = None,
        status: str | None = None,
        sort: str | None = None,
    ) -> Page[Any]:
        allowed = {
            "name": self.model.name,
            "created_at": self.model.created_at,
            "updated_at": self.model.updated_at,
        }
        column, descending = resolve_sort(sort, allowed, "name")
        with self.db.session() as session:
            conditions = []
            if q:
                pattern = f"%{_escape_like(q.strip().lower())}%"
                conditions.append(func.lower(self.model.name).like(pattern, escape="\\"))
            if status:
                if status not in {"active", "disabled"}:
                    raise DomainValidationError("status must be active or disabled")
                conditions.append(self.model.status == status)
            total = (
                session.scalar(select(func.count()).select_from(self.model).where(*conditions)) or 0
            )
            order = column.desc() if descending else column.asc()
            rows = session.scalars(
                select(self.model)
                .where(*conditions)
                .order_by(order, self.model.id)
                .offset(page.offset)
                .limit(page.page_size)
            ).all()
            return make_page(
                [_party_view(row, self.view_type) for row in rows],
                total,
                page.page,
                page.page_size,
            )

    def get(self, party_id: str) -> Any:
        with self.db.session() as session:
            row = session.get(self.model, party_id)
            if row is None:
                raise NotFoundError(
                    f"{self.label.capitalize()} not found",
                    code=f"{self.label}_not_found",
                )
            return _party_view(row, self.view_type)

    def create(
        self,
        ctx: ServiceContext,
        *,
        name: str,
        website: str | None,
        status: str,
    ) -> Any:
        cleaned_name = _clean_required_text(name, "name", 160)
        cleaned_website = _clean_url(website, "website")
        normalized = _normalize_party_name(cleaned_name)

        def operation(session: Session) -> Any:
            duplicate = session.scalar(
                select(self.model.id).where(self.model.normalized_name == normalized)
            )
            if duplicate:
                raise ConflictError(
                    f"{self.label}_name_exists",
                    f"A {self.label} with this name already exists",
                )
            row = self.model(
                name=cleaned_name,
                normalized_name=normalized,
                website=cleaned_website,
                status=status,
            )
            session.add(row)
            _flush(session)
            record_audit(
                session,
                ctx,
                action=f"{self.label}.create",
                target_type=self.label,
                target_id=row.id,
                summary=f"Created {self.label} {cleaned_name}",
            )
            return _party_view(row, self.view_type)

        return self.db.run_write(operation)

    def update(
        self,
        ctx: ServiceContext,
        party_id: str,
        payload: ManufacturerUpdate | SupplierUpdate,
    ) -> Any:
        fields = payload.model_fields_set
        if not fields:
            return self.get(party_id)

        def operation(session: Session) -> Any:
            row = session.get(self.model, party_id)
            if row is None:
                raise NotFoundError(
                    f"{self.label.capitalize()} not found",
                    code=f"{self.label}_not_found",
                )
            changes: list[str] = []
            if "name" in fields:
                if payload.name is None:
                    raise DomainValidationError("name must not be null")
                name = _clean_required_text(payload.name, "name", 160)
                normalized = _normalize_party_name(name)
                other = session.scalar(
                    select(self.model.id).where(
                        self.model.normalized_name == normalized,
                        self.model.id != row.id,
                    )
                )
                if other:
                    raise ConflictError(
                        f"{self.label}_name_exists",
                        f"A {self.label} with this name already exists",
                    )
                if name != row.name:
                    row.name = name
                    row.normalized_name = normalized
                    changes.append("name")
            if "website" in fields:
                website = _clean_url(payload.website, "website")
                if website != row.website:
                    row.website = website
                    changes.append("website")
            if "status" in fields:
                if payload.status is None:
                    raise DomainValidationError("status must not be null")
                if payload.status != row.status:
                    row.status = payload.status
                    changes.append("status")
            if not changes:
                return _party_view(row, self.view_type)
            record_audit(
                session,
                ctx,
                action=f"{self.label}.update",
                target_type=self.label,
                target_id=row.id,
                summary=f"Updated {self.label} {row.name}",
                details={"changed": changes},
            )
            _flush(session)
            return _party_view(row, self.view_type)

        return self.db.run_write(operation)


def _category_paths(categories: dict[str, Category]) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {}
    for category in categories.values():
        names: list[str] = [category.name]
        seen = {category.id}
        current = category
        while current.parent_id is not None:
            parent = categories.get(current.parent_id)
            if parent is None or parent.id in seen:
                break
            seen.add(parent.id)
            names.append(parent.name)
            current = parent
        names.reverse()
        result[category.id] = names
    return result


def _supplier_part_view(row: SupplierPart) -> SupplierPartView:
    return SupplierPartView(
        id=row.id,
        part_id=row.part_id,
        supplier_id=row.supplier_id,
        supplier_name=row.supplier.name,
        sku=row.sku,
        url=row.url,
        observed_at=row.observed_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )
