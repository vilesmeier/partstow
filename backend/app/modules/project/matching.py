"""BOM line matching rules and designator/quantity helpers."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.core.errors import DomainValidationError
from app.core.units import normalize_unit, parse_scaled
from app.models import Manufacturer, Part, Supplier, SupplierPart
from app.modules.material.service import normalize_mpn

_DESIGNATOR_SPLIT = re.compile(r"[\s,;]+")
_DESIGNATOR_RANGE = re.compile(
    r"^(?P<prefix>[A-Za-z_]+)(?P<start>\d+)\s*(?:-|\.\.|~|\N{EN DASH}|\N{EM DASH})\s*"
    r"(?P<end_prefix>[A-Za-z_]+)?(?P<end>\d+)$"
)
MAX_BOM_DESIGNATORS = 500
MAX_BOM_DEPTH = 32
MAX_BOM_TREE_NODES = 5000
MAX_BOM_EXPANSION_NODES = 10000
MAX_BOM_EXPANSION_SECONDS = 5.0
CHILD_BOM_COUNT_UNITS: frozenset[str] = frozenset(
    {"pcs", "set", "pair", "assembly", "assy", "ea", "unit"}
)


def normalize_party_name(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value)
    return " ".join(normalized.split()).casefold()


def normalize_designators(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def expand_designator_values(value: str | None, *, strict: bool = False) -> list[str]:
    if not value:
        return []
    tokens: list[str] = []
    for raw in _DESIGNATOR_SPLIT.split(unicodedata.normalize("NFKC", value).strip()):
        if not raw:
            continue
        match = _DESIGNATOR_RANGE.match(raw)
        if match is None:
            tokens.append(raw.upper())
            continue
        prefix = match.group("prefix").upper()
        end_prefix = (match.group("end_prefix") or prefix).upper()
        if end_prefix != prefix:
            if strict:
                raise DomainValidationError(
                    "Designator range prefixes do not match",
                    code="invalid_designator_range",
                    details={"designator": raw},
                )
            tokens.append(raw.upper())
            continue
        start_text = match.group("start")
        end_text = match.group("end")
        start = int(start_text)
        end = int(end_text)
        if end < start:
            if strict:
                raise DomainValidationError(
                    "Designator range end must not be lower than its start",
                    code="invalid_designator_range",
                    details={"designator": raw},
                )
            tokens.append(raw.upper())
            continue
        width = (
            max(len(start_text), len(end_text))
            if (
                (len(start_text) > 1 and start_text.startswith("0"))
                or (len(end_text) > 1 and end_text.startswith("0"))
            )
            else 0
        )
        for number in range(start, end + 1):
            digits = str(number).zfill(width) if width else str(number)
            tokens.append(f"{prefix}{digits}")
    return tokens


def designator_tokens(value: str | None) -> list[str]:
    tokens = expand_designator_values(value, strict=False)
    if len(tokens) > MAX_BOM_DESIGNATORS:
        return tokens[:MAX_BOM_DESIGNATORS]
    return tokens


def _natural_designator_key(token: str) -> tuple[tuple[int, object], ...]:
    parts = re.split(r"(\d+)", token)
    return tuple((0, int(part)) if part.isdigit() else (1, part) for part in parts if part)


def designator_list(value: str | None) -> list[str]:
    unique = list(dict.fromkeys(designator_tokens(value)))
    return sorted(unique, key=_natural_designator_key)


def designator_count(value: str | None) -> int:
    return len(designator_list(value))


def has_duplicate_designators(value: str | None) -> bool:
    tokens = designator_tokens(value)
    return len(tokens) != len(set(tokens))


def validate_designators(value: str | None, *, exclude_tokens: set[str] | None = None) -> None:
    try:
        tokens = expand_designator_values(value, strict=True)
    except DomainValidationError:
        raise
    if len(tokens) > MAX_BOM_DESIGNATORS:
        raise DomainValidationError(
            f"A BOM row may list at most {MAX_BOM_DESIGNATORS} designators",
            code="designators_too_many",
        )
    normalized_tokens = [token.upper() for token in tokens]
    if len(normalized_tokens) != len(set(normalized_tokens)):
        raise DomainValidationError(
            "Designators must not contain duplicates",
            code="duplicate_bom_designator",
        )
    overlap = set(normalized_tokens) & (exclude_tokens or set())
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


def validate_child_bom_unit(unit: str) -> None:
    if normalize_unit(unit).casefold() not in CHILD_BOM_COUNT_UNITS:
        raise DomainValidationError(
            "A sub-BOM reference uses a count unit such as pcs or assembly",
            code="child_bom_unit_invalid",
            details={"unit": unit},
        )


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


def _package_matches(raw_package: str | None, part: Part) -> bool:
    if not raw_package or not raw_package.strip():
        return True
    if not part.package or not part.package.strip():
        return True
    return raw_package.strip().casefold() == part.package.strip().casefold()


def match_bom_part(
    session: Session,
    *,
    raw_internal_code: str | None,
    raw_manufacturer: str | None,
    raw_mpn: str | None,
    raw_package: str | None = None,
    raw_supplier: str | None = None,
    raw_supplier_sku: str | None = None,
) -> BomMatchResult:
    warnings: list[str] = []
    internal_part = find_part_by_internal_code(session, raw_internal_code)
    if raw_internal_code and raw_internal_code.strip() and internal_part is None:
        warnings.append("internal_code_not_found")
    if internal_part is not None:
        if not _package_matches(raw_package, internal_part):
            warnings.append("package_mismatch")
            return BomMatchResult(
                part=None,
                candidates=[internal_part],
                warnings=warnings,
                matched_by=None,
            )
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
                candidate = manufacturer_candidates[0]
                if _package_matches(raw_package, candidate):
                    matched_part = candidate
                    matched_by = "manufacturer_mpn"
                    candidates = []
                else:
                    warnings.append("package_mismatch")
            elif len(manufacturer_candidates) > 1:
                warnings.append("ambiguous_manufacturer_mpn")
        elif not (raw_manufacturer and raw_manufacturer.strip()):
            warnings.append("manufacturer_required")

    if matched_part is None and (raw_supplier_sku or "").strip():
        supplier_parts: list[tuple[SupplierPart, Supplier]] = []
        supplier_name = (raw_supplier or "").strip()
        sku = (raw_supplier_sku or "").strip().casefold()
        if supplier_name:
            supplier = session.scalar(
                select(Supplier).where(
                    Supplier.normalized_name == normalize_party_name(supplier_name)
                )
            )
            if supplier is None:
                warnings.append("supplier_not_found")
            else:
                supplier_parts = list(
                    session.execute(
                        select(SupplierPart, Supplier)
                        .join(Supplier, Supplier.id == SupplierPart.supplier_id)
                        .where(SupplierPart.supplier_id == supplier.id)
                        .where(func.lower(SupplierPart.sku) == sku)
                    ).all()
                )
        else:
            supplier_parts = list(
                session.execute(
                    select(SupplierPart, Supplier)
                    .join(Supplier, Supplier.id == SupplierPart.supplier_id)
                    .where(func.lower(SupplierPart.sku) == sku)
                ).all()
            )
        if len(supplier_parts) == 1:
            supplier_part, _supplier = supplier_parts[0]
            part = session.scalar(
                select(Part)
                .options(joinedload(Part.manufacturer))
                .where(
                    Part.id == supplier_part.part_id,
                    Part.status != "archived",
                )
            )
            if part is not None:
                if _package_matches(raw_package, part):
                    matched_part = part
                    matched_by = "supplier_sku"
                    candidates = []
                else:
                    warnings.append("package_mismatch")
                    candidates = [part]
        elif len(supplier_parts) > 1:
            warnings.append("ambiguous_supplier_sku")
        elif supplier_name:
            warnings.append("supplier_sku_not_found")

    if matched_part is None:
        if candidates:
            warnings.append("candidate_selection_required")
        else:
            warnings.append("no_part_match")
    return BomMatchResult(
        part=matched_part,
        candidates=candidates,
        warnings=list(dict.fromkeys(warnings)),
        matched_by=matched_by,
    )


def candidates_for_unmatched_item(
    session: Session,
    *,
    raw_internal_code: str | None,
    raw_manufacturer: str | None,
    raw_mpn: str | None,
    raw_package: str | None = None,
    raw_supplier: str | None = None,
    raw_supplier_sku: str | None = None,
) -> list[Part]:
    result = match_bom_part(
        session,
        raw_internal_code=raw_internal_code,
        raw_manufacturer=raw_manufacturer,
        raw_mpn=raw_mpn,
        raw_package=raw_package,
        raw_supplier=raw_supplier,
        raw_supplier_sku=raw_supplier_sku,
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
