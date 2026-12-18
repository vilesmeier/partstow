"""Fixed-precision decimal helpers and explicit unit conversion.

Inventory and parameter quantities are stored as scaled integers.  This module
is the single place where API decimal strings are converted to those integers;
binary floating point is rejected on purpose.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Final

MAX_SCALE: Final = 9
MAX_SCALED: Final = 9_223_372_036_854_775_807
MIN_SCALED: Final = -MAX_SCALED


@dataclass(frozen=True)
class UnitFamily:
    name: str
    canonical_unit: str
    factors: dict[str, Decimal]

    def base_unit(self, unit: str) -> str:
        """Validate that *unit* belongs to this family and return its canonical spelling."""
        normalized = normalize_unit(unit)
        if normalized not in self.factors:
            known_elsewhere = [
                family.name for family in UNIT_FAMILIES if normalized in family.factors
            ]
            if known_elsewhere:
                raise ValueError(f"Unit {unit!r} does not belong to unit family {self.name!r}")
            raise ValueError(f"Unknown unit {unit!r} for family {self.name!r}")
        return normalized


def normalize_unit(unit: str) -> str:
    value = str(unit).strip()
    value = value.replace("\N{MICRO SIGN}", "u").replace("\N{GREEK SMALL LETTER MU}", "u")
    value = value.replace("\N{GREEK CAPITAL LETTER OMEGA}", "ohm").replace("\N{OHM SIGN}", "ohm")
    return value


def _family(name: str, canonical_unit: str, **factors: str) -> UnitFamily:
    return UnitFamily(
        name=name,
        canonical_unit=canonical_unit,
        factors={unit: Decimal(factor) for unit, factor in factors.items()},
    )


# Families are intentionally engineering-friendly: the canonical unit is the one
# normally used for the component class, which keeps stored integers readable.
UNIT_FAMILIES: Final[tuple[UnitFamily, ...]] = (
    _family("capacitance", "pF", pF="1", nF="1e3", uF="1e6", mF="1e9", F="1e12"),
    _family("resistance", "ohm", ohm="1", kohm="1e3", Mohm="1e6", Gohm="1e9"),
    _family("voltage", "V", uV="1e-6", mV="1e-3", V="1", kV="1e3"),
    _family("current", "A", nA="1e-9", uA="1e-6", mA="1e-3", A="1", kA="1e3"),
    _family("inductance", "uH", nH="1e-3", uH="1", mH="1e3", H="1e6"),
    _family("frequency", "MHz", Hz="1e-6", kHz="1e-3", MHz="1", GHz="1e3"),
    _family("power", "W", uW="1e-6", mW="1e-3", W="1", kW="1e3"),
    _family("length", "mm", um="1e-3", mm="1", cm="10", m="1e3", km="1e6"),
    _family("mass", "g", mg="1e-3", g="1", kg="1e3", t="1e6"),
    _family("time", "s", ms="1e-3", s="1", min="60", h="3600"),
    UnitFamily("ratio", "%", {"%": Decimal("1")}),
)

_FAMILY_BY_NAME = {family.name: family for family in UNIT_FAMILIES}

# Common inventory units that are not parameter unit families.  Inventory uses a
# part's explicit base unit, so this list is for UI suggestions only.
INVENTORY_UNIT_SUGGESTIONS: Final[tuple[str, ...]] = (
    "pcs",
    "set",
    "roll",
    "sheet",
    "tube",
    "tray",
    "pair",
    "box",
    "m",
    "mm",
    "g",
    "kg",
    "L",
    "mL",
)


def unit_families() -> tuple[UnitFamily, ...]:
    return UNIT_FAMILIES


def get_unit_family(name: str) -> UnitFamily:
    family = _FAMILY_BY_NAME.get(name)
    if family is None:
        raise ValueError(f"Unknown unit family {name!r}")
    return family


def convert_decimal(value: Decimal, from_unit: str, to_unit: str, family: str) -> Decimal:
    unit_family = get_unit_family(family)
    source = unit_family.base_unit(from_unit)
    target = unit_family.base_unit(to_unit)
    if not value.is_finite():
        raise ValueError("Value must be a finite decimal")
    return value * unit_family.factors[source] / unit_family.factors[target]


def convert_inventory_decimal(value: Decimal, from_unit: str, to_unit: str) -> Decimal:
    """Convert between inventory units when an explicit family contains both.

    Identical normalized units need no family.  This deliberately does not infer
    families for plain count units such as pieces or sets.
    """
    source = normalize_unit(from_unit)
    target = normalize_unit(to_unit)
    if not value.is_finite():
        raise ValueError("Value must be a finite decimal")
    if source == target:
        return value
    for family in UNIT_FAMILIES:
        if source in family.factors and target in family.factors:
            return value * family.factors[source] / family.factors[target]
    raise ValueError(f"Units {from_unit!r} and {to_unit!r} are not convertible")


def _coerce_decimal(value: str | int | Decimal) -> Decimal:
    if isinstance(value, bool) or isinstance(value, float):
        raise ValueError("Binary floating point is not accepted; provide a decimal string")
    if isinstance(value, Decimal):
        result = value
    elif isinstance(value, int):
        result = Decimal(value)
    elif isinstance(value, str):
        try:
            result = Decimal(value.strip())
        except (InvalidOperation, ValueError) as exc:
            raise ValueError("Value is not a valid decimal") from exc
    else:
        raise ValueError("Value must be a decimal string")
    if not result.is_finite():
        raise ValueError("Value must be a finite decimal")
    return result


def _validate_scale(scale: int) -> None:
    if not isinstance(scale, int) or isinstance(scale, bool) or not 0 <= scale <= MAX_SCALE:
        raise ValueError(f"Scale must be between 0 and {MAX_SCALE}")


def parse_scaled(value: str | int | Decimal, scale: int, field: str = "value") -> int:
    """Convert an exact decimal value to a scaled signed 64-bit integer."""
    _validate_scale(scale)
    decimal_value = _coerce_decimal(value)
    scaled = decimal_value * (Decimal(10) ** scale)
    integral = scaled.to_integral_value()
    if scaled != integral:
        raise ValueError(f"{field} allows at most {scale} decimal places")
    result = int(integral)
    if result > MAX_SCALED or result < MIN_SCALED:
        raise ValueError(f"{field} is too large for fixed-precision storage")
    return result


def parse_scaled_quantity(value: str | int | Decimal, scale: int, field: str = "quantity") -> int:
    result = parse_scaled(value, scale, field)
    if result < 0:
        raise ValueError(f"{field} must be non-negative")
    return result


def format_scaled(value: int, scale: int) -> str:
    """Format a scaled integer as a fixed-point decimal string."""
    _validate_scale(scale)
    return format(Decimal(value).scaleb(-scale), "f")


def quantize_decimal(value: Decimal, scale: int) -> int:
    """Convert a computed Decimal to a scaled integer, rejecting lost precision."""
    return parse_scaled(value, scale, "converted value")
