"""Coercion helpers: agent logs drift between versions and can be truncated or corrupt,
so adapters read every field through these and never trust a type."""

from __future__ import annotations

import math
from typing import Any

#: Exceptions a malformed record can raise inside an adapter. The parse loops catch these
#: per record and count the record as unrecognised instead of failing the whole session.
RECORD_ERRORS = (AttributeError, TypeError, ValueError, KeyError, IndexError, OverflowError)


def as_dict(value: Any) -> dict[str, Any]:
    """``value`` if it is a JSON object, else an empty dict."""
    return value if isinstance(value, dict) else {}


def as_list(value: Any) -> list[Any]:
    """``value`` if it is a JSON array, else an empty list."""
    return value if isinstance(value, list) else []


def as_int(value: Any) -> int:
    """A non-negative token count from an int, float or numeric string; 0 otherwise."""
    if isinstance(value, bool):
        return 0
    if isinstance(value, int):
        return max(value, 0)
    if isinstance(value, float) and math.isfinite(value):
        return max(int(value), 0)
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return 0


def as_str(value: Any) -> str | None:
    """A non-empty string, or None (numbers, objects and blanks are not ids or paths)."""
    return value if isinstance(value, str) and value.strip() else None
