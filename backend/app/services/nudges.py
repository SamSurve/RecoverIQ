"""Digital nudge engine with MOCK providers, timezone-aware quiet hours, and frequency caps."""

from __future__ import annotations

import logging
import re
import secrets
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, or_
from sqlalchemy.orm import Session, joinedload

from app.core.config import Settings
from app.core.database import utc_now
from app.core.security import get_visible_user_ids
from app.models.cases import Case
from app.models.engagement import ContactAttempt, Payment, PaymentLink, Promise
from app.models.enums import (
    CaseChannel,
    CaseStatus,
    ContactChannel,
    ContactStatus,
    PaymentStatus,
    PromiseStatus,
    UserRole,
)
from app.models.governance import ConfigSetting
from app.models.users import LoanAccount, User
from app.services.audit import log_action
from app.services.nudge_templates import (
    render_nudge_message,
    render_promise_reminder_message,
    resolve_template_language,
)

logger = logging.getLogger("recoveriq.nudges")

DEFAULT_QUIET_HOURS_START = "20:00"
DEFAULT_QUIET_HOURS_END = "08:00"
DEFAULT_TIMEZONE = "Asia/Kolkata"
DEFAULT_MAX_CONTACTS_PER_WEEK = 3
DEFAULT_NUDGE_CHANNELS_ORDER = "WHATSAPP,SMS,EMAIL"
DEFAULT_PAYMENT_LINK_TTL_HOURS = 72

DIGITAL_NUDGE_CHANNELS: tuple[ContactChannel, ...] = (
    ContactChannel.WHATSAPP,
    ContactChannel.SMS,
    ContactChannel.EMAIL,
)

_PAY_TOKEN_URL_RE = re.compile(r"/pay/[A-Za-z0-9_-]+")


class NudgeError(ValueError):
    """Domain error carrying an HTTP status code for nudge endpoints."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


@dataclass(frozen=True)
class ProviderResult:
    """Result returned by a mock nudge delivery provider."""

    provider_name: str
    channel: ContactChannel
    status: ContactStatus
    external_ref: str
    is_mock: bool = True


class NudgeProvider(ABC):
    """Common interface for digital nudge channels (all implementations here are MOCK)."""

    @property
    @abstractmethod
    def channel(self) -> ContactChannel:
        """Channel served by this provider."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Human-readable provider identifier clearly labelled MOCK."""

    @abstractmethod
    def send(
        self,
        db: Session,
        *,
        case_id: int,
        message: str,
        sent_at: datetime,
        language: str | None = None,
    ) -> tuple[ContactAttempt, ProviderResult]:
        """Deliver a message (MOCK: persists ContactAttempt and writes a PII-free log line)."""


class _BaseMockProvider(NudgeProvider):
    """Shared MOCK provider that records contact_attempts and logs without personal data."""

    def __init__(self, channel: ContactChannel) -> None:
        self._channel = channel

    @property
    def channel(self) -> ContactChannel:
        return self._channel

    @property
    def provider_name(self) -> str:
        return f"MOCK_{self._channel.value}_PROVIDER"

    def send(
        self,
        db: Session,
        *,
        case_id: int,
        message: str,
        sent_at: datetime,
        language: str | None = None,
    ) -> tuple[ContactAttempt, ProviderResult]:
        attempt = ContactAttempt(
            case_id=case_id,
            channel=self._channel,
            status=ContactStatus.SENT,
            message=message,
            language=language,
            sent_at=sent_at,
        )
        db.add(attempt)
        db.flush()
        ref = f"MOCK-{self._channel.value}-{secrets.token_hex(4).upper()}"
        logger.info(
            "[MOCK][%s] provider=%s case_id=%s attempt_id=%s ref=%s status=SENT",
            self._channel.value,
            self.provider_name,
            case_id,
            attempt.id,
            ref,
        )
        return (
            attempt,
            ProviderResult(
                provider_name=self.provider_name,
                channel=self._channel,
                status=ContactStatus.SENT,
                external_ref=ref,
                is_mock=True,
            ),
        )


class MockWhatsAppProvider(_BaseMockProvider):
    """MOCK WhatsApp nudge provider (does not contact any external gateway)."""

    def __init__(self) -> None:
        super().__init__(ContactChannel.WHATSAPP)


