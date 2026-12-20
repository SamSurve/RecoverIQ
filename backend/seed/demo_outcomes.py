"""Idempotent DEMO-ONLY seed script populating 26 DEMO-M9B-* accounts with confirmed outcomes.

Clearly labelled DEMO ONLY. Refuses to run when ENVIRONMENT is production.
Purpose: let reviewers see all 7 outcome buckets and real +/-20% rule-weight tuning
suggestions on the Learning page (while keeping the database honest before running it).

Pass --cleanup to remove only DEMO-M9B-* records (never touches Ramesh, Sneha, or DEMO-M10-*).
"""

from __future__ import annotations

import argparse
import csv
import io
import sys
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy.orm import Session

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings  # noqa: E402
from app.core.database import engine, init_db, utc_now  # noqa: E402
from app.models.cases import Allocation, Case, CaseScoreOverride, RiskScore, mark_case_paid_or_closed  # noqa: E402
from app.models.engagement import (  # noqa: E402
    BorrowerNote,
    ContactAttempt,
    Dispute,
    Payment,
    PaymentLink,
    Promise,
    Visit,
)
from app.models.enums import (  # noqa: E402
    CaseChannel,
    CaseStatus,
    ContactChannel,
    ContactStatus,
    DisputeReasonCode,
    DisputeStatus,
    PaymentMode,
    PaymentStatus,
    PromiseStatus,
    UserRole,
)
from app.models.governance import ScoringSuggestion  # noqa: E402
from app.models.users import Borrower, LoanAccount, User  # noqa: E402
from app.services.intake import REQUIRED_COLUMNS, process_case_intake_csv  # noqa: E402

PREFIX = "DEMO-M9B-"


def _build_demo_rows(today: date) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    cities = [
        ("Pune", "Maharashtra", "411030"),
        ("Nashik", "Maharashtra", "422001"),
        ("Mumbai", "Maharashtra", "400050"),
        ("Nagpur", "Maharashtra", "440001"),
    ]
    langs = ["en", "hi", "mr"]

    for i in range(1, 13):
        city, state, pin = cities[(i - 1) % len(cities)]
        rows.append(
            {
                "account_number": f"{PREFIX}H{i:02d}",
                "full_name": f"Demo High {i:02d}",
                "phone": f"970010{i:04d}",
                "email": f"m9b.high{i:02d}@demo.invalid",
                "address": f"{i} Demo Sector",
                "city": city,
                "state": state,
                "pin_code": pin,
                "preferred_language": langs[i % len(langs)],
                "loan_amount": "180000",
                "emi_amount": "12000",
                "overdue_amount": str(34000 + i * 1000),
                "missed_emis": "3",
                "dpd": str(74 + i * 2),
                "last_payment_date": (today - timedelta(days=95 + i)).isoformat(),
                "broken_promises": "1" if i <= 10 else "0",
            }
        )

    for i in range(1, 13):
        city, state, pin = cities[(i - 1) % len(cities)]
        rows.append(
            {
                "account_number": f"{PREFIX}L{i:02d}",
                "full_name": f"Demo Low {i:02d}",
                "phone": f"970020{i:04d}",
                "email": f"m9b.low{i:02d}@demo.invalid",
                "address": f"{i} Demo Park",
                "city": city,
                "state": state,
                "pin_code": pin,
                "preferred_language": langs[i % len(langs)],
                "loan_amount": "80000",
                "emi_amount": "4500",
                "overdue_amount": str(6000 + i * 500),
                "missed_emis": "1",
                "dpd": str(10 + i),
                "last_payment_date": (today - timedelta(days=12 + i)).isoformat(),
                "broken_promises": "0",
            }
        )

    # One disputed and one still-open demo case so all 7 outcome buckets show non-zero counts.
    rows.append(
        {
            "account_number": f"{PREFIX}D01",
            "full_name": "Demo Dispute 01",
            "phone": "9700300001",
            "email": "m9b.dispute01@demo.invalid",
            "address": "1 Demo Court",
            "city": "Pune",
            "state": "Maharashtra",
            "pin_code": "411001",
            "preferred_language": "mr",
            "loan_amount": "120000",
            "emi_amount": "8000",
            "overdue_amount": "16000",
            "missed_emis": "2",
            "dpd": "42",
            "last_payment_date": (today - timedelta(days=45)).isoformat(),
            "broken_promises": "0",
        }
    )
    rows.append(
        {
            "account_number": f"{PREFIX}O01",
            "full_name": "Demo Open 01",
            "phone": "9700300002",
            "email": "m9b.open01@demo.invalid",
            "address": "2 Demo Plaza",
            "city": "Nashik",
            "state": "Maharashtra",
            "pin_code": "422001",
            "preferred_language": "en",
            "loan_amount": "90000",
            "emi_amount": "6000",
            "overdue_amount": "12000",
            "missed_emis": "1",
            "dpd": "28",
            "last_payment_date": (today - timedelta(days=28)).isoformat(),
            "broken_promises": "0",
        }
    )
    return rows


