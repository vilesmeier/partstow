"""BOM line matching rules and designator/quantity helpers."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.errors import DomainValidationError
from app.core.units import normalize_unit, parse_scaled
from app.models import Manufacturer, Part
from app.modules.material.service import normalize_mpn

_DESIGNATOR_SPLIT = re.compile(r"[\s,;]+")


def normalize_party_name(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value)
    return " ".join(normalized.split()).casefold()


def normalize_designators(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def designator_tokens(value: str | None) -> list[str]:
    if not value:
        return []
    tokens = [
        unicodedata.normalize("NFKC", token).upper()
        for token in _DESIGNATOR_SPLIT.split(value.strip())
        if token
    ]
    return tokens


def has_duplicate_designators(value: str | None) -> bool:
    tokens = designator_tokens(value)
    return len(tokens) != len(set(tokens))


def validate_designators(value: str | None, *, exclude_tokens: set[str] | None = None) -> None:
    if has_duplicate_designators(value):
        raise DomainValidationError(
            "Designators must not contain duplicates",
            code="duplicate_bom_designator",
        )
    overlap = set(designator_tokens(value)) & (exclude_tokens or set())
    if overlap:
        raise DomainValidationError(
            "Designators are already used in this BOM version",
            code="duplicate_bom_designator",
            details={"duplicate": sorted(overlap)},
        )


def clean_unit(value: str | None, *, field: str = "unit") -> str | None:
    if value is None:
        return None
    unit = normalize_unit(value).strip()
    if not unit:
        raise DomainValidationError(f"{field} must not be empty")
    if len(unit) > 32:
        raise DomainValidationError(f"{field} must be at most 32 characters")
    return unit


def parse_bom_quantity(value: str, scale: int | None = None) -> tuple[int, int]:
    cleaned = value.strip()
    if not cleaned:
        raise DomainValidationError("quantity must not be empty", code="invalid_quantity")
    try:
        decimal_value = Decimal(cleaned)
    except (InvalidOperation, ValueError) as exc:
        raise DomainValidationError(
            "quantity must be a valid decimal", code="invalid_quantity"
        ) from exc
    if not decimal_value.is_finite():
        raise DomainValidationError("quantity must be a finite decimal", code="invalid_quantity")
    resolved_scale = scale
    if resolved_scale is None:
        exponent = decimal_value.as_tuple().exponent
        resolved_scale = max(0, -exponent)
        if resolved_scale > 9:
            raise DomainValidationError(
                "quantity allows at most 9 decimal places", code="invalid_quantity"
            )
    try:
        scaled = parse_scaled(decimal_value, resolved_scale, "quantity")
    except ValueError as exc:
        raise DomainValidationError(str(exc), code="invalid_quantity") from exc
    if scaled <= 0:
        raise DomainValidationError("quantity must be greater than zero", code="invalid_quantity")
    return scaled, resolved_scale


def parse_bom_quantity_with_existing(
    value: str, *, current_scale: int, new_scale: int | None
) -> tuple[int, int]:
    return parse_bom_quantity(value, new_scale if new_scale is not None else current_scale)


def normalize_internal_code(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = unicodedata.normalize("NFKC", value).strip().upper()
    return normalized or None


@dataclass(frozen=True)
class BomMatchResult:
    part: Part | None
    candidates: list[Part]
    warnings: list[str]
    matched_by: str | None


def load_part(session: Session, part_id: str) -> Part | None:
    return session.scalar(
        select(Part).options(joinedload(Part.manufacturer)).where(Part.id == part_id)
    )


def find_manufacturer(session: Session, raw_name: str | None) -> Manufacturer | None:
    if not raw_name or not raw_name.strip():
        return None
    normalized = normalize_party_name(raw_name)
    return session.scalar(select(Manufacturer).where(Manufacturer.normalized_name == normalized))


def find_part_by_internal_code(session: Session, raw_code: str | None) -> Part | None:
    code = normalize_internal_code(raw_code)
    if not code:
        return None
    return session.scalar(
        select(Part)
        .options(joinedload(Part.manufacturer))
        .where(Part.internal_code == code, Part.status != "archived")
    )


def parts_by_mpn(
    session: Session,
    raw_mpn: str | None,
    *,
    manufacturer_id: str | None = None,
    limit: int = 20,
) -> list[Part]:
    mpn = normalize_mpn(raw_mpn)
    if not mpn:
        return []
    statement = (
        select(Part)
        .options(joinedload(Part.manufacturer))
        .where(Part.mpn_normalized == mpn, Part.status != "archived")
        .order_by(Part.internal_code)
        .limit(limit)
    )
    if manufacturer_id is not None:
        statement = statement.where(Part.manufacturer_id == manufacturer_id)
    return list(session.scalars(statement).all())


def match_bom_part(
    session: Session,
    *,
    raw_internal_code: str | None,
    raw_manufacturer: str | None,
    raw_mpn: str | None,
) -> BomMatchResult:
    warnings: list[str] = []
    internal_part = find_part_by_internal_code(session, raw_internal_code)
    if raw_internal_code and raw_internal_code.strip() and internal_part is None:
        warnings.append("internal_code_not_found")
    if internal_part is not None:
        return BomMatchResult(
            part=internal_part,
            candidates=[],
            warnings=warnings,
            matched_by="internal_code",
        )

    manufacturer = find_manufacturer(session, raw_manufacturer)
    if raw_manufacturer and raw_manufacturer.strip() and manufacturer is None:
        warnings.append("manufacturer_not_found")
    candidates = parts_by_mpn(session, raw_mpn)
    if manufacturer is not None:
        candidates = [
            candidate for candidate in candidates if candidate.manufacturer_id == manufacturer.id
        ]

    matched_part: Part | None = None
    matched_by: str | None = None
    if raw_mpn and raw_mpn.strip():
        if raw_manufacturer and raw_manufacturer.strip() and manufacturer is not None:
            manufacturer_candidates = candidates
            if len(manufacturer_candidates) == 1:
                matched_part = manufacturer_candidates[0]
                matched_by = "manufacturer_mpn"
                candidates = []
            elif len(manufacturer_candidates) > 1:
                warnings.append("ambiguous_manufacturer_mpn")
        elif not (raw_manufacturer and raw_manufacturer.strip()):
            warnings.append("manufacturer_required")

    if matched_part is None:
        if candidates:
            warnings.append("candidate_selection_required")
        else:
            warnings.append("no_part_match")
    return BomMatchResult(
        part=matched_part,
        candidates=candidates,
        warnings=warnings,
        matched_by=matched_by,
    )


def candidates_for_unmatched_item(
    session: Session,
    *,
    raw_internal_code: str | None,
    raw_manufacturer: str | None,
    raw_mpn: str | None,
) -> list[Part]:
    result = match_bom_part(
        session,
        raw_internal_code=raw_internal_code,
        raw_manufacturer=raw_manufacturer,
        raw_mpn=raw_mpn,
    )
    candidates: list[Part] = []
    if result.part is not None:
        candidates.append(result.part)
    known = {part.id for part in candidates}
    for candidate in result.candidates:
        if candidate.id not in known:
            candidates.append(candidate)
            known.add(candidate.id)
    return candidates
