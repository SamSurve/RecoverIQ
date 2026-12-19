"""Fair-practice message templates for MOCK digital nudges and payment receipts.

All messages are clearly labelled as MOCK/demo notifications and intentionally avoid
threats, legal pressure, or urgency coercion (fair-practice tone).
"""

from __future__ import annotations

from decimal import Decimal

from app.models.enums import ContactChannel

COMPANY_NAME_PLACEHOLDER = "[Company Name - RecoverIQ Demo]"
OPT_OUT_LINE = "Reply STOP to opt out of digital reminders."


def _format_inr_plain(amount: Decimal) -> str:
    quantized = Decimal(str(amount)).quantize(Decimal("0.01"))
    return f"Rs {quantized:,.2f}"


def _first_name(full_name: str | None) -> str:
    cleaned = (full_name or "").strip()
    if not cleaned:
        return "Customer"
    return cleaned.split()[0]


def render_nudge_message(
    *,
    channel: ContactChannel,
    borrower_name: str,
    amount_due: Decimal,
    payment_link: str,
    company_name: str = COMPANY_NAME_PLACEHOLDER,
) -> str:
    """Render a polite, fair-practice reminder for the given mock channel."""
    first = _first_name(borrower_name)
    amount_text = _format_inr_plain(amount_due)

    if channel == ContactChannel.EMAIL:
        return (
            f"[MOCK EMAIL] Subject: Friendly payment reminder from {company_name}\n\n"
            f"Hello {first},\n\n"
            f"This is a gentle reminder from {company_name} that {amount_text} is currently due on your account. "
            f"Whenever convenient, you can view the details and complete your payment using this secure one-time link:\n"
            f"{payment_link}\n\n"
            f"If you have already made this payment or need assistance, please reach out to our support team.\n"
            f"{OPT_OUT_LINE}"
        )

    if channel == ContactChannel.SMS:
        return (
            f"[MOCK SMS] Hello {first}, a gentle reminder from {company_name}: "
            f"{amount_text} is due on your account. Pay safely here: {payment_link} "
            f"Reach out if you need help. {OPT_OUT_LINE}"
        )

    return (
        f"[MOCK WHATSAPP] Hello {first}, this is a friendly reminder from {company_name}. "
        f"Your current amount due is {amount_text}. "
        f"You can review and pay at your convenience via this secure one-time link: {payment_link} "
        f"Let us know if you need any assistance. {OPT_OUT_LINE}"
    )


def render_receipt_message(
    *,
    borrower_name: str,
    receipt_number: str,
    amount: Decimal,
    masked_account: str,
    company_name: str = COMPANY_NAME_PLACEHOLDER,
) -> str:
    """Render a MOCK receipt confirmation notification (no real money, no full account number)."""
    first = _first_name(borrower_name)
    amount_text = _format_inr_plain(amount)
    return (
        f"[MOCK RECEIPT] Hello {first}, thank you for your payment of {amount_text} "
        f"toward account {masked_account} with {company_name}. "
        f"Receipt number: {receipt_number}. Demo payment, no real money. {OPT_OUT_LINE}"
    )


def render_promise_reminder_message(
    *,
    channel: ContactChannel,
    borrower_name: str,
    promised_amount: Decimal,
    promised_date: str,
    payment_link: str,
    company_name: str = COMPANY_NAME_PLACEHOLDER,
) -> str:
    """Render a polite, fair-practice reminder on the day before a promised payment date."""
    first = _first_name(borrower_name)
    amount_text = _format_inr_plain(promised_amount)

    if channel == ContactChannel.EMAIL:
        return (
            f"[MOCK EMAIL] Subject: Friendly reminder about your {promised_date} payment plan\n\n"
            f"Hello {first},\n\n"
            f"This is a gentle reminder from {company_name} about your planned payment of {amount_text} "
            f"scheduled for {promised_date}. Whenever convenient, you can complete it via this secure one-time link:\n"
            f"{payment_link}\n\n"
            f"If your plans have changed or you need assistance, please reach out to our team.\n"
            f"{OPT_OUT_LINE}"
        )

    if channel == ContactChannel.SMS:
        return (
            f"[MOCK SMS] Hello {first}, friendly reminder from {company_name}: "
            f"your planned payment of {amount_text} is scheduled for {promised_date}. "
            f"Pay safely here: {payment_link} Reach out if you need help. {OPT_OUT_LINE}"
        )

    return (
        f"[MOCK WHATSAPP] Hello {first}, this is a gentle reminder from {company_name} "
        f"about your planned payment of {amount_text} scheduled for {promised_date}. "
        f"You can pay at your convenience via this secure one-time link: {payment_link} "
        f"Please reach out if you need any assistance. {OPT_OUT_LINE}"
    )