def _to_csv_bytes(rows: list[dict[str, str]]) -> bytes:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(REQUIRED_COLUMNS))
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue().encode("utf-8")


def seed_demo_outcomes(session: Session) -> dict[str, int]:
    """Idempotently seed DEMO-M9B-* cases with confirmed outcomes for Learning demo."""
    actor = (
        session.query(User).filter(User.username == "exec").first()
        or session.query(User).filter(User.role == UserRole.L1_MANAGER).first()
    )
    if actor is None:
        raise RuntimeError("No exec or l1manager user found. Run backend/seed/seed_users.py first.")
    agent1 = session.query(User).filter(User.username == "agent1").first() or actor

    today = date.today()
    now = utc_now()
    existing_count = (
        session.query(LoanAccount)
        .filter(LoanAccount.account_number.like(f"{PREFIX}%"))
        .count()
    )
    if existing_count >= 26:
        return {"created_cases": 0, "seeded_outcomes": 0, "already_seeded": existing_count}

    intake_summary = process_case_intake_csv(
        session,
        content=_to_csv_bytes(_build_demo_rows(today)),
        actor=actor,
        reference_date=today,
    )

    seeded_outcomes = 0

    def _get_case(acc_no: str) -> Case:
        return (
            session.query(Case)
            .join(LoanAccount, Case.account_id == LoanAccount.id)
            .filter(LoanAccount.account_number == acc_no)
            .one()
        )

    # High-risk cohort: 6 PROMISE_BROKEN, 4 NO_CONTACT, 2 PARTIAL_PAID.
    for i in range(1, 13):
        case = _get_case(f"{PREFIX}H{i:02d}")
        if case.channel is None:
            case.channel = CaseChannel.FIELD
            case.assigned_agent_id = agent1.id
            case.status = CaseStatus.IN_PROGRESS
        has_history = (
            session.query(Payment).filter_by(case_id=case.id).count()
            + session.query(Promise).filter_by(case_id=case.id).count()
            + session.query(ContactAttempt).filter_by(case_id=case.id).count()
        )
        if has_history:
            continue
        if i <= 6:
            session.add(
                Promise(
                    case_id=case.id,
                    promised_date=today - timedelta(days=6),
                    promised_amount=Decimal("10000.00"),
                    status=PromiseStatus.BROKEN,
                    created_by=agent1.id,
                    created_at=now - timedelta(days=10),
                    resolved_at=now - timedelta(days=3),
                )
            )
            seeded_outcomes += 1
        elif i <= 10:
            session.add(
                ContactAttempt(
                    case_id=case.id,
                    channel=ContactChannel.CALL,
                    status=ContactStatus.SENT,
                    message="No answer",
                    sent_at=now - timedelta(days=3),
                )
            )
            seeded_outcomes += 1
        else:
            session.add(
                Payment(
                    case_id=case.id,
                    amount=Decimal("5000.00"),
                    mode=PaymentMode.ON_SPOT,
                    idempotency_key=f"demo-m9b-pay-h{i:02d}",
                    gateway_reference=f"MOCK-M9B-H{i:02d}",
                    status=PaymentStatus.CONFIRMED,
                    confirmed_at=now - timedelta(days=2),
                )
            )
            seeded_outcomes += 1

    # Low-risk cohort: 7 PAID_IN_FULL, 3 PROMISE_KEPT, 2 NO_CONTACT.
    for i in range(1, 13):
        case = _get_case(f"{PREFIX}L{i:02d}")
        if case.channel is None:
            case.channel = CaseChannel.DIGITAL
            case.status = CaseStatus.NEW
        has_history = (
            session.query(Payment).filter_by(case_id=case.id).count()
            + session.query(Promise).filter_by(case_id=case.id).count()
            + session.query(ContactAttempt).filter_by(case_id=case.id).count()
        )
        if has_history:
            continue
        overdue = Decimal(str(case.account.overdue_amount))
        if i <= 7:
            pay = Payment(
                case_id=case.id,
                amount=overdue,
                mode=PaymentMode.LINK,
                idempotency_key=f"demo-m9b-pay-l{i:02d}",
                gateway_reference=f"MOCK-M9B-L{i:02d}",
                status=PaymentStatus.CONFIRMED,
                confirmed_at=now - timedelta(days=2),
            )
            session.add(pay)
            session.flush()
            mark_case_paid_or_closed(session, case, CaseStatus.PAID, payment_id=pay.id)
            seeded_outcomes += 1
        elif i <= 10:
            part = Decimal("3000.00")
            session.add(
                Payment(
                    case_id=case.id,
                    amount=part,
                    mode=PaymentMode.LINK,
                    idempotency_key=f"demo-m9b-pay-lp{i:02d}",
                    gateway_reference=f"MOCK-M9B-LP{i:02d}",
                    status=PaymentStatus.CONFIRMED,
                    confirmed_at=now - timedelta(days=2),
                )
            )
            session.add(
                Promise(
                    case_id=case.id,
                    promised_date=today - timedelta(days=4),
                    promised_amount=part,
                    status=PromiseStatus.KEPT,
                    created_by=agent1.id,
                    created_at=now - timedelta(days=8),
                    resolved_at=now - timedelta(days=2),
                )
            )
            seeded_outcomes += 1
        else:
            for n in range(2):
                session.add(
                    ContactAttempt(
                        case_id=case.id,
                        channel=ContactChannel.WHATSAPP,
                        status=ContactStatus.SENT,
                        message=f"MOCK reminder {n + 1}",
                        language=case.account.borrower.preferred_language,
                        sent_at=now - timedelta(days=5 - n),
                    )
                )
            seeded_outcomes += 1

    # Disputed case.
    disp_case = _get_case(f"{PREFIX}D01")
    if session.query(Dispute).filter_by(case_id=disp_case.id).count() == 0:
        disp_case.channel = CaseChannel.FIELD
        disp_case.assigned_agent_id = agent1.id
        disp_case.status = CaseStatus.DISPUTED
        session.add(
            Dispute(
                case_id=disp_case.id,
                reason_code=DisputeReasonCode.WRONG_AMOUNT.value,
                reason="DEMO ONLY dispute sample",
                status=DisputeStatus.OPEN,
                created_by=agent1.id,
                created_at=now - timedelta(days=2),
            )
        )
        seeded_outcomes += 1

    # Still-open case.
    open_case = _get_case(f"{PREFIX}O01")
    if open_case.channel is None:
        open_case.channel = CaseChannel.DIGITAL
        open_case.status = CaseStatus.NEW

    session.commit()
    return {
        "created_cases": int(intake_summary["created"]),
        "seeded_outcomes": seeded_outcomes,
        "already_seeded": 0,
    }


