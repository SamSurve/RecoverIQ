"""Idempotent DEMO-ONLY seed script adding sample borrower notes across cities and states.

Clearly labelled DEMO ONLY. Refuses to run when ENVIRONMENT is production.
Adds sample Hindi, Marathi, and English notes to existing demo cases across Pune, Nashik,
Mumbai, and Nagpur, and adds out-of-state demo borrowers (Karnataka and Gujarat) via the
normal CSV intake service because sample_cases.csv covers Maharashtra only.

Pass --cleanup to remove Module 10 demo notes and DEMO-M10-* demo records cleanly.
"""

from __future__ import annotations

import argparse
import csv
import io
import sys
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy.orm import Session

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings  # noqa: E402
from app.core.database import engine, init_db, utc_now  # noqa: E402
from app.models.cases import Allocation, Case, RiskScore  # noqa: E402
from app.models.engagement import BorrowerNote  # noqa: E402
from app.models.enums import NoteReasonCode, NoteSource  # noqa: E402
from app.models.users import Borrower, LoanAccount, User  # noqa: E402
from app.services.intake import REQUIRED_COLUMNS, process_case_intake_csv  # noqa: E402
from app.services.sentiment import score_text_sentiment  # noqa: E402

DEMO_STATE_ACCOUNTS: list[dict[str, str]] = [
    {
        "account_number": "DEMO-M10-KA01",
        "full_name": "Kiran Rao",
        "phone": "9845001101",
        "email": "kiran.rao@demo.invalid",
        "address": "10 Demo Street",
        "city": "Bengaluru",
        "state": "Karnataka",
        "pin_code": "560001",
        "preferred_language": "en",
        "loan_amount": "150000",
        "emi_amount": "7500",
        "overdue_amount": "15000",
        "missed_emis": "2",
        "dpd": "38",
        "last_payment_date": "2026-10-25",
        "broken_promises": "0",
    },
    {
        "account_number": "DEMO-M10-KA02",
        "full_name": "Meenakshi Bhat",
        "phone": "9845001102",
        "email": "meenakshi.bhat@demo.invalid",
        "address": "22 Demo Avenue",
        "city": "Bengaluru",
        "state": "Karnataka",
        "pin_code": "560034",
        "preferred_language": "hi",
        "loan_amount": "220000",
        "emi_amount": "11000",
        "overdue_amount": "33000",
        "missed_emis": "3",
        "dpd": "68",
        "last_payment_date": "2026-09-20",
        "broken_promises": "1",
    },
    {
        "account_number": "DEMO-M10-KA03",
        "full_name": "Harish Gowda",
        "phone": "9845001103",
        "email": "harish.gowda@demo.invalid",
        "address": "35 Demo Cross",
        "city": "Bengaluru",
        "state": "Karnataka",
        "pin_code": "560001",
        "preferred_language": "en",
        "loan_amount": "95000",
        "emi_amount": "5000",
        "overdue_amount": "5000",
        "missed_emis": "1",
        "dpd": "14",
        "last_payment_date": "2026-11-18",
        "broken_promises": "0",
    },
    {
        "account_number": "DEMO-M10-GJ01",
        "full_name": "Hetal Shah",
        "phone": "9825002201",
        "email": "hetal.shah@demo.invalid",
        "address": "8 Demo Marg",
        "city": "Ahmedabad",
        "state": "Gujarat",
        "pin_code": "380001",
        "preferred_language": "hi",
        "loan_amount": "130000",
        "emi_amount": "6500",
        "overdue_amount": "13000",
        "missed_emis": "2",
        "dpd": "31",
        "last_payment_date": "2026-11-01",
        "broken_promises": "0",
    },
    {
        "account_number": "DEMO-M10-GJ02",
        "full_name": "Rohan Desai",
        "phone": "9825002202",
        "email": "rohan.desai@demo.invalid",
        "address": "14 Demo Road",
        "city": "Ahmedabad",
        "state": "Gujarat",
        "pin_code": "380009",
        "preferred_language": "en",
        "loan_amount": "110000",
        "emi_amount": "5500",
        "overdue_amount": "5500",
        "missed_emis": "1",
        "dpd": "16",
        "last_payment_date": "2026-11-15",
        "broken_promises": "0",
    },
]

