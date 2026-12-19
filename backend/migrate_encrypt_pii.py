"""Idempotent CLI migration to encrypt borrower PII at rest and populate phone_hash."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import Engine

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import Settings, get_settings  # noqa: E402
from app.core.database import create_engine_for_url, init_db  # noqa: E402
from app.core.encryption import (  # noqa: E402
    ENC_PREFIX,
    compute_phone_hash,
    decrypt_value,
    encrypt_value,
)


def migrate_borrower_pii(
    engine: Engine,
    settings: Settings,
    *,
    dry_run: bool = False,
    rotate: bool = False,
) -> dict[str, int]:
    """Encrypt unencrypted borrower phone/email/address and fill phone_hash idempotently."""
    init_db(engine)

    scanned = 0
    encrypted = 0
    rotated = 0
    already_encrypted = 0

    with engine.begin() as conn:
        rows = conn.execute(
            text("SELECT id, phone, phone_hash, email, address FROM borrowers ORDER BY id ASC")
        ).mappings().all()

        for row in rows:
            scanned += 1
            raw_phone = row["phone"]
            raw_email = row["email"]
            raw_address = row["address"]
            existing_hash = row["phone_hash"]

            needs_phone_enc = raw_phone is not None and not str(raw_phone).startswith(ENC_PREFIX)
            needs_email_enc = raw_email is not None and not str(raw_email).startswith(ENC_PREFIX)
            needs_addr_enc = raw_address is not None and not str(raw_address).startswith(ENC_PREFIX)

            plain_phone = decrypt_value(raw_phone, settings=settings)
            plain_email = decrypt_value(raw_email, settings=settings)
            plain_address = decrypt_value(raw_address, settings=settings)
            expected_hash = compute_phone_hash(plain_phone, settings=settings)

            needs_hash = bool(expected_hash and existing_hash != expected_hash)
            needs_work = needs_phone_enc or needs_email_enc or needs_addr_enc or needs_hash or rotate

            if not needs_work:
                already_encrypted += 1
                continue

            new_phone = (
                encrypt_value(plain_phone, settings=settings)
                if (needs_phone_enc or rotate)
                else raw_phone
            )
            new_email = (
                encrypt_value(plain_email, settings=settings)
                if (needs_email_enc or (rotate and plain_email is not None))
                else raw_email
            )
            new_address = (
                encrypt_value(plain_address, settings=settings)
                if (needs_addr_enc or (rotate and plain_address is not None))
                else raw_address
            )

            if not dry_run:
                conn.execute(
                    text(
                        "UPDATE borrowers "
                        "SET phone = :phone, phone_hash = :phone_hash, email = :email, address = :address "
                        "WHERE id = :id"
                    ),
                    {
                        "id": row["id"],
                        "phone": new_phone,
                        "phone_hash": expected_hash,
                        "email": new_email,
                        "address": new_address,
                    },
                )

            if needs_phone_enc or needs_email_enc or needs_addr_enc or needs_hash:
                encrypted += 1
            elif rotate:
                rotated += 1

        if dry_run:
            conn.rollback()

    return {
        "scanned": scanned,
        "encrypted": encrypted,
        "rotated": rotated,
        "already_encrypted": already_encrypted,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Encrypt borrower PII fields at rest and backfill phone_hash."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Inspect rows and print counts without modifying the database.",
    )
    parser.add_argument(
        "--rotate",
        action="store_true",
        help="Re-encrypt existing ciphertext with the primary key in FIELD_ENCRYPTION_KEY.",
    )
    args = parser.parse_args(argv)

    settings = get_settings()
    engine = create_engine_for_url(settings.database_url)
    try:
        stats = migrate_borrower_pii(engine, settings, dry_run=args.dry_run, rotate=args.rotate)
    finally:
        engine.dispose()

    mode = "DRY RUN" if args.dry_run else "MIGRATION"
    print(
        f"[{mode}] scanned={stats['scanned']} "
        f"encrypted={stats['encrypted']} "
        f"rotated={stats['rotated']} "
        f"already_encrypted={stats['already_encrypted']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
