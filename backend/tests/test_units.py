from decimal import Decimal

import pytest

from app.core.units import (
    convert_decimal,
    format_scaled,
    parse_scaled,
    parse_scaled_quantity,
    unit_families,
)


def test_parse_scaled_accepts_exact_decimal():
    assert parse_scaled("1.25", 2, "quantity") == 125
    assert parse_scaled("10", 0, "quantity") == 10
    assert parse_scaled("-0.5", 2, "delta") == -50


def test_parse_scaled_rejects_excess_precision():
    with pytest.raises(ValueError, match="at most 2 decimal places"):
        parse_scaled("1.234", 2, "quantity")


def test_parse_scaled_rejects_non_finite_and_invalid_values():
    for value in ("NaN", "Infinity", "-Infinity", "abc", ""):
        with pytest.raises(ValueError):
            parse_scaled(value, 2, "quantity")


def test_parse_scaled_respects_signed_64_bit_bounds():
    with pytest.raises(ValueError, match="too large"):
        parse_scaled("92233720368547758.08", 2, "quantity")
    assert parse_scaled("92233720368547758.07", 2, "quantity") == 9223372036854775807


def test_format_scaled_never_uses_scientific_notation():
    assert format_scaled(125, 2) == "1.25"
    assert format_scaled(-5, 3) == "-0.005"
    assert format_scaled(0, 0) == "0"
    assert format_scaled(123456789, 2) == "1234567.89"


def test_parse_scaled_quantity_requires_non_negative():
    with pytest.raises(ValueError, match="non-negative"):
        parse_scaled_quantity("-1", 2, "quantity")
    assert parse_scaled_quantity("0", 2, "quantity") == 0


def test_unit_conversion_uses_decimal_factors():
    assert convert_decimal(Decimal("100"), "nF", "pF", "capacitance") == Decimal("100000")
    assert convert_decimal(Decimal("100"), "nF", "uF", "capacitance") == Decimal("0.1")
    assert convert_decimal(Decimal("1"), "kohm", "ohm", "resistance") == Decimal("1000")
    assert convert_decimal(Decimal("1"), "µF", "uF", "capacitance") == Decimal("1")
    assert convert_decimal(Decimal("1"), "kΩ", "ohm", "resistance") == Decimal("1000")


def test_unit_conversion_rejects_unknown_or_cross_family_units():
    with pytest.raises(ValueError, match="Unknown unit"):
        convert_decimal(Decimal("1"), "banana", "ohm", "resistance")
    with pytest.raises(ValueError, match="does not belong"):
        convert_decimal(Decimal("1"), "V", "ohm", "resistance")
    with pytest.raises(ValueError, match="Unknown unit family"):
        convert_decimal(Decimal("1"), "V", "mV", "voltage2")


def test_unit_families_expose_base_units_for_parameter_definitions():
    families = {family.name: family for family in unit_families()}
    assert families["capacitance"].canonical_unit == "pF"
    assert "nF" in families["capacitance"].factors
    assert families["resistance"].base_unit("kohm") == "kohm"
    with pytest.raises(ValueError):
        families["resistance"].base_unit("V")
