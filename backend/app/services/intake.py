"""CSV case intake service with row validation, upsert, deduplication, and scoring."""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import utc_now
from app.core.encryption import compute_phone_hash
from app.models.cases import Case
from app.models.enums import CaseStatus
from app.models.governance import ConfigSetting
from app.models.users import Borrower, LoanAccount, User
from app.services.audit import log_action
from app.services.scoring import (
    calculate_risk_score,
    count_db_broken_promises,
    get_active_model_version,
    get_score_band,
    load_active_scoring_weights,
    record_risk_score,
)
from app.utils.masking import mask_account

REQUIRED_COLUMNS: tuple[str, ...] = (
    "account_number",
    "full_name",
    "phone",
    "email",
    "address",
    "city",
    "state",
    "pin_code",
    "preferred_language",
    "loan_amount",
    "emi_amount",
    "overdue_amount",
    "missed_emis",
    "dpd",
    "last_payment_date",
    "broken_promises",
)

MAX_CSV_BYTES = 5 * 1024 * 1024
_PIN_CODE_RE = re.compile(r"^\d{6}$")
_INT_RE = re.compile(r"^-?\d+$")


class IntakeFileError(ValueError):
    """Raised when the uploaded CSV file itself cannot be processed."""


@dataclass(frozen=True)
class ValidatedRow:
    """Cleaned, validated CSV row ready for borrower/account/case upsert."""

    account_number: str
    full_name: str
    phone: str
    email: str | None
    address: str | None
    city: str
    state: str
    pin_code: str
    preferred_language: str
    loan_amount: Decimal
    emi_amount: Decimal
    overdue_amount: Decimal
    missed_emis: int
    dpd: int
    last_payment_date: date | None
    broken_promises: int
    branch: str | None = None
    region: str | None = None
    portfolio_code: str | None = None


def get_default_missed_emis_threshold(session: Session) -> int:
    """Read configurable default_missed_emis threshold from config_settings."""
    setting = session.query(ConfigSetting).filter(ConfigSetting.key == "default_missed_emis").first()
    if setting is None:
        return 3
    try:
        parsed = int(setting.value)
        return max(0, parsed)
    except ValueError:
        return 3


def _normalize_phone(raw: str) -> str | None:
    digits = "".join(ch for ch in raw if ch.isdigit())
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    if len(digits) != 10:
        return None
    return digits


def _parse_non_negative_decimal(raw: str, field_name: str, errors: list[str]) -> Decimal | None:
    if not raw:
        errors.append(f"{field_name} is required")
        return None
    try:
        value = Decimal(raw)
    except InvalidOperation:
        errors.append(f"{field_name} must be a valid number")
        return None
    if not value.is_finite():
        errors.append(f"{field_name} must be a finite number")
        return None
    if value < 0:
        errors.append(f"{field_name} cannot be negative")
        return None
    return value.quantize(Decimal("0.01"))


def _parse_non_negative_int(raw: str, field_name: str, errors: list[str]) -> int | None:
    if not raw:
        errors.append(f"{field_name} is required")
        return None
    if not _INT_RE.match(raw):
        errors.append(f"{field_name} must be a whole number")
        return None
    value = int(raw)
    if value < 0:
        errors.append(f"{field_name} cannot be negative")
        return None
    return value


