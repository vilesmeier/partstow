from __future__ import annotations

from app.modules.external.normalize import (
    decimal_to_string,
    normalize_mpn,
    parameter_key_for,
    parse_quantity,
)


def test_parse_quantity_recognizes_units_without_wrong_case_conversion():
    assert parse_quantity("10 kOhms") == ("10", "kohm")
    assert parse_quantity("10 KOhms") == ("10", "kohm")
    assert parse_quantity("±1%") == ("1", "%")
    assert parse_quantity("0.1W") == ("0.1", "W")
    assert parse_quantity("4.7 µF") == ("4.7", "uF")
    assert parse_quantity("50 V") == ("50", "V")
    # milli vs mega ohm must never be silently conflated.
    assert parse_quantity("50mOhm @ 10A, 10V") == ("50", "mOhm")
    assert parse_quantity("50 MOhm") == ("50", "Mohm")
    # henry vs hour keeps its case and is resolved by the local unit family.
    assert parse_quantity("1 H") == ("1", "H")
    assert parse_quantity("1 h") == ("1", "h")
    # Unknown/incomplete units are preserved, not converted.
    assert parse_quantity("10k") == ("10", "k")
    assert parse_quantity("64KB") == ("64", "KB")
    assert parse_quantity("72MHz") == ("72", "MHz")


def test_parse_quantity_rejects_non_numeric_text():
    assert parse_quantity("approx.") is None
    assert parse_quantity("N/A") is None
    assert parse_quantity("1:1") is None
    assert parse_quantity("") is None
    assert parse_quantity("1.2.3 V") is None


def test_decimal_to_string_and_parameter_aliases():
    from decimal import Decimal

    assert decimal_to_string(Decimal("10000.00")) == "10000"
    assert decimal_to_string(Decimal("0.10")) == "0.1"
    assert parameter_key_for("Rds On (Max) @ Id, Vgs") == "rds_on"
    assert parameter_key_for("Resistance") == "resistance"
    assert parameter_key_for("Program Memory Size") == "flash"
    assert parameter_key_for("Custom Parameter") == "custom_parameter"
    assert normalize_mpn(" rc0603 fr-0710kl ") == "RC0603FR-0710KL"