class MockSmsProvider(_BaseMockProvider):
    """MOCK SMS nudge provider (does not contact any external gateway)."""

    def __init__(self) -> None:
        super().__init__(ContactChannel.SMS)


class MockEmailProvider(_BaseMockProvider):
    """MOCK Email nudge provider (does not send real emails)."""

    def __init__(self) -> None:
        super().__init__(ContactChannel.EMAIL)


MOCK_PROVIDERS: dict[ContactChannel, NudgeProvider] = {
    ContactChannel.WHATSAPP: MockWhatsAppProvider(),
    ContactChannel.SMS: MockSmsProvider(),
    ContactChannel.EMAIL: MockEmailProvider(),
}


def _get_config(session: Session, key: str, default: str) -> str:
    row = session.query(ConfigSetting.value).filter(ConfigSetting.key == key).first()
    if row is None or not str(row[0]).strip():
        return default
    return str(row[0]).strip()


def _parse_clock_time(raw: str, fallback: str) -> time:
    text = (raw or fallback).strip()
    if ":" in text:
        parts = text.split(":", 1)
        try:
            hour = int(parts[0].strip())
            minute = int(parts[1].strip())
            if 0 <= hour <= 23 and 0 <= minute <= 59:
                return time(hour=hour, minute=minute)
        except ValueError:
            pass
    else:
        try:
            hour = int(text)
            if 0 <= hour <= 23:
                return time(hour=hour, minute=0)
        except ValueError:
            pass
    fh, fm = fallback.split(":", 1)
    return time(hour=int(fh), minute=int(fm))