# DEMO ONLY sample notes covering positive, negative, neutral, mixed, and negated phrasings.
# Gujarat intentionally gets 2 notes (< default sentiment_min_notes=3) to demonstrate privacy suppression.
DEMO_NOTES: list[dict[str, object]] = [
    # Pune (4 notes -> visible, MIXED/NEGATIVE)
    {
        "account_number": "DEMO-ACC-0001",
        "text": "[DEMO] आजारपण आहे पण पुढच्या आठवड्यात पैसे नक्की देईन",
        "language": "mr",
        "source": NoteSource.VOICE,
        "reason_code": NoteReasonCode.MEDICAL,
        "promise_offset_days": 5,
        "days_ago": 1,
    },
    {
        "account_number": "DEMO-ACC-0003",
        "text": "[DEMO] Lost job last month and struggling with medical bills right now",
        "language": "en",
        "source": NoteSource.TYPED,
        "reason_code": NoteReasonCode.JOB_LOSS,
        "promise_offset_days": None,
        "days_ago": 2,
    },
    {
        "account_number": "DEMO-ACC-0009",
        "text": "[DEMO] काही अडचण नाही, वेळेवर पैसे भरेन",
        "language": "mr",
        "source": NoteSource.VOICE,
        "reason_code": NoteReasonCode.FORGOT,
        "promise_offset_days": 3,
        "days_ago": 2,
    },
    {
        "account_number": "DEMO-ACC-0012",
        "text": "[DEMO] No problem, I will transfer the amount tomorrow",
        "language": "en",
        "source": NoteSource.TYPED,
        "reason_code": NoteReasonCode.FORGOT,
        "promise_offset_days": 1,
        "days_ago": 3,
    },
    # Nashik (3 notes -> visible, POSITIVE)
    {
        "account_number": "DEMO-ACC-0002",
        "text": "[DEMO] पैसे शुक्रवारी नक्की देईन, धन्यवाद",
        "language": "mr",
        "source": NoteSource.TYPED,
        "reason_code": NoteReasonCode.FORGOT,
        "promise_offset_days": 2,
        "days_ago": 1,
    },
    {
        "account_number": "DEMO-ACC-0004",
        "text": "[DEMO] पैसे नहीं हैं अभी, अगले हफ्ते तक व्यवस्था करूंगा",
        "language": "hi",
        "source": NoteSource.VOICE,
        "reason_code": NoteReasonCode.BUSINESS_SLOWDOWN,
        "promise_offset_days": None,
        "days_ago": 2,
    },
    {
        "account_number": "DEMO-ACC-0011",
        "text": "[DEMO] nakki pay karin, sahakarya kela badal aabhar",
        "language": "mr",
        "source": NoteSource.TYPED,
        "reason_code": NoteReasonCode.TRAVEL,
        "promise_offset_days": 4,
        "days_ago": 3,
    },
    # Mumbai (3 notes -> visible, NEGATIVE)
    {
        "account_number": "DEMO-ACC-0005",
        "text": "[DEMO] Will not pay until the wrong amount dispute is resolved",
        "language": "en",
        "source": NoteSource.TYPED,
        "reason_code": NoteReasonCode.DISPUTE,
        "promise_offset_days": None,
        "days_ago": 1,
    },
    {
        "account_number": "DEMO-ACC-0006",
        "text": "[DEMO] नोकरी गेली, या महिन्यात पैसे देणार नाही",
        "language": "mr",
        "source": NoteSource.VOICE,
        "reason_code": NoteReasonCode.JOB_LOSS,
        "promise_offset_days": None,
        "days_ago": 2,
    },
    {
        "account_number": "DEMO-ACC-0010",
        "text": "[DEMO] Asked to call back after travel on Monday",
        "language": "en",
        "source": NoteSource.TYPED,
        "reason_code": NoteReasonCode.TRAVEL,
        "promise_offset_days": None,
        "days_ago": 4,
    },
    # Nagpur (2 notes -> intentionally < 3 to demonstrate city privacy suppression)
    {
        "account_number": "DEMO-ACC-0007",
        "text": "[DEMO] नौकरी चली गई और अस्पताल में खर्च चल रहा है",
        "language": "hi",
        "source": NoteSource.VOICE,
        "reason_code": NoteReasonCode.MEDICAL,
        "promise_offset_days": None,
        "days_ago": 2,
    },
    {
        "account_number": "DEMO-ACC-0008",
        "text": "[DEMO] Will pay once invoice clears this week",
        "language": "en",
        "source": NoteSource.TYPED,
        "reason_code": NoteReasonCode.BUSINESS_SLOWDOWN,
        "promise_offset_days": 4,
        "days_ago": 3,
    },
    # Karnataka / Bengaluru (4 notes -> visible second state)
    {
        "account_number": "DEMO-M10-KA01",
        "text": "[DEMO] Ready to pay on time, thank you for the polite reminder",
        "language": "en",
        "source": NoteSource.TYPED,
        "reason_code": NoteReasonCode.FORGOT,
        "promise_offset_days": 2,
        "days_ago": 1,
    },
    {
        "account_number": "DEMO-M10-KA02",
        "text": "[DEMO] कोई समस्या नहीं, कल भुगतान कर दूंगा",
        "language": "hi",
        "source": NoteSource.VOICE,
        "reason_code": NoteReasonCode.TRAVEL,
        "promise_offset_days": 1,
        "days_ago": 2,
    },
    {
        "account_number": "DEMO-M10-KA02",
        "text": "[DEMO] Earlier call mentioned hospital visit last week",
        "language": "en",
        "source": NoteSource.TYPED,
        "reason_code": NoteReasonCode.MEDICAL,
        "promise_offset_days": None,
        "days_ago": 5,
    },
    {
        "account_number": "DEMO-M10-KA03",
        "text": "[DEMO] Will confirm transfer after speaking with family",
        "language": "en",
        "source": NoteSource.TYPED,
        "reason_code": NoteReasonCode.OTHER,
        "promise_offset_days": None,
        "days_ago": 3,
    },
    # Gujarat / Ahmedabad (2 notes -> intentionally < 3 to demonstrate state privacy suppression)
    {
        "account_number": "DEMO-M10-GJ01",
        "text": "[DEMO] bahut mushkil hai lekin pay karunga",
        "language": "hi",
        "source": NoteSource.TYPED,
        "reason_code": NoteReasonCode.BUSINESS_SLOWDOWN,
        "promise_offset_days": None,
        "days_ago": 2,
    },
    {
        "account_number": "DEMO-M10-GJ02",
        "text": "[DEMO] Requested a callback next week",
        "language": "en",
        "source": NoteSource.TYPED,
        "reason_code": NoteReasonCode.TRAVEL,
        "promise_offset_days": None,
        "days_ago": 3,
    },
]


