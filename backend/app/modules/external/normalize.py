"""Normalization helpers for external material data.

The rules here deliberately avoid guessing: a numeric value is only treated as
convertible when a decimal number and an explicit unit token are present. Unit
tokens that are not recognized are retained verbatim so that the comparison
layer can flag them as incompatible instead of performing an unsafe conversion.
"""

from __future__ import annotations

import re
import unicodedata
from decimal import Decimal, InvalidOperation

# Exact token aliases. Case matters for SI prefixes: "mOhm"/"mF"/"mH" must
# not silently become mega units, and lower-case "h" (hour) differs from
# upper-case "H" (henry).
_UNIT_ALIASES: dict[str, str] = {
    # capacitance
    "pF": "pF",
    "nF": "nF",
    "uF": "uF",
    "µF": "uF",
    "μF": "uF",
    "mF": "mF",
    "F": "F",
    # resistance
    "ohm": "ohm",
    "Ohm": "ohm",
    "ohms": "ohm",
    "Ohms": "ohm",
    "Ω": "ohm",
    "kohm": "kohm",
    "kOhm": "kohm",
    "kohms": "kohm",
    "kOhms": "kohm",
    "kΩ": "kohm",
    "Mohm": "Mohm",
    "MOhm": "Mohm",
    "Mohms": "Mohm",
    "MOhms": "Mohm",
    "MΩ": "Mohm",
    "Gohm": "Gohm",
    "GOhm": "Gohm",
    "GΩ": "Gohm",
    # voltage
    "uV": "uV",
    "µV": "uV",
    "μV": "uV",
    "mV": "mV",
    "V": "V",
    "kV": "kV",
    # current
    "nA": "nA",
    "uA": "uA",
    "µA": "uA",
    "μA": "uA",
    "mA": "mA",
    "A": "A",
    "kA": "kA",
    # inductance
    "nH": "nH",
    "uH": "uH",
    "µH": "uH",
    "μH": "uH",
    "mH": "mH",
    "H": "H",
    # frequency
    "Hz": "Hz",
    "kHz": "kHz",
    "MHz": "MHz",
    "GHz": "GHz",
    # power
    "uW": "uW",
    "µW": "uW",
    "μW": "uW",
    "mW": "mW",
    "W": "W",
    "kW": "kW",
    # ratio
    "%": "%",
    # length
    "um": "um",
    "µm": "um",
    "μm": "um",
    "mm": "mm",
    "cm": "cm",
    "m": "m",
    "km": "km",
    # mass
    "mg": "mg",
    "g": "g",
    "kg": "kg",
    "t": "t",
    # time (lower-case h is hour; upper-case H is henry)
    "ms": "ms",
    "s": "s",
    "min": "min",
    "h": "h",
}

# Case-insensitive aliases are limited to spellings without a conflicting
# interpretation (e.g. "mohm" is deliberately absent because it could mean
# milliohm or megaohm).
_UNIT_ALIASES_CASEFOLD: dict[str, str] = {
    "pf": "pF",
    "nf": "nF",
    "uf": "uF",
    "µf": "uF",
    "μf": "uF",
    "f": "F",
    "ohm": "ohm",
    "ohms": "ohm",
    "ω": "ohm",
    "kohm": "kohm",
    "kohms": "kohm",
    "kω": "kohm",
    "gohm": "Gohm",
    "gohms": "Gohm",
    "gω": "Gohm",
    "uv": "uV",
    "µv": "uV",
    "μv": "uV",
    "mv": "mV",
    "v": "V",
    "kv": "kV",
    "na": "nA",
    "ua": "uA",
    "µa": "uA",
    "μa": "uA",
    "ma": "mA",
    "a": "A",
    "ka": "kA",
    "nh": "nH",
    "uh": "uH",
    "µh": "uH",
    "μh": "uH",
    "mh": "mH",
    "hz": "Hz",
    "khz": "kHz",
    "mhz": "MHz",
    "ghz": "GHz",
    "uw": "uW",
    "µw": "uW",
    "μw": "uW",
    "mw": "mW",
    "w": "W",
    "kw": "kW",
    "um": "um",
    "µm": "um",
    "μm": "um",
    "mm": "mm",
    "cm": "cm",
    "km": "km",
    "mg": "mg",
    "g": "g",
    "kg": "kg",
    "t": "t",
    "ms": "ms",
    "s": "s",
    "min": "min",
}

