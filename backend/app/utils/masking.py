"""Role-based data masking policy and helpers for API responses."""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel

_ALLOWED_ROLES = {"AGENT", "L2_MANAGER", "L1_MANAGER", "EXECUTIVE"}
_MASKED_PHONE_RE = re.compile(r"^(?:\d{2}X+\d{3}|X+)$")
_MASKED_ACCOUNT_RE = re.compile(r"^XXXX-[A-Za-z0-9]{1,4}$")


def _role_name(role: Any) -> str:
    if hasattr(role, "value"):
        return str(role.value)
    return str(role or "").strip().upper()


def _mask_mapping(record: dict[str, Any]) -> dict[str, Any]:
    city = record.get("city")
    pin_code = record.get("pin_code")
    masked: dict[str, Any] = {}

    for key, value in record.items():
        if key == "account_number":
            if "masked_account" not in record and "masked_account" not in masked:
                masked["masked_account"] = mask_account(value) if value is not None else None
            continue
        if key == "phone":
            masked[key] = mask_phone(value) if value is not None else None
            continue
        if key == "email":
            masked[key] = mask_email(value)
            continue
        if key == "address":
            if city is not None or pin_code is not None:
                masked[key] = mask_address(
                    str(city) if city is not None else None,
                    str(pin_code) if pin_code is not None else None,
                )
            else:
                masked[key] = None
            continue
        masked[key] = _mask_value(value)
    return masked


def _mask_value(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return _mask_mapping(value.model_dump())
    if isinstance(value, dict):
        return _mask_mapping(value)
    if isinstance(value, list):
        return [_mask_value(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_mask_value(item) for item in value)
    return value


def apply_masking(role: Any, data: Any) -> Any:
    """Enforce role-based PII masking and strip raw account_number from API payloads."""
    normalized_role = _role_name(role)
    if normalized_role and normalized_role not in _ALLOWED_ROLES:
        # Unknown/public callers receive the same strict masking as internal roles.
        return _mask_value(data)
    return _mask_value(data)


def mask_phone(phone: str | None) -> str:
    """Mask a phone number to preserve only the first 2 and last 3 digits (e.g. 98XXXXX210)."""
    if not phone:
        return ""
    if _MASKED_PHONE_RE.match(phone.strip()):
        return phone.strip()
    digits = "".join(ch for ch in phone if ch.isdigit())
    # Strip Indian country code prefix when a 12-digit +91/91 number is provided.
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    if len(digits) <= 5:
        return "X" * len(digits)
    return f"{digits[:2]}{'X' * (len(digits) - 5)}{digits[-3:]}"


def mask_email(email: str | None) -> str | None:
    """Mask an email address to preserve only the first character and domain (a*****@domain)."""
    if email is None:
        return None
    cleaned = email.strip()
    if not cleaned:
        return ""
    if "@" not in cleaned:
        return "*****"
    local, domain = cleaned.split("@", 1)
    if not local or not domain:
        return "*****"
    return f"{local[0]}*****@{domain}"


def mask_address(city: str | None, pin_code: str | None) -> str | None:
    """Return city and pin code only, hiding street-level address details."""
    parts = [part.strip() for part in (city, pin_code) if part and part.strip()]
    if not parts:
        return None
    return ", ".join(parts)


def mask_account(account_number: str | None) -> str:
    """Mask an account number to reveal only the last 4 alphanumeric characters (e.g. XXXX-0001)."""
    raw = (account_number or "").strip()
    if not raw:
        return "XXXX"
    if _MASKED_ACCOUNT_RE.match(raw):
        return raw
    alnum = "".join(ch for ch in raw if ch.isalnum())
    if not alnum:
        return "XXXX"
    return f"XXXX-{alnum[-4:]}"