def _build_demo_csv_bytes() -> bytes:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(REQUIRED_COLUMNS))
    writer.writeheader()
    for row in DEMO_STATE_ACCOUNTS:
        writer.writerow(row)
    return buf.getvalue().encode("utf-8")


def seed_demo_notes(session: Session) -> dict[str, int]:
    """Ingest out-of-state demo accounts (via normal intake) and insert idempotent sample notes."""
    actor = (
        session.query(User).filter_by(username="exec").first()
        or session.query(User).filter_by(username="l1manager").first()
        or session.query(User).first()
    )
    default_agent = session.query(User).filter_by(username="agent1").first() or actor
    if actor is None or default_agent is None:
        raise RuntimeError("No users found. Run seed_users.py before demo_notes.py.")

    existing_demo_accounts = {
        row[0]
        for row in session.query(LoanAccount.account_number)
        .filter(LoanAccount.account_number.like("DEMO-M10-%"))
        .all()
    }
    intake_created = 0
    if len(existing_demo_accounts) < len(DEMO_STATE_ACCOUNTS):
        summary = process_case_intake_csv(session, content=_build_demo_csv_bytes(), actor=actor)
        intake_created = int(summary["created"])

    now = utc_now()
    notes_created = 0
    notes_skipped = 0

    for item in DEMO_NOTES:
        acc_no = str(item["account_number"])
        case = (
            session.query(Case)
            .join(LoanAccount, Case.account_id == LoanAccount.id)
            .filter(LoanAccount.account_number == acc_no)
            .first()
        )
        if case is None:
            notes_skipped += 1
            continue

        note_text = str(item["text"])
        existing_texts = {
            row.text
            for row in session.query(BorrowerNote)
            .filter(BorrowerNote.case_id == case.id)
            .all()
        }
        if note_text in existing_texts:
            notes_skipped += 1
            continue

        recorder_id = case.assigned_agent_id or default_agent.id
        language = str(item["language"])
        scored = score_text_sentiment(note_text, language=language, session=session)
        offset = item["promise_offset_days"]
        stated_date = (date.today() + timedelta(days=int(offset))) if offset is not None else None
        reason_code = item["reason_code"]

        session.add(
            BorrowerNote(
                case_id=case.id,
                agent_id=recorder_id,
                text=note_text,
                language=language,
                source=item["source"],
                reason_code=reason_code.value if isinstance(reason_code, NoteReasonCode) else None,
                stated_promise_date=stated_date,
                sentiment=scored["label"],
                sentiment_score=scored["score"],
                sentiment_matches=scored["matches"],
                created_at=now - timedelta(days=int(item["days_ago"])),
            )
        )
        notes_created += 1

    session.commit()
    return {
        "demo_accounts_created": intake_created,
        "notes_created": notes_created,
        "notes_skipped": notes_skipped,
    }