def _load_timezone(tz_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        return ZoneInfo(DEFAULT_TIMEZONE)


def get_nudge_rules(session: Session) -> dict[str, Any]:
    """Read quiet hours, timezone, weekly cap, channel order, and link TTL from config_settings."""
    tz_name = _get_config(session, "timezone", DEFAULT_TIMEZONE)
    tz = _load_timezone(tz_name)
    start_raw = _get_config(session, "quiet_hours_start", DEFAULT_QUIET_HOURS_START)
    end_raw = _get_config(session, "quiet_hours_end", DEFAULT_QUIET_HOURS_END)

    cap_raw = _get_config(session, "max_contacts_per_week", str(DEFAULT_MAX_CONTACTS_PER_WEEK))
    try:
        max_contacts = max(1, int(cap_raw))
    except ValueError:
        max_contacts = DEFAULT_MAX_CONTACTS_PER_WEEK

    ttl_raw = _get_config(session, "payment_link_ttl_hours", str(DEFAULT_PAYMENT_LINK_TTL_HOURS))
    try:
        link_ttl_hours = max(1, int(ttl_raw))
    except ValueError:
        link_ttl_hours = DEFAULT_PAYMENT_LINK_TTL_HOURS

    order_raw = _get_config(session, "nudge_channels_order", DEFAULT_NUDGE_CHANNELS_ORDER)
    channels: list[ContactChannel] = []
    for token in order_raw.split(","):
        candidate = token.strip().upper()
        try:
            channel = ContactChannel(candidate)
        except ValueError:
            continue
        if channel in DIGITAL_NUDGE_CHANNELS and channel not in channels:
            channels.append(channel)
    if not channels:
        channels = list(DIGITAL_NUDGE_CHANNELS)

    return {
        "quiet_hours_start": _parse_clock_time(start_raw, DEFAULT_QUIET_HOURS_START),
        "quiet_hours_end": _parse_clock_time(end_raw, DEFAULT_QUIET_HOURS_END),
        "quiet_hours_start_str": start_raw,
        "quiet_hours_end_str": end_raw,
        "timezone_name": tz.key,
        "tz": tz,
        "max_contacts_per_week": max_contacts,
        "channels_order": channels,
        "payment_link_ttl_hours": link_ttl_hours,
    }


def is_quiet_hours(eval_utc: datetime, *, start: time, end: time, tz: ZoneInfo) -> tuple[bool, datetime]:
    """Evaluate whether eval_utc falls inside quiet hours in the configured timezone."""
    aware_utc = eval_utc if eval_utc.tzinfo is not None else eval_utc.replace(tzinfo=timezone.utc)
    local_dt = aware_utc.astimezone(tz)
    local_time = local_dt.time()

    if start == end:
        return False, local_dt
    if start > end:
        # Overnight window such as 20:00 -> 08:00.
        return (local_time >= start or local_time < end), local_dt
    return (start <= local_time < end), local_dt


def resolve_eval_time(
    *,
    at: datetime | None,
    settings: Settings,
    tz: ZoneInfo,
) -> datetime:
    """Resolve evaluation timestamp in UTC, allowing `at` override ONLY outside production."""
    if at is None:
        return utc_now()
    if settings.is_production:
        raise NudgeError(403, "Timestamp override 'at' is disabled in production.")
    if at.tzinfo is None:
        return at.replace(tzinfo=tz).astimezone(timezone.utc)
    return at.astimezone(timezone.utc)


def compute_amount_due(session: Session, case: Case) -> Decimal:
    """Return remaining overdue amount after subtracting all CONFIRMED payments."""
    confirmed_sum = (
        session.query(func.coalesce(func.sum(Payment.amount), 0))
        .filter(
            Payment.case_id == case.id,
            Payment.status == PaymentStatus.CONFIRMED,
        )
        .scalar()
    )
    overdue = Decimal(str(case.account.overdue_amount)).quantize(Decimal("0.01"))
    paid = Decimal(str(confirmed_sum or 0)).quantize(Decimal("0.01"))
    remaining = overdue - paid
    return max(Decimal("0.00"), remaining).quantize(Decimal("0.01"))


def _select_channel(
    requested: ContactChannel | None,
    rules: dict[str, Any],
    *,
    has_email: bool,
) -> tuple[ContactChannel | None, str | None]:
    if requested is not None:
        if requested not in DIGITAL_NUDGE_CHANNELS:
            raise NudgeError(
                400,
                f"Channel '{requested.value}' is not supported for digital nudges. Use WHATSAPP, SMS, or EMAIL.",
            )
        if requested == ContactChannel.EMAIL and not has_email:
            return None, "Borrower has no email address for EMAIL nudge."
        return requested, None

    for ch in rules["channels_order"]:
        if ch == ContactChannel.EMAIL and not has_email:
            continue
        return ch, None
    return None, "No eligible digital channel available for this borrower."


def _create_one_time_payment_link(
    session: Session,
    *,
    case_id: int,
    created_at: datetime,
    ttl_hours: int,
    actor: User,
    public_app_url: str,
) -> tuple[PaymentLink, str]:
    token = secrets.token_urlsafe(32)
    expires_at = created_at + timedelta(hours=ttl_hours)
    link = PaymentLink(
        case_id=case_id,
        token=token,
        expires_at=expires_at,
        used_at=None,
    )
    session.add(link)
    session.flush()

    log_action(
        session,
        action="PAYMENT_LINK_CREATED",
        entity_type="payment_link",
        entity_id=str(link.id),
        actor_id=actor.id,
        actor_role=actor.role.value,
        details={
            "case_id": case_id,
            "payment_link_id": link.id,
            "ttl_hours": ttl_hours,
            "expires_at": expires_at.isoformat(),
        },
    )
    url = f"{public_app_url.rstrip('/')}/pay/{token}"
    return link, url


def _audit_nudge_blocked(
    session: Session,
    *,
    case_id: int,
    actor: User,
    reason_code: str,
    channel: ContactChannel | None = None,
    attempt_id: int | None = None,
    extra: dict[str, Any] | None = None,
) -> None:
    details: dict[str, Any] = {"reason": reason_code, "is_mock": True}
    if channel is not None:
        details["channel"] = channel.value
    if attempt_id is not None:
        details["attempt_id"] = attempt_id
    if extra:
        details.update(extra)
    log_action(
        session,
        action="NUDGE_BLOCKED",
        entity_type="case",
        entity_id=str(case_id),
        actor_id=actor.id,
        actor_role=actor.role.value,
        details=details,
    )


def send_nudge_for_case(
    session: Session,
    *,
    case: Case,
    actor: User,
    settings: Settings,
    channel: ContactChannel | None = None,
    at: datetime | None = None,
    rules: dict[str, Any] | None = None,
    commit: bool = True,
) -> dict[str, Any]:
    """Evaluate compliance rules and send (MOCK) or block/skip a digital nudge for one case."""
    active_rules = rules or get_nudge_rules(session)
    eval_utc = resolve_eval_time(at=at, settings=settings, tz=active_rules["tz"])
    borrower = case.account.borrower
    has_phone = bool((borrower.phone or "").strip())
    has_email = bool((borrower.email or "").strip())

    # Validate explicit channel early so bad channel inputs always return HTTP 400.
    chosen_channel, channel_skip_reason = _select_channel(
        channel,
        active_rules,
        has_email=has_email,
    )

    # (3) Skip PAID/CLOSED/DISPUTED cases or borrowers with no phone number.
    if case.status in (CaseStatus.PAID, CaseStatus.CLOSED):
        reason = f"Skipped: case is already {case.status.value}."
        _audit_nudge_blocked(
            session,
            case_id=case.id,
            actor=actor,
            reason_code=f"case_{case.status.value.lower()}",
            channel=chosen_channel,
        )
        if commit:
            session.commit()
        return {
            "case_id": case.id,
            "attempt_id": None,
            "channel": chosen_channel,
            "status": "SKIPPED",
            "reason": reason,
            "sent_at": eval_utc,
            "is_mock": True,
            "amount_due": compute_amount_due(session, case),
            "payment_link": None,
        }

    if borrower.do_not_contact:
        skip_channel = chosen_channel or active_rules["channels_order"][0]
        reason = "DO_NOT_CONTACT: Skipped digital reminder because the borrower opted out."
        attempt = ContactAttempt(
            case_id=case.id,
            channel=skip_channel,
            status=ContactStatus.SKIPPED,
            message=reason,
            sent_at=eval_utc,
        )
        session.add(attempt)
        session.flush()
        _audit_nudge_blocked(
            session,
            case_id=case.id,
            actor=actor,
            reason_code="DO_NOT_CONTACT",
            channel=skip_channel,
            attempt_id=attempt.id,
        )
        if commit:
            session.commit()
        return {
            "case_id": case.id,
            "attempt_id": attempt.id,
            "channel": skip_channel,
            "status": "SKIPPED",
            "reason": reason,
            "sent_at": eval_utc,
            "is_mock": True,
            "amount_due": compute_amount_due(session, case),
            "payment_link": None,
        }

    if case.status == CaseStatus.DISPUTED:
        skip_channel = chosen_channel or active_rules["channels_order"][0]
        reason = "Skipped: case is under active dispute; nudges are paused until resolved."
        attempt = ContactAttempt(
            case_id=case.id,
            channel=skip_channel,
            status=ContactStatus.SKIPPED,
            message=reason,
            sent_at=eval_utc,
        )
        session.add(attempt)
        session.flush()
        _audit_nudge_blocked(
            session,
            case_id=case.id,
            actor=actor,
            reason_code="case_disputed",
            channel=skip_channel,
            attempt_id=attempt.id,
        )
        if commit:
            session.commit()
        return {
            "case_id": case.id,
            "attempt_id": attempt.id,
            "channel": skip_channel,
            "status": "SKIPPED",
            "reason": reason,
            "sent_at": eval_utc,
            "is_mock": True,
            "amount_due": compute_amount_due(session, case),
            "payment_link": None,
        }

    # OPEN promise guard: pause nudges before the promised date except the day-before reminder.
    open_promise = (
        session.query(Promise)
        .filter(Promise.case_id == case.id, Promise.status == PromiseStatus.OPEN)
        .order_by(Promise.id.desc())
        .first()
    )
    promise_reminder_for: Promise | None = None
    if open_promise is not None:
        local_today = eval_utc.astimezone(active_rules["tz"]).date()
        days_until = (open_promise.promised_date - local_today).days
        if days_until > 1:
            skip_channel = chosen_channel or active_rules["channels_order"][0]
            reminder_day = open_promise.promised_date - timedelta(days=1)
            reason = (
                f"Skipped: open promise due {open_promise.promised_date.isoformat()}; "
                f"reminder nudge opens on {reminder_day.isoformat()}."
            )
            attempt = ContactAttempt(
                case_id=case.id,
                channel=skip_channel,
                status=ContactStatus.SKIPPED,
                message=reason,
                sent_at=eval_utc,
            )
            session.add(attempt)
            session.flush()
            _audit_nudge_blocked(
                session,
                case_id=case.id,
                actor=actor,
                reason_code="open_promise_before_due_date",
                channel=skip_channel,
                attempt_id=attempt.id,
                extra={
                    "promise_id": open_promise.id,
                    "promised_date": open_promise.promised_date.isoformat(),
                },
            )
            if commit:
                session.commit()
            return {
                "case_id": case.id,
                "attempt_id": attempt.id,
                "channel": skip_channel,
                "status": "SKIPPED",
                "reason": reason,
                "sent_at": eval_utc,
                "is_mock": True,
                "amount_due": compute_amount_due(session, case),
                "payment_link": None,
            }
        if days_until == 1:
            promise_reminder_for = open_promise

    if not has_phone:
        reason = "Skipped: borrower has no phone number."
        _audit_nudge_blocked(
            session,
            case_id=case.id,
            actor=actor,
            reason_code="missing_phone",
            channel=chosen_channel,
        )
        if commit:
            session.commit()
        return {
            "case_id": case.id,
            "attempt_id": None,
            "channel": chosen_channel,
            "status": "SKIPPED",
            "reason": reason,
            "sent_at": eval_utc,
            "is_mock": True,
            "amount_due": compute_amount_due(session, case),
            "payment_link": None,
        }

    amount_due = compute_amount_due(session, case)
    if amount_due <= Decimal("0.00"):
        reason = "Skipped: no remaining amount due."
        _audit_nudge_blocked(
            session,
            case_id=case.id,
            actor=actor,
            reason_code="nothing_due",
            channel=chosen_channel,
        )
        if commit:
            session.commit()
        return {
            "case_id": case.id,
            "attempt_id": None,
            "channel": chosen_channel,
            "status": "SKIPPED",
            "reason": reason,
            "sent_at": eval_utc,
            "is_mock": True,
            "amount_due": amount_due,
            "payment_link": None,
        }

    if chosen_channel is None:
        reason = f"Skipped: {channel_skip_reason}"
        _audit_nudge_blocked(
            session,
            case_id=case.id,
            actor=actor,
            reason_code="channel_unavailable",
        )
        if commit:
            session.commit()
        return {
            "case_id": case.id,
            "attempt_id": None,
            "channel": None,
            "status": "SKIPPED",
            "reason": reason,
            "sent_at": eval_utc,
            "is_mock": True,
            "amount_due": amount_due,
            "payment_link": None,
        }

    # (1) Quiet hours evaluated in configured timezone (not server timezone).
    quiet, local_dt = is_quiet_hours(
        eval_utc,
        start=active_rules["quiet_hours_start"],
        end=active_rules["quiet_hours_end"],
        tz=active_rules["tz"],
    )
    if quiet:
        reason = (
            f"Blocked: quiet hours ({active_rules['quiet_hours_start_str']}-"
            f"{active_rules['quiet_hours_end_str']} {active_rules['timezone_name']}); "
            f"local time was {local_dt.strftime('%H:%M')}."
        )
        attempt = ContactAttempt(
            case_id=case.id,
            channel=chosen_channel,
            status=ContactStatus.BLOCKED_QUIET_HOURS,
            message=reason,
            sent_at=eval_utc,
        )
        session.add(attempt)
        session.flush()
        logger.info(
            "[MOCK][%s] case_id=%s attempt_id=%s status=BLOCKED_QUIET_HOURS local=%s",
            chosen_channel.value,
            case.id,
            attempt.id,
            local_dt.strftime("%H:%M"),
        )
        _audit_nudge_blocked(
            session,
            case_id=case.id,
            actor=actor,
            reason_code="quiet_hours",
            channel=chosen_channel,
            attempt_id=attempt.id,
            extra={
                "timezone": active_rules["timezone_name"],
                "local_time": local_dt.strftime("%H:%M"),
            },
        )
        if commit:
            session.commit()
        return {
            "case_id": case.id,
            "attempt_id": attempt.id,
            "channel": chosen_channel,
            "status": ContactStatus.BLOCKED_QUIET_HOURS.value,
            "reason": reason,
            "sent_at": eval_utc,
            "is_mock": True,
            "amount_due": amount_due,
            "payment_link": None,
        }

    # (2) Frequency cap: SENT attempts in the trailing 7 days >= cap.
    window_start = eval_utc - timedelta(days=7)
    sent_count = (
        session.query(func.count(ContactAttempt.id))
        .filter(
            ContactAttempt.case_id == case.id,
            ContactAttempt.status == ContactStatus.SENT,
            ContactAttempt.sent_at >= window_start,
        )
        .scalar()
    )
    max_per_week = int(active_rules["max_contacts_per_week"])
    if int(sent_count or 0) >= max_per_week:
        reason = (
            f"Blocked: frequency cap reached ({int(sent_count or 0)}/{max_per_week} "
            "sent attempts in the last 7 days)."
        )
        attempt = ContactAttempt(
            case_id=case.id,
            channel=chosen_channel,
            status=ContactStatus.BLOCKED_FREQUENCY_CAP,
            message=reason,
            sent_at=eval_utc,
        )
        session.add(attempt)
        session.flush()
        logger.info(
            "[MOCK][%s] case_id=%s attempt_id=%s status=BLOCKED_FREQUENCY_CAP count=%s cap=%s",
            chosen_channel.value,
            case.id,
            attempt.id,
            sent_count,
            max_per_week,
        )
        _audit_nudge_blocked(
            session,
            case_id=case.id,
            actor=actor,
            reason_code="frequency_cap",
            channel=chosen_channel,
            attempt_id=attempt.id,
            extra={
                "sent_last_7d": int(sent_count or 0),
                "max_contacts_per_week": max_per_week,
            },
        )
        if commit:
            session.commit()
        return {
            "case_id": case.id,
            "attempt_id": attempt.id,
            "channel": chosen_channel,
            "status": ContactStatus.BLOCKED_FREQUENCY_CAP.value,
            "reason": reason,
            "sent_at": eval_utc,
            "is_mock": True,
            "amount_due": amount_due,
            "payment_link": None,
        }

    # Allowed -> create one-time payment link, render fair-practice message, send via MOCK provider.
    link, link_url = _create_one_time_payment_link(
        session,
        case_id=case.id,
        created_at=eval_utc,
        ttl_hours=int(active_rules["payment_link_ttl_hours"]),
        actor=actor,
        public_app_url=settings.public_app_url,
    )
    resolved_lang = resolve_template_language(borrower.preferred_language)
    if promise_reminder_for is not None:
        message = render_promise_reminder_message(
            channel=chosen_channel,
            borrower_name=borrower.full_name,
            promised_amount=Decimal(str(promise_reminder_for.promised_amount)),
            promised_date=promise_reminder_for.promised_date.isoformat(),
            payment_link=link_url,
            language=resolved_lang,
        )
        nudge_kind = "promise_reminder"
    else:
        message = render_nudge_message(
            channel=chosen_channel,
            borrower_name=borrower.full_name,
            amount_due=amount_due,
            payment_link=link_url,
            language=resolved_lang,
        )
        nudge_kind = "payment_reminder"
    provider = MOCK_PROVIDERS[chosen_channel]
    attempt, result = provider.send(
        session,
        case_id=case.id,
        message=message,
        sent_at=eval_utc,
        language=resolved_lang,
    )

    audit_details: dict[str, Any] = {
        "attempt_id": attempt.id,
        "channel": chosen_channel.value,
        "language": resolved_lang,
        "payment_link_id": link.id,
        "provider": result.provider_name,
        "is_mock": True,
        "amount_due": str(amount_due),
        "nudge_kind": nudge_kind,
    }
    if promise_reminder_for is not None:
        audit_details["promise_id"] = promise_reminder_for.id
        audit_details["promised_date"] = promise_reminder_for.promised_date.isoformat()

    log_action(
        session,
        action="NUDGE_SENT",
        entity_type="case",
        entity_id=str(case.id),
        actor_id=actor.id,
        actor_role=actor.role.value,
        details=audit_details,
    )
    if commit:
        session.commit()

    return {
        "case_id": case.id,
        "attempt_id": attempt.id,
        "channel": chosen_channel,
        "status": ContactStatus.SENT.value,
        "reason": f"Sent via {result.provider_name} (MOCK).",
        "sent_at": eval_utc,
        "language": resolved_lang,
        "is_mock": True,
        "amount_due": amount_due,
        "payment_link": {
            "id": link.id,
            "token": link.token,
            "url": link_url,
            "expires_at": link.expires_at,
        },
    }


def run_digital_nudges(
    session: Session,
    *,
    actor: User,
    settings: Settings,
    channel: ContactChannel | None = None,
    at: datetime | None = None,
) -> dict[str, Any]:
    """Run mock nudges for every visible DIGITAL case that is open and due."""
    rules = get_nudge_rules(session)
    # Fail fast on production override before querying or looping.
    resolve_eval_time(at=at, settings=settings, tz=rules["tz"])
    if channel is not None and channel not in DIGITAL_NUDGE_CHANNELS:
        raise NudgeError(
            400,
            f"Channel '{channel.value}' is not supported for digital nudges. Use WHATSAPP, SMS, or EMAIL.",
        )

    query = (
        session.query(Case)
        .join(LoanAccount, Case.account_id == LoanAccount.id)
        .options(joinedload(Case.account).joinedload(LoanAccount.borrower))
        .filter(
            Case.channel == CaseChannel.DIGITAL,
            Case.status.notin_((CaseStatus.PAID, CaseStatus.CLOSED)),
        )
        .order_by(Case.risk_score.desc().nulls_last(), Case.id.asc())
    )
    if actor.role != UserRole.EXECUTIVE:
        visible_ids = get_visible_user_ids(session, actor)
        query = query.filter(
            or_(
                Case.assigned_agent_id.in_(visible_ids),
                Case.assigned_agent_id.is_(None),
            )
        )

    cases = query.all()
    results: list[dict[str, Any]] = []
    sent = 0
    blocked_quiet = 0
    blocked_cap = 0
    skipped = 0

    for case in cases:
        outcome = send_nudge_for_case(
            session,
            case=case,
            actor=actor,
            settings=settings,
            channel=channel,
            at=at,
            rules=rules,
            commit=False,
        )
        results.append(outcome)
        status_value = outcome["status"]
        if status_value == ContactStatus.SENT.value:
            sent += 1
        elif status_value == ContactStatus.BLOCKED_QUIET_HOURS.value:
            blocked_quiet += 1
        elif status_value == ContactStatus.BLOCKED_FREQUENCY_CAP.value:
            blocked_cap += 1
        else:
            skipped += 1

    session.commit()
    return {
        "evaluated": len(cases),
        "sent": sent,
        "blocked_quiet_hours": blocked_quiet,
        "blocked_frequency_cap": blocked_cap,
        "skipped": skipped,
        "results": results,
    }


def _describe_contact_attempt(attempt: ContactAttempt) -> str:
    msg = (attempt.message or "").strip()
    if attempt.status == ContactStatus.BLOCKED_QUIET_HOURS:
        return msg or "Blocked: quiet hours."
    if attempt.status == ContactStatus.BLOCKED_FREQUENCY_CAP:
        return msg or "Blocked: frequency cap."
    if attempt.status == ContactStatus.SKIPPED:
        return msg or "Skipped."
    if attempt.status == ContactStatus.FAILED:
        return msg or "Delivery failed (MOCK)."
    if attempt.channel == ContactChannel.CALL:
        return msg.split("\n", 1)[0] or "Call logged."
    if msg.startswith("[MOCK RECEIPT]"):
        return f"Receipt sent via {attempt.channel.value} (MOCK)."
    if msg.startswith("[MOCK"):
        return f"Payment reminder sent via {attempt.channel.value} (MOCK)."
    return f"Contact attempt ({attempt.channel.value}): {attempt.status.value}."


def list_contact_attempts(
    session: Session,
    *,
    case_id: int,
    viewer_role: UserRole,
) -> list[dict[str, Any]]:
    """Return contact attempt history newest-first, redacting payment tokens for AGENT."""
    rows = (
        session.query(ContactAttempt)
        .filter(ContactAttempt.case_id == case_id)
        .order_by(ContactAttempt.sent_at.desc(), ContactAttempt.id.desc())
        .all()
    )
    is_agent = viewer_role == UserRole.AGENT
    items: list[dict[str, Any]] = []
    for row in rows:
        message = row.message
        if is_agent and message:
            message = _PAY_TOKEN_URL_RE.sub("/pay/[REDACTED]", message)
        items.append(
            {
                "id": row.id,
                "case_id": row.case_id,
                "channel": row.channel,
                "status": row.status,
                "reason": _describe_contact_attempt(row),
                "message": message,
                "language": row.language,
                "sent_at": row.sent_at,
                "is_mock": row.channel in DIGITAL_NUDGE_CHANNELS,
            }
        )
    return items