def _validate_row(raw_row: dict[str, str | None], reference_date: date) -> tuple[ValidatedRow | None, list[str]]:
    errors: list[str] = []

    def _cell(name: str) -> str:
        val = raw_row.get(name)
        return val.strip() if val is not None else ""

    account_number = _cell("account_number")
    if not account_number:
        errors.append("account_number is required")

    full_name = _cell("full_name")
    if not full_name:
        errors.append("full_name is required")

    raw_phone = _cell("phone")
    phone = _normalize_phone(raw_phone)
    if not raw_phone:
        errors.append("phone is required")
    elif phone is None:
        errors.append("phone must contain 10 digits")

    email = _cell("email") or None
    if email is not None:
        local_ok = "@" in email and not email.startswith("@")
        domain = email.split("@", 1)[1] if "@" in email else ""
        if not local_ok or "." not in domain or " " in email:
            errors.append("email is invalid")

    address = _cell("address") or None
    city = _cell("city")
    if not city:
        errors.append("city is required")

    state = _cell("state")
    if not state:
        errors.append("state is required")

    pin_code = _cell("pin_code")
    if not _PIN_CODE_RE.match(pin_code):
        errors.append("pin_code must be a 6-digit number")

    preferred_language = _cell("preferred_language") or "en"

    loan_amount = _parse_non_negative_decimal(_cell("loan_amount"), "loan_amount", errors)
    emi_amount = _parse_non_negative_decimal(_cell("emi_amount"), "emi_amount", errors)
    overdue_amount = _parse_non_negative_decimal(_cell("overdue_amount"), "overdue_amount", errors)
    missed_emis = _parse_non_negative_int(_cell("missed_emis"), "missed_emis", errors)
    dpd = _parse_non_negative_int(_cell("dpd"), "dpd", errors)
    broken_promises = _parse_non_negative_int(_cell("broken_promises"), "broken_promises", errors)

    last_payment_date: date | None = None
    raw_date = _cell("last_payment_date")
    if raw_date:
        try:
            last_payment_date = date.fromisoformat(raw_date)
        except ValueError:
            errors.append("last_payment_date must be YYYY-MM-DD")
        else:
            if last_payment_date > reference_date:
                errors.append("last_payment_date cannot be in the future")

    if errors:
        return None, errors

    def _opt_org_field(field_name: str, max_len: int) -> str | None:
        raw_val = (raw_row.get(field_name) or "").strip()
        if not raw_val:
            return None
        if len(raw_val) > max_len:
            errors.append(f"{field_name} exceeds {max_len} characters")
            return None
        return raw_val

    branch = _opt_org_field("branch", 80)
    region = _opt_org_field("region", 80)
    portfolio_code = _opt_org_field("portfolio_code", 64)

    return (
        ValidatedRow(
            account_number=account_number,
            full_name=full_name,
            phone=phone or "",
            email=email,
            address=address,
            city=city,
            state=state,
            pin_code=pin_code,
            preferred_language=preferred_language,
            loan_amount=loan_amount or Decimal("0.00"),
            emi_amount=emi_amount or Decimal("0.00"),
            overdue_amount=overdue_amount or Decimal("0.00"),
            missed_emis=missed_emis or 0,
            dpd=dpd or 0,
            last_payment_date=last_payment_date,
            broken_promises=broken_promises or 0,
            branch=branch,
            region=region,
            portfolio_code=portfolio_code,
        ),
        [],
    )


def _upsert_borrower(session: Session, row: ValidatedRow) -> Borrower:
    phone_hash = compute_phone_hash(row.phone)
    borrower = (
        session.query(Borrower)
        .filter(
            Borrower.phone_hash == phone_hash,
            func.lower(Borrower.full_name) == row.full_name.lower(),
        )
        .first()
    )
    if borrower is None:
        borrower = Borrower(
            full_name=row.full_name,
            phone=row.phone,
            phone_hash=phone_hash,
            email=row.email,
            address=row.address,
            city=row.city,
            state=row.state,
            pin_code=row.pin_code,
            preferred_language=row.preferred_language,
        )
        session.add(borrower)
        session.flush()
    else:
        borrower.phone = row.phone
        borrower.phone_hash = phone_hash
        borrower.email = row.email
        borrower.address = row.address
        borrower.city = row.city
        borrower.state = row.state
        borrower.pin_code = row.pin_code
        borrower.preferred_language = row.preferred_language
        session.flush()
    return borrower


