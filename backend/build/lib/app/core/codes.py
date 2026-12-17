"""Shared normalization for human-readable internal codes."""

from __future__ import annotations

import re

from app.core.errors import DomainValidationError

_CODE_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9_.-]{0,63}$")


def normalize_code(value: str, *, field: str) -> str:
    normalized = value.strip().upper()
    if not _CODE_PATTERN.fullmatch(normalized):
        raise DomainValidationError(
            f"{field} must be 1-64 uppercase letters, digits, '.', '_' or '-'",
            code=f"invalid_{field}",
        )
    return normalized
