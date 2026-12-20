"""Fair-practice multilingual message templates for MOCK digital nudges and payment receipts.

NOTE: Hindi and Marathi templates in backend/app/data/nudge_templates.json are drafted for
demo, must be reviewed by a native speaker before use with real borrowers.
All messages are clearly labelled as MOCK/demo notifications and intentionally avoid
threats, legal pressure, shaming, or urgency coercion (fair-practice tone).
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

from app.models.enums import ContactChannel

TEMPLATES_PATH = Path(__file__).resolve().parents[1] / "data" / "nudge_templates.json"
COMPANY_NAME_PLACEHOLDER = "[Company Name - RecoverIQ Demo]"
OPT_OUT_LINE = "Reply STOP to opt out of digital reminders."
SUPPORTED_TEMPLATE_LANGUAGES: tuple[str, ...] = ("en", "hi", "mr")

_TEMPLATES_CACHE: dict[str, Any] = {"mtime": None, "data": None}


def load_nudge_templates(path: Path = TEMPLATES_PATH) -> dict[str, Any]:
    """Load multilingual nudge templates from JSON with mtime-based reload."""
    mtime = path.stat().st_mtime
    if path == TEMPLATES_PATH and _TEMPLATES_CACHE["mtime"] == mtime and _TEMPLATES_CACHE["data"] is not None:
        return _TEMPLATES_CACHE["data"]
    data = json.loads(path.read_text(encoding="utf-8"))
    if path == TEMPLATES_PATH:
        _TEMPLATES_CACHE["mtime"] = mtime
        _TEMPLATES_CACHE["data"] = data
    return data


def resolve_template_language(language: str | None) -> str:
    """Resolve borrower preferred_language to en | hi | mr, falling back to English."""
    data = load_nudge_templates()
    languages = data.get("languages", {})
    code = (language or "en").strip().lower()
    if "-" in code:
        code = code.split("-", 1)[0]
    if "_" in code:
        code = code.split("_", 1)[0]
    if code in languages:
        return code
    return "en"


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
    language: str | None = "en",
) -> str:
    """Render a polite, fair-practice reminder in en/hi/mr (falls back to English)."""
    lang = resolve_template_language(language)
    bundle = load_nudge_templates()["languages"][lang]
    channel_templates = bundle["nudge"]
    template = channel_templates.get(channel.value) or channel_templates["WHATSAPP"]
    return template.format(
        company_name=company_name,
        first=_first_name(borrower_name),
        amount_text=_format_inr_plain(amount_due),
        payment_link=payment_link,
        opt_out_line=bundle["opt_out_line"],
    )


def render_receipt_message(
    *,
    borrower_name: str,
    receipt_number: str,
    amount: Decimal,
    masked_account: str,
    company_name: str = COMPANY_NAME_PLACEHOLDER,
    language: str | None = "en",
) -> str:
    """Render a MOCK receipt confirmation notification in en/hi/mr (falls back to English)."""
    lang = resolve_template_language(language)
    bundle = load_nudge_templates()["languages"][lang]
    return bundle["receipt"].format(
        company_name=company_name,
        first=_first_name(borrower_name),
        amount_text=_format_inr_plain(amount),
        masked_account=masked_account,
        receipt_number=receipt_number,
        opt_out_line=bundle["opt_out_line"],
    )


def render_promise_reminder_message(
    *,
    channel: ContactChannel,
    borrower_name: str,
    promised_amount: Decimal,
    promised_date: str,
    payment_link: str,
    company_name: str = COMPANY_NAME_PLACEHOLDER,
    language: str | None = "en",
) -> str:
    """Render a polite reminder on the day before a promised date in en/hi/mr (fallback en)."""
    lang = resolve_template_language(language)
    bundle = load_nudge_templates()["languages"][lang]
    channel_templates = bundle["promise_reminder"]
    template = channel_templates.get(channel.value) or channel_templates["WHATSAPP"]
    return template.format(
        company_name=company_name,
        first=_first_name(borrower_name),
        amount_text=_format_inr_plain(promised_amount),
        promised_date=promised_date,
        payment_link=payment_link,
        opt_out_line=bundle["opt_out_line"],
    )