def process_case_intake_csv(
    session: Session,
    *,
    content: bytes,
    actor: User,
    reference_date: date | None = None,
) -> dict[str, Any]:
    """Validate and ingest a CSV file of overdue accounts, scoring every valid case."""
    if not content:
        raise IntakeFileError("Uploaded CSV file is empty.")
    if len(content) > MAX_CSV_BYTES:
        raise IntakeFileError("Uploaded CSV file exceeds the 5 MB limit.")

    try:
        decoded = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise IntakeFileError("CSV file must be valid UTF-8 text.") from exc

    reader = csv.DictReader(io.StringIO(decoded))
    if not reader.fieldnames:
        raise IntakeFileError("CSV file is missing a header row.")

    headers = [name.strip() for name in reader.fieldnames if name is not None]
    reader.fieldnames = headers
    missing = [col for col in REQUIRED_COLUMNS if col not in headers]
    if missing:
        raise IntakeFileError(f"CSV is missing required columns: {', '.join(missing)}.")

    ref_date = reference_date or datetime.now(timezone.utc).date()
    default_threshold = get_default_missed_emis_threshold(session)
    active_weights = load_active_scoring_weights(session)
    active_model_version = get_active_model_version(session)

    created = 0
    updated = 0
    duplicates_blocked = 0
    skipped: list[dict[str, Any]] = []

    for row_number, raw_row in enumerate(reader, start=2):
        # Skip completely blank lines without reporting false validation errors.
        if not any((val or "").strip() for val in raw_row.values()):
            continue

        validated, errors = _validate_row(raw_row, ref_date)
        if validated is None:
            raw_acc = (raw_row.get("account_number") or "").strip() or None
            skipped.append(
                {
                    "row": row_number,
                    "masked_account": mask_account(raw_acc) if raw_acc else None,
                    "reason": "; ".join(errors),
                }
            )
            continue

        borrower = _upsert_borrower(session, validated)
        is_default = validated.missed_emis >= default_threshold

        account = (
            session.query(LoanAccount)
            .filter(LoanAccount.account_number == validated.account_number)
            .first()
        )
        existing_case: Case | None = None
        if account is None:
            account = LoanAccount(
                account_number=validated.account_number,
                borrower_id=borrower.id,
                loan_amount=validated.loan_amount,
                emi_amount=validated.emi_amount,
                overdue_amount=validated.overdue_amount,
                missed_emis=validated.missed_emis,
                dpd=validated.dpd,
                broken_promises=validated.broken_promises,
                last_payment_date=validated.last_payment_date,
            )
            session.add(account)
            session.flush()
        else:
            account.borrower_id = borrower.id
            account.loan_amount = validated.loan_amount
            account.emi_amount = validated.emi_amount
            account.overdue_amount = validated.overdue_amount
            account.missed_emis = validated.missed_emis
            account.dpd = validated.dpd
            account.last_payment_date = validated.last_payment_date
            existing_case = session.query(Case).filter(Case.account_id == account.id).first()
            db_broken = count_db_broken_promises(session, existing_case.id) if existing_case else 0
            # Never overwrite an already-higher stored or DB-broken promise count downward.
            account.broken_promises = max(
                int(account.broken_promises or 0),
                validated.broken_promises,
                db_broken,
            )
            session.flush()

        if existing_case is None:
            case = Case(
                account_id=account.id,
                status=CaseStatus.NEW,
                channel=None,
                is_default=is_default,
                assigned_agent_id=None,
                branch=validated.branch,
                region=validated.region,
                portfolio_code=validated.portfolio_code,
            )
            session.add(case)
            session.flush()
            created += 1
            case_action = "CASE_CREATED"
            effective_broken = account.broken_promises
        else:
            case = existing_case
            case.is_default = is_default
            if validated.branch is not None:
                case.branch = validated.branch
            if validated.region is not None:
                case.region = validated.region
            if validated.portfolio_code is not None:
                case.portfolio_code = validated.portfolio_code
            case.updated_at = utc_now()
            updated += 1
            duplicates_blocked += 1
            case_action = "CASE_UPDATED"
            effective_broken = account.broken_promises

        score_result = calculate_risk_score(
            dpd=validated.dpd,
            missed_emis=validated.missed_emis,
            overdue_amount=validated.overdue_amount,
            broken_promises=effective_broken,
            last_payment_date=validated.last_payment_date,
            reference_date=ref_date,
            weights=active_weights,
        )
        record_risk_score(
            session,
            case=case,
            score_result=score_result,
            model_version=active_model_version,
        )

        # Audit entries carry counts/IDs/scores only, never borrower personal data.
        log_action(
            session,
            action=case_action,
            entity_type="case",
            entity_id=str(case.id),
            actor_id=actor.id,
            actor_role=actor.role.value,
            details={"is_default": case.is_default, "status": case.status.value},
        )
        log_action(
            session,
            action="SCORE_CALCULATED",
            entity_type="case",
            entity_id=str(case.id),
            actor_id=actor.id,
            actor_role=actor.role.value,
            details={
                "score": score_result["score"],
                "band": get_score_band(score_result["score"]),
                "model_version": active_model_version,
            },
        )

    log_action(
        session,
        action="CASE_INTAKE",
        entity_type="intake",
        entity_id=None,
        actor_id=actor.id,
        actor_role=actor.role.value,
        details={
            "created": created,
            "updated": updated,
            "skipped_count": len(skipped),
            "duplicates_blocked": duplicates_blocked,
        },
    )
    session.commit()

    return {
        "created": created,
        "updated": updated,
        "skipped": skipped,
        "duplicates_blocked": duplicates_blocked,
    }
