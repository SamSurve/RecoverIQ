"""Authenticated field-level PII encryption (Fernet / MultiFernet) and HMAC blind indexing."""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
from typing import Any

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator

ENC_PREFIX = "enc:v1:"
_PLACEHOLDER_MARKERS = ("replace-with-", "changeme", "your-key-here", "example-key", "example-secret")


class EncryptionError(RuntimeError):
    """Raised when PII encryption or decryption fails due to missing or invalid keys."""


def is_placeholder_secret(value: str | None) -> bool:
    """Return True if a secret looks like an unedited template placeholder."""
    lowered = (value or "").strip().lower()
    if not lowered:
        return False
    return any(marker in lowered for marker in _PLACEHOLDER_MARKERS)


def normalize_phone_for_index(phone: str | None) -> str:
    """Normalize phone numbers consistently for blind-index HMAC lookup."""
    if not phone:
        return ""
    digits = re.sub(r"\D", "", phone.strip())
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    return digits or phone.strip()


def _derive_dev_fernet_key(secret_key: str) -> str:
    digest = hashlib.sha256(f"recoveriq-dev-fernet:{secret_key}".encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii")


def _derive_dev_blind_key(secret_key: str) -> str:
    return hashlib.sha256(f"recoveriq-dev-blind:{secret_key}".encode("utf-8")).hexdigest()


def parse_fernet_keys(raw_keys: str) -> MultiFernet:
    """Parse one or more comma-separated Fernet keys into a MultiFernet instance."""
    parts = [part.strip() for part in (raw_keys or "").split(",") if part.strip()]
    if not parts:
        raise EncryptionError("FIELD_ENCRYPTION_KEY is not configured.")
    fernets: list[Fernet] = []
    for part in parts:
        if is_placeholder_secret(part):
            raise EncryptionError("FIELD_ENCRYPTION_KEY must not use an example placeholder value.")
        try:
            fernets.append(Fernet(part.encode("utf-8")))
        except Exception as exc:
            raise EncryptionError("FIELD_ENCRYPTION_KEY contains an invalid Fernet key.") from exc
    return MultiFernet(fernets)


def get_fernet_for_settings(settings: Any) -> MultiFernet:
    """Return a MultiFernet instance from Settings, falling back to derived dev/test key outside production."""
    raw = (getattr(settings, "field_encryption_key", "") or "").strip()
    if raw:
        return parse_fernet_keys(raw)
    if getattr(settings, "is_production", False):
        raise EncryptionError("FIELD_ENCRYPTION_KEY is required in production.")
    secret = getattr(settings, "secret_key", "") or "dev-fallback-secret"
    return MultiFernet([Fernet(_derive_dev_fernet_key(secret).encode("utf-8"))])


def get_blind_index_key(settings: Any) -> str:
    """Return the HMAC-SHA256 blind-index key from Settings."""
    raw = (getattr(settings, "blind_index_key", "") or "").strip()
    if raw:
        if is_placeholder_secret(raw):
            raise EncryptionError("BLIND_INDEX_KEY must not use an example placeholder value.")
        return raw
    if getattr(settings, "is_production", False):
        raise EncryptionError("BLIND_INDEX_KEY is required in production.")
    secret = getattr(settings, "secret_key", "") or "dev-fallback-secret"
    return _derive_dev_blind_key(secret)


def compute_phone_hash(phone: str | None, *, settings: Any | None = None) -> str | None:
    """Compute HMAC-SHA256 blind index for normalized phone lookup."""
    normalized = normalize_phone_for_index(phone)
    if not normalized:
        return None
    if settings is None:
        from app.core.config import get_settings

        settings = get_settings()
    key = get_blind_index_key(settings).encode("utf-8")
    return hmac.new(key, normalized.encode("utf-8"), hashlib.sha256).hexdigest()


def encrypt_value(plaintext: str | None, *, settings: Any | None = None) -> str | None:
    """Encrypt a plaintext string with MultiFernet and prefix with enc:v1:."""
    if plaintext is None:
        return None
    if settings is None:
        from app.core.config import get_settings

        settings = get_settings()
    fernet = get_fernet_for_settings(settings)
    token = fernet.encrypt(str(plaintext).encode("utf-8")).decode("ascii")
    return f"{ENC_PREFIX}{token}"


def decrypt_value(stored: str | None, *, settings: Any | None = None) -> str | None:
    """Decrypt an enc:v1: ciphertext string; pass through legacy unencrypted values for migration."""
    if stored is None:
        return None
    if not isinstance(stored, str):
        stored = str(stored)
    if not stored.startswith(ENC_PREFIX):
        return stored
    if settings is None:
        from app.core.config import get_settings

        settings = get_settings()
    fernet = get_fernet_for_settings(settings)
    token = stored[len(ENC_PREFIX) :].encode("ascii")
    try:
        return fernet.decrypt(token).decode("utf-8")
    except InvalidToken as exc:
        raise EncryptionError(
            "Failed to decrypt borrower PII: invalid FIELD_ENCRYPTION_KEY or corrupted ciphertext."
        ) from exc


class EncryptedString(TypeDecorator[str]):
    """SQLAlchemy TypeDecorator that transparently encrypts on write and decrypts on read."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: str | None, dialect: Any) -> str | None:
        return encrypt_value(value)

    def process_result_value(self, value: str | None, dialect: Any) -> str | None:
        return decrypt_value(value)
