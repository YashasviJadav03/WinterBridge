"""Explicit input validation and domain error types."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

VALID_ITEMS = ("BLANKET", "JACKET")
MAX_QUANTITY = 10_000


class ApiError(Exception):
    """Structured API error mapped to JSON error response."""

    def __init__(self, status_code: int, code: str, message: str, details: Any = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details


def validate_name(value: Any, field: str = "name") -> str:
    if not isinstance(value, str):
        raise ApiError(400, "VALIDATION", f"{field} must be a string.")
    cleaned = value.strip()
    if not (1 <= len(cleaned) <= 80):
        raise ApiError(400, "VALIDATION", f"{field} must be between 1 and 80 characters.")
    return cleaned


def validate_coordinates(lat: Any, lon: Any) -> tuple[Decimal, Decimal]:
    if isinstance(lat, bool) or isinstance(lon, bool):
        raise ApiError(400, "VALIDATION", "lat and lon must be numeric.")
    try:
        dec_lat = Decimal(str(lat))
        dec_lon = Decimal(str(lon))
    except (InvalidOperation, ValueError, TypeError):
        raise ApiError(400, "VALIDATION", "lat and lon must be valid numbers.")
    if not (Decimal("-90") <= dec_lat <= Decimal("90")):
        raise ApiError(400, "VALIDATION", "lat must be between -90 and 90.")
    if not (Decimal("-180") <= dec_lon <= Decimal("180")):
        raise ApiError(400, "VALIDATION", "lon must be between -180 and 180.")
    return dec_lat, dec_lon


def validate_item(value: Any) -> str:
    if not isinstance(value, str):
        raise ApiError(400, "VALIDATION", "item must be a string.")
    normalized = value.strip().upper()
    if normalized not in VALID_ITEMS:
        raise ApiError(400, "VALIDATION", f"item must be one of {VALID_ITEMS}.")
    return normalized


def validate_int(
    value: Any,
    field: str,
    min_value: int = 0,
    max_value: int = MAX_QUANTITY,
) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ApiError(400, "VALIDATION", f"{field} must be an integer.")
    if value < min_value or value > max_value:
        raise ApiError(
            400,
            "VALIDATION",
            f"{field} must be between {min_value} and {max_value}.",
        )
    return value


def validate_priority(value: Any) -> int:
    return validate_int(value, "priority", min_value=1, max_value=3)
