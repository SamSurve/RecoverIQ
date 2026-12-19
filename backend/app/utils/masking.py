"""Data masking helpers for API responses (basic masking; role-based rules in Module 9)."""

from __future__ import annotations


def mask_phone(phone: str | None) -> str:
    """Mask a phone number to preserve only the first 2 and last 3 digits (e.g. 98XXXXX210)."""
    if not phone:
        return ""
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
    """Mask an account number to reveal only the last 4 characters (e.g. XXXX-1234)."""
    cleaned = (account_number or "").strip()
    if not cleaned:
        return "XXXX"
    if len(cleaned) <= 4:
        return f"XXXX-{cleaned}"
    return f"XXXX-{cleaned[-4:]}"
