"""Enumerations shared by RecoverIQ database models."""

from __future__ import annotations

import enum


class UserRole(str, enum.Enum):
    """System roles requiring authentication (borrowers do not log in)."""

    AGENT = "AGENT"
    L2_MANAGER = "L2_MANAGER"
    L1_MANAGER = "L1_MANAGER"
    EXECUTIVE = "EXECUTIVE"


class CaseStatus(str, enum.Enum):
    """Lifecycle states for a debt-collection case."""

    NEW = "NEW"
    ASSIGNED = "ASSIGNED"
    IN_PROGRESS = "IN_PROGRESS"
    PROMISE_MADE = "PROMISE_MADE"
    DISPUTED = "DISPUTED"
    PAID = "PAID"
    CLOSED = "CLOSED"


class CaseChannel(str, enum.Enum):
    """Primary recovery route assigned to a case."""

    FIELD = "FIELD"
    DIGITAL = "DIGITAL"


class ContactChannel(str, enum.Enum):
    """Communication channel used for a borrower contact attempt."""

    SMS = "SMS"
    WHATSAPP = "WHATSAPP"
    EMAIL = "EMAIL"
    CALL = "CALL"
    VISIT = "VISIT"


class ContactStatus(str, enum.Enum):
    """Delivery or compliance-guard outcome for a contact attempt."""

    SENT = "SENT"
    BLOCKED_QUIET_HOURS = "BLOCKED_QUIET_HOURS"
    BLOCKED_FREQUENCY_CAP = "BLOCKED_FREQUENCY_CAP"
    SKIPPED = "SKIPPED"
    FAILED = "FAILED"


class PaymentMode(str, enum.Enum):
    """How a mock payment was collected."""

    LINK = "LINK"
    ON_SPOT = "ON_SPOT"


class PaymentStatus(str, enum.Enum):
    """Confirmation status returned by the payment gateway."""

    INITIATED = "INITIATED"
    CONFIRMED = "CONFIRMED"
    FAILED = "FAILED"


class PromiseStatus(str, enum.Enum):
    """Tracking status for a borrower promise-to-pay."""

    OPEN = "OPEN"
    KEPT = "KEPT"
    BROKEN = "BROKEN"
    CANCELLED = "CANCELLED"


class DisputeReasonCode(str, enum.Enum):
    """Fixed reason codes allowed when an agent raises a borrower dispute."""

    ALREADY_PAID = "ALREADY_PAID"
    WRONG_AMOUNT = "WRONG_AMOUNT"
    NOT_THE_BORROWER = "NOT_THE_BORROWER"
    HARDSHIP = "HARDSHIP"
    OTHER = "OTHER"


class DisputeOutcome(str, enum.Enum):
    """Manager resolution outcomes for a dispute (never PAID or CLOSED)."""

    CONTINUE_COLLECTION = "CONTINUE_COLLECTION"
    ADJUSTMENT_REQUIRED = "ADJUSTMENT_REQUIRED"
    WITHDRAWN = "WITHDRAWN"


class EscalationAction(str, enum.Enum):
    """Manager next-action decisions when acknowledging a broken-promise escalation."""

    REASSIGN = "REASSIGN"
    RE_VISIT = "RE-VISIT"
    DIGITAL_FOLLOWUP = "DIGITAL_FOLLOWUP"
    LEGAL_REVIEW = "LEGAL_REVIEW"


class DisputeStatus(str, enum.Enum):
    """Tracking status for a borrower dispute."""

    OPEN = "OPEN"
    IN_REVIEW = "IN_REVIEW"
    RESOLVED = "RESOLVED"
    REJECTED = "REJECTED"


class NoteSource(str, enum.Enum):
    """Input source for a borrower interaction note."""

    TYPED = "TYPED"
    VOICE = "VOICE"


class NoteSentiment(str, enum.Enum):
    """Sentiment classification attached to a borrower note."""

    POSITIVE = "POSITIVE"
    NEUTRAL = "NEUTRAL"
    NEGATIVE = "NEGATIVE"


class NoteReasonCode(str, enum.Enum):
    """Optional structured reason code captured with a borrower note."""

    JOB_LOSS = "JOB_LOSS"
    MEDICAL = "MEDICAL"
    BUSINESS_SLOWDOWN = "BUSINESS_SLOWDOWN"
    DISPUTE = "DISPUTE"
    FORGOT = "FORGOT"
    TRAVEL = "TRAVEL"
    OTHER = "OTHER"


ALLOWED_NOTE_LANGUAGES: tuple[str, ...] = (
    "en",
    "hi",
    "mr",
    "bn",
    "gu",
    "kn",
    "ml",
    "or",
    "pa",
    "ta",
    "te",
    "ur",
)


class SuggestionStatus(str, enum.Enum):
    """Review status for a rule-weight tuning suggestion."""

    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class CaseOutcome(str, enum.Enum):
    """Confirmed case outcome buckets used by the learning loop."""

    PAID_IN_FULL = "PAID_IN_FULL"
    PARTIAL_PAID = "PARTIAL_PAID"
    PROMISE_KEPT = "PROMISE_KEPT"
    PROMISE_BROKEN = "PROMISE_BROKEN"
    NO_CONTACT = "NO_CONTACT"
    DISPUTED = "DISPUTED"
    STILL_OPEN = "STILL_OPEN"
