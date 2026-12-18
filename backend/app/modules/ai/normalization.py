"""Unit normalization helpers for AI-produced candidate values."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from app.core.units import (
    convert_decimal,
    normalize_unit,
    parse_scaled,
)

# Datasheets commonly use mΩ, which the v1 core resistance family does not
# expose. The mapping is deliberately narrow and case-sensitive: mΩ means
# milliohm, MΩ means megaohm.
_AI_UNIT_ALIASES: dict[str, tuple[str, Decimal]] = {
    "mΩ": ("ohm", Decimal("0.001")),
    "mohm": ("ohm", Decimal("0.001")),
    "mOhm": ("ohm", Decimal("0.001")),
    "milliohm": ("ohm", Decimal("0.001")),
    "milliohms": ("ohm", Decimal("0.001")),
    "MΩ": ("Mohm", Decimal("1")),
    "Mohm": ("Mohm", Decimal("1")),
    "megohm": ("Mohm", Decimal("1")),
    "megohms": ("Mohm", Decimal("1")),
}


def normalize_ai_unit(unit: str | None) -> tuple[str, Decimal]:
    if not unit or not str(unit).strip():
        return "", Decimal("1")
    cleaned = str(unit).strip()
    if cleaned in _AI_UNIT_ALIASES:
        return _AI_UNIT_ALIASES[cleaned]
    return normalize_unit(cleaned), Decimal("1")


def _decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    try:
        parsed = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return None
    return parsed if parsed.is_finite() else None


def _format_decimal(value: Decimal) -> str:
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def normalize_candidate_value(
    raw_value: str | None,
    raw_unit: str | None,
    definition: Any,
) -> tuple[str | None, str | None, list[str]]:
    """Return normalized value, unit and warnings for a chosen raw value."""
    warnings: list[str] = []
    if raw_value is None or not str(raw_value).strip():
        return None, None, ["missing_value"]
    text = str(raw_value).strip()
    data_type = str(definition.data_type)
    if data_type == "number":
        number = _decimal(text)
        if number is None:
            return None, None, ["invalid_number"]
        if definition.scale is not None:
            try:
                parse_scaled(number, definition.scale, "value")
            except ValueError:
                warnings.append("precision_exceeds_definition")
        if definition.unit_family:
            if definition.base_unit is None:
                return None, None, [*warnings, "base_unit_missing"]
            if not raw_unit or not str(raw_unit).strip():
                return None, None, [*warnings, "unit_missing"]
            source_unit, multiplier = normalize_ai_unit(raw_unit)
            try:
                converted = convert_decimal(
                    number * multiplier,
                    source_unit,
                    definition.base_unit,
                    definition.unit_family,
                )
            except ValueError:
                return None, None, [*warnings, "unit_incompatible"]
            if definition.scale is not None:
                try:
                    parse_scaled(converted, definition.scale, "value")
                except ValueError:
                    if "precision_exceeds_definition" not in warnings:
                        warnings.append("precision_exceeds_definition")
            return _format_decimal(converted), definition.base_unit, warnings
        if raw_unit is not None and str(raw_unit).strip():
            return None, None, [*warnings, "unit_not_supported"]
        return _format_decimal(number), None, warnings
    if data_type == "boolean":
        lowered = text.casefold()
        if lowered in {"true", "yes", "1", "on"}:
            return "true", None, warnings
        if lowered in {"false", "no", "0", "off"}:
            return "false", None, warnings
        return None, None, [*warnings, "invalid_boolean"]
    if data_type == "enum":
        options = [str(option) for option in (definition.options or [])]
        if options and text not in options:
            warnings.append("value_not_in_options")
        return text, None, warnings
    if len(text) > 4000:
        return None, None, [*warnings, "value_too_long"]
    return text, None, warnings