def cleanup_demo_outcomes(session: Session) -> dict[str, int]:
    """Remove only DEMO-M9B-* accounts, cases, child rows, and pending demo suggestions."""
    accounts = (
        session.query(LoanAccount)
        .filter(LoanAccount.account_number.like(f"{PREFIX}%"))
        .all()
    )
    if not accounts:
        return {"removed_cases": 0, "removed_accounts": 0, "removed_borrowers": 0}

    account_ids = [a.id for a in accounts]
    borrower_ids = [a.borrower_id for a in accounts]
    cases = session.query(Case).filter(Case.account_id.in_(account_ids)).all()
    case_ids = [c.id for c in cases]

    if case_ids:
        for model in (
            CaseScoreOverride,
            RiskScore,
            Allocation,
            Visit,
            ContactAttempt,
            Payment,
            PaymentLink,
            Promise,
            Dispute,
            BorrowerNote,
        ):
            session.query(model).filter(model.case_id.in_(case_ids)).delete(synchronize_session=False)
        session.query(Case).filter(Case.id.in_(case_ids)).delete(synchronize_session=False)

    session.query(LoanAccount).filter(LoanAccount.id.in_(account_ids)).delete(synchronize_session=False)
    removed_borrowers = 0
    for bid in set(borrower_ids):
        still_used = session.query(LoanAccount.id).filter_by(borrower_id=bid).first()
        if still_used is None:
            session.query(Borrower).filter_by(id=bid).delete(synchronize_session=False)
            removed_borrowers += 1

    # Remove any unapproved PENDING suggestions that relied on the deleted demo cohort.
    session.query(ScoringSuggestion).filter(
        ScoringSuggestion.status == "PENDING"
    ).delete(synchronize_session=False)

    session.commit()
    return {
        "removed_cases": len(case_ids),
        "removed_accounts": len(account_ids),
        "removed_borrowers": removed_borrowers,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="DEMO-ONLY outcome data seed for Module 9B Learning.")
    parser.add_argument("--cleanup", action="store_true", help="Remove DEMO-M9B-* records only.")
    args = parser.parse_args()

    settings = get_settings()
    if settings.is_production:
        print("Refusing to run demo_outcomes.py when ENVIRONMENT is production.", file=sys.stderr)
        raise SystemExit(1)

    init_db(engine)
    with Session(bind=engine) as session:
        if args.cleanup:
            summary = cleanup_demo_outcomes(session)
            print(f"DEMO ONLY cleanup complete: {summary}")
        else:
            summary = seed_demo_outcomes(session)
            print(f"DEMO ONLY outcome seed complete: {summary}")


if __name__ == "__main__":
    main()