# Parameter label aliases -> canonical keys used by common PartStow templates.
# Unknown labels become a deterministic slug; no local parameter definition is
# ever created automatically.
_PARAMETER_ALIASES: dict[str, str] = {
    "resistance": "resistance",
    "resistance in ohms": "resistance",
    "resistance in ohms at 25 c": "resistance",
    "tolerance": "tolerance",
    "power watts": "power_rating",
    "power rating": "power_rating",
    "power dissipation": "power_rating",
    "power max": "power_rating",
    "capacitance": "capacitance",
    "voltage rated": "voltage_rating",
    "rated voltage": "voltage_rating",
    "voltage dc reverse vr max": "reverse_voltage",
    "reverse voltage": "reverse_voltage",
    "reverse voltage vr max": "reverse_voltage",
    "voltage breakdown min": "breakdown_voltage",
    "breakdown voltage": "breakdown_voltage",
    "inductance": "inductance",
    "inductance frequency": "inductance",
    "current saturation isat": "saturation_current",
    "current saturation isat max": "saturation_current",
    "saturation current": "saturation_current",
    "dc resistance dcr": "dc_resistance",
    "dc resistance dcr max": "dc_resistance",
    "dc resistance dcr typ": "dc_resistance",
    "dc resistance": "dc_resistance",
    "drain source voltage vdss": "vds",
    "drain source voltage": "vds",
    "drain to source voltage vdss": "vds",
    "rds on max id vgs": "rds_on",
    "rds on": "rds_on",
    "rds on typ": "rds_on",
    "current continuous drain id 25 c": "id",
    "current continuous drain": "id",
    "continuous drain current id": "id",
    "gate charge qg max vgs": "qg",
    "gate charge qg": "qg",
    "gate charge": "qg",
    "collector emitter voltage vces": "vces",
    "collector emitter breakdown voltage vces": "vces",
    "vces": "vces",
    "current collector ic max": "ic",
    "collector current ic": "ic",
    "collector current": "ic",
    "current average rectified io": "forward_current",
    "current rectified": "forward_current",
    "forward current": "forward_current",
    "speed": "frequency",
    "frequency": "frequency",
    "clock frequency": "frequency",
    "core processor": "cpu_core",
    "program memory size": "flash",
    "flash size": "flash",
    "ram size": "ram",
    "operating temperature": "operating_temperature",
    "mounting type": "mounting_type",
    "number of pins": "pin_count",
    "pin count": "pin_count",
    "package": "package",
    "package case": "package",
    "supplier device package": "package",
}

_CANONICAL_PARAMETER_KEYS = frozenset(_PARAMETER_ALIASES.values())

_QUANTITY_PATTERN = re.compile(
    r"^\s*[±~]?\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*([A-Za-zµμΩ°%/]+)?"
)
_UNIT_TOKEN_PATTERN = re.compile(r"^[A-Za-zµμΩ°%/]+$")


def normalize_label(label: str) -> str:
    value = unicodedata.normalize("NFKC", label).casefold()
    value = value.replace("°c", "c").replace("°", " ")
    value = re.sub(r"[^\w]+", " ", value)
    return " ".join(value.split())


def normalize_mpn(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = unicodedata.normalize("NFKC", value)
    normalized = "".join(normalized.split()).upper()
    return normalized or None


def parameter_key_for(label: str) -> str:
    normalized = normalize_label(label)
    alias = _PARAMETER_ALIASES.get(normalized)
    if alias is not None:
        return alias
    slug = re.sub(r"[^\w]+", "_", normalized).strip("_")
    return (slug or "parameter")[:64]


def canonical_unit(unit: str) -> str | None:
    cleaned = unicodedata.normalize("NFKC", unit).strip()
    if not cleaned:
        return None
    alias = _UNIT_ALIASES.get(cleaned)
    if alias is not None:
        return alias
    alias = _UNIT_ALIASES_CASEFOLD.get(cleaned.casefold())
    if alias is not None:
        return alias
    # Preserve an unrecognized unit token so comparison can flag it instead of
    # silently assuming a unit.
    return cleaned[:32]


def decimal_to_string(value: Decimal) -> str:
    if not value.is_finite():
        raise ValueError("value must be finite")
    text = format(value.normalize(), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def parse_quantity(raw: str) -> tuple[str, str | None] | None:
    """Parse a provider value into an exact decimal string and unit token.

    Returns ``None`` when the leading value is not a plain decimal quantity.
    Complex expressions such as ``"50mOhm @ 10A, 10V"`` parse the leading
    quantity only; the condition text is preserved separately as the raw value.
    """
    text = unicodedata.normalize("NFKC", raw or "").strip()
    if not text or len(text) > 1000:
        return None
    match = _QUANTITY_PATTERN.match(text)
    if match is None:
        return None
    number_text, unit_text = match.group(1), match.group(2)
    remainder = text[match.end() :]
    if unit_text is None and remainder and remainder[0] in ".:,/":
        return None
    if unit_text is not None:
        unit_text = unit_text.rstrip(",;:")
        if not unit_text or not _UNIT_TOKEN_PATTERN.fullmatch(unit_text):
            return None
        # A unit must be adjacent or followed by a boundary, not another word.
        if unit_text and remainder and remainder[0].isalnum():
            return None
    try:
        number = Decimal(number_text)
    except (InvalidOperation, ValueError):
        return None
    if not number.is_finite():
        return None
    unit = canonical_unit(unit_text) if unit_text else None
    return decimal_to_string(number), unit


def is_known_parameter_key(key: str) -> bool:
    return key in _CANONICAL_PARAMETER_KEYS