def cleanup_demo_notes(session: Session) -> dict[str, int]:
    """Delete DEMO-ONLY Module 10 notes (prefixed [DEMO]) and DEMO-M10-* intake records."""
    all_notes = session.query(BorrowerNote).all()
    notes_deleted = 0
    for note in all_notes:
        if (note.text or "").startswith("[DEMO] "):
            session.delete(note)
            notes_deleted += 1
    session.flush()

    demo_accounts = (
        session.query(LoanAccount)
        .filter(LoanAccount.account_number.like("DEMO-M10-%"))
        .all()
    )
    account_ids = [acc.id for acc in demo_accounts]
    borrower_ids = [acc.borrower_id for acc in demo_accounts]

    cases_deleted = 0
    if account_ids:
        demo_cases = session.query(Case).filter(Case.account_id.in_(account_ids)).all()
        case_ids = [c.id for c in demo_cases]
        if case_ids:
            session.query(BorrowerNote).filter(BorrowerNote.case_id.in_(case_ids)).delete(
                synchronize_session=False
            )
            session.query(RiskScore).filter(RiskScore.case_id.in_(case_ids)).delete(
                synchronize_session=False
            )
            session.query(Allocation).filter(Allocation.case_id.in_(case_ids)).delete(
                synchronize_session=False
            )
            cases_deleted = int(
                session.query(Case)
                .filter(Case.id.in_(case_ids))
                .delete(synchronize_session=False)
            )
        session.query(LoanAccount).filter(LoanAccount.id.in_(account_ids)).delete(
            synchronize_session=False
        )
    if borrower_ids:
        for b_id in set(borrower_ids):
            still_used = session.query(LoanAccount.id).filter_by(borrower_id=b_id).first()
            if still_used is None:
                session.query(Borrower).filter_by(id=b_id).delete(synchronize_session=False)

    session.commit()
    return {"notes_deleted": notes_deleted, "demo_cases_deleted": cases_deleted}


def main() -> None:
    parser = argparse.ArgumentParser(description="DEMO ONLY borrower notes & multi-state seed script.")
    parser.add_argument("--cleanup", action="store_true", help="Remove DEMO ONLY Module 10 notes and cases.")
    args = parser.parse_args()

    settings = get_settings()
    if settings.is_production:
        print("Refusing to run demo_notes.py when ENVIRONMENT is production.", file=sys.stderr)
        sys.exit(1)

    init_db(engine)
    with Session(bind=engine) as session:
        if args.cleanup:
            summary = cleanup_demo_notes(session)
            print(f"DEMO ONLY notes cleanup complete: {summary}")
        else:
            summary = seed_demo_notes(session)
            print(f"DEMO ONLY notes seed complete: {summary}")


if __name__ == "__main__":
    main()
