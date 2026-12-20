export function formatInr(amount) {
  const num = Number(amount);
  if (!Number.isFinite(num)) return 'Rs 0';
  const hasPaise = Math.abs(num % 1) > 0.001;
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    minimumFractionDigits: hasPaise ? 2 : 0,
    maximumFractionDigits: hasPaise ? 2 : 0,
  }).format(num);
}

export function formatDateTime(value) {
  if (!value) return '';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '';
  return new Intl.DateTimeFormat('en-IN', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: true,
  }).format(date);
}

const ROLE_LABELS = {
  AGENT: 'Field agent',
  L2_MANAGER: 'L2 manager',
  L1_MANAGER: 'L1 manager',
  EXECUTIVE: 'Executive',
};

export function formatRole(role) {
  return ROLE_LABELS[role] || role || 'Unknown role';
}

const STATUS_LABELS = {
  NEW: 'New',
  ASSIGNED: 'Assigned',
  IN_PROGRESS: 'In progress',
  PROMISE_MADE: 'Promise made',
  DISPUTED: 'Disputed',
  PAID: 'Paid',
  CLOSED: 'Closed',
};

export function formatStatus(status) {
  return STATUS_LABELS[status] || status || 'Unknown';
}

export function formatCoords(lat, lon) {
  if (typeof lat !== 'number' || typeof lon !== 'number') return '';
  return `${lat.toFixed(5)}, ${lon.toFixed(5)}`;
}

export function getHomePathForRole(role) {
  return role === 'AGENT' ? '/agent' : '/overview';
}

export function formatPercent(value) {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) {
    return 'No data';
  }
  return `${Number(value).toFixed(1)}%`;
}

export function formatRatioPercent(ratio) {
  const num = Number(ratio);
  if (!Number.isFinite(num) || num <= 0) return '0.0%';
  return `${(num * 100).toFixed(1)}%`;
}

const CASE_CHANNEL_LABELS = {
  FIELD: 'Field',
  DIGITAL: 'Digital',
};

export function formatCaseChannel(channel) {
  return CASE_CHANNEL_LABELS[channel] || 'Unrouted';
}

const UNASSIGNED_REASON_LABELS = {
  NO_AGENT_FOR_PIN: 'No agent for pin',
  AGENTS_AT_CAPACITY: 'Agents at capacity',
  READY_FOR_ALLOCATION: 'Ready to allocate',
};

export function formatUnassignedReason(reason) {
  return UNASSIGNED_REASON_LABELS[reason] || reason || 'Unassigned';
}

export const ESCALATION_ACTION_OPTIONS = [
  { value: 'REASSIGN', label: 'Reassign case' },
  { value: 'RE-VISIT', label: 'Re-visit borrower' },
  { value: 'DIGITAL_FOLLOWUP', label: 'Digital follow-up' },
  { value: 'LEGAL_REVIEW', label: 'Legal review' },
];

export const DISPUTE_OUTCOME_OPTIONS = [
  { value: 'CONTINUE_COLLECTION', label: 'Continue collection' },
  { value: 'ADJUSTMENT_REQUIRED', label: 'Adjustment required' },
  { value: 'WITHDRAWN', label: 'Withdrawn' },
];

export function formatDurationSeconds(seconds) {
  const safe = Math.max(0, Math.floor(Number(seconds) || 0));
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${mins}:${String(secs).padStart(2, '0')}`;
}

const CHANNEL_LABELS = {
  WHATSAPP: 'WhatsApp',
  SMS: 'SMS',
  EMAIL: 'Email',
  CALL: 'Call',
  VISIT: 'Visit',
};

export function formatChannel(channel) {
  return CHANNEL_LABELS[channel] || channel || 'Unknown';
}

const ATTEMPT_STATUS_LABELS = {
  SENT: 'Sent',
  BLOCKED_QUIET_HOURS: 'Blocked: quiet hours',
  BLOCKED_FREQUENCY_CAP: 'Blocked: frequency cap',
  SKIPPED: 'Skipped',
  FAILED: 'Failed',
};

export function formatAttemptStatus(status) {
  return ATTEMPT_STATUS_LABELS[status] || status || 'Unknown';
}

const PROMISE_STATUS_LABELS = {
  OPEN: 'Open',
  KEPT: 'Kept',
  BROKEN: 'Broken',
  CANCELLED: 'Cancelled',
};

export function formatPromiseStatus(status) {
  return PROMISE_STATUS_LABELS[status] || status || 'Unknown';
}

const DISPUTE_STATUS_LABELS = {
  OPEN: 'Open',
  IN_REVIEW: 'In review',
  RESOLVED: 'Resolved',
  REJECTED: 'Rejected',
};

export function formatDisputeStatus(status) {
  return DISPUTE_STATUS_LABELS[status] || status || 'Unknown';
}

export const DISPUTE_REASON_OPTIONS = [
  { value: 'ALREADY_PAID', label: 'Already paid' },
  { value: 'WRONG_AMOUNT', label: 'Wrong amount' },
  { value: 'NOT_THE_BORROWER', label: 'Not the borrower' },
  { value: 'HARDSHIP', label: 'Hardship' },
  { value: 'OTHER', label: 'Other' },
];

const DISPUTE_REASON_LABELS = Object.fromEntries(
  DISPUTE_REASON_OPTIONS.map((opt) => [opt.value, opt.label]),
);

export function formatDisputeReason(code) {
  return DISPUTE_REASON_LABELS[code] || code || 'Other';
}

const DISPUTE_OUTCOME_LABELS = {
  CONTINUE_COLLECTION: 'Continue collection',
  ADJUSTMENT_REQUIRED: 'Adjustment required',
  WITHDRAWN: 'Withdrawn',
};

export function formatDisputeOutcome(outcome) {
  return DISPUTE_OUTCOME_LABELS[outcome] || outcome || '';
}

const NEXT_ACTION_LABELS = {
  ESCALATED_TO_MANAGER: 'Escalated to manager',
  REASSIGN: 'Reassign case',
  'RE-VISIT': 'Re-visit borrower',
  DIGITAL_FOLLOWUP: 'Digital follow-up',
  LEGAL_REVIEW: 'Legal review',
};

export function formatNextAction(action) {
  return NEXT_ACTION_LABELS[action] || action || '';
}

export function formatDate(value) {
  if (!value) return '';
  const parts = String(value).split('-');
  if (parts.length === 3) {
    const dt = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
    if (!Number.isNaN(dt.getTime())) {
      return new Intl.DateTimeFormat('en-IN', {
        day: '2-digit',
        month: 'short',
        year: 'numeric',
      }).format(dt);
    }
  }
  return String(value);
}

export function getTodayDateInputValue() {
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Kolkata',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(new Date());
}

const PAYMENT_SUMMARY_LABELS = {
  UNPAID: 'Unpaid',
  PARTIALLY_PAID: 'Partially paid',
  PAID: 'Paid',
};

export function formatPaymentSummary(summary) {
  return PAYMENT_SUMMARY_LABELS[summary] || summary || 'Unpaid';
}

export function generateIdempotencyKey(prefix = 'pay') {
  if (typeof globalThis.crypto?.randomUUID === 'function') {
    return `${prefix}-${globalThis.crypto.randomUUID()}`;
  }
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 12)}`;
}

export function pluralize(count, singular, plural = `${singular}s`) {
  const numeric = Number(count);
  const safeCount = Number.isFinite(numeric) ? numeric : 0;
  return `${safeCount} ${safeCount === 1 ? singular : plural}`;
}

export const NOTE_LANGUAGE_OPTIONS = [
  { value: 'en', label: 'English', speechLang: 'en-IN', nativeLabel: 'English' },
  { value: 'hi', label: 'Hindi', speechLang: 'hi-IN', nativeLabel: 'हिन्दी' },
  { value: 'mr', label: 'Marathi', speechLang: 'mr-IN', nativeLabel: 'मराठी' },
];

const LANGUAGE_LABELS = {
  en: 'English',
  hi: 'Hindi',
  mr: 'Marathi',
  bn: 'Bengali',
  gu: 'Gujarati',
  kn: 'Kannada',
  ml: 'Malayalam',
  or: 'Odia',
  pa: 'Punjabi',
  ta: 'Tamil',
  te: 'Telugu',
  ur: 'Urdu',
};

export function formatLanguage(code) {
  const key = String(code || '').trim().toLowerCase();
  return LANGUAGE_LABELS[key] || (key ? key.toUpperCase() : 'English');
}

export function getSpeechLangCode(code) {
  const key = String(code || 'en').trim().toLowerCase();
  const found = NOTE_LANGUAGE_OPTIONS.find((opt) => opt.value === key);
  return found ? found.speechLang : 'en-IN';
}

export const NOTE_REASON_OPTIONS = [
  { value: 'JOB_LOSS', label: 'Job loss' },
  { value: 'MEDICAL', label: 'Medical' },
  { value: 'BUSINESS_SLOWDOWN', label: 'Business slowdown' },
  { value: 'DISPUTE', label: 'Dispute' },
  { value: 'FORGOT', label: 'Forgot' },
  { value: 'TRAVEL', label: 'Travel' },
  { value: 'OTHER', label: 'Other' },
];

const NOTE_REASON_LABELS = Object.fromEntries(
  NOTE_REASON_OPTIONS.map((opt) => [opt.value, opt.label]),
);

export function formatNoteReason(code) {
  return NOTE_REASON_LABELS[code] || code || '';
}

const SENTIMENT_LABELS = {
  POSITIVE: 'Positive',
  NEUTRAL: 'Neutral',
  NEGATIVE: 'Negative',
  MIXED: 'Mixed',
};

export function formatSentimentLabel(value) {
  const key = String(value || '').toUpperCase();
  return SENTIMENT_LABELS[key] || value || 'Neutral';
}

const OUTCOME_LABELS = {
  PAID_IN_FULL: 'Paid in full',
  PARTIAL_PAID: 'Partial paid',
  PROMISE_KEPT: 'Promise kept',
  PROMISE_BROKEN: 'Promise broken',
  NO_CONTACT: 'No contact',
  DISPUTED: 'Disputed',
  STILL_OPEN: 'Still open',
};

export function formatOutcomeLabel(outcome) {
  const key = String(outcome || '').toUpperCase();
  return OUTCOME_LABELS[key] || outcome || 'Unknown';
}

const SUGGESTION_STATUS_LABELS = {
  PENDING: 'Pending review',
  APPROVED: 'Approved',
  REJECTED: 'Rejected',
};

export function formatSuggestionStatus(status) {
  const key = String(status || '').toUpperCase();
  return SUGGESTION_STATUS_LABELS[key] || status || 'Unknown';
}

const PRIORITY_LABELS = {
  HIGH: 'High priority',
  MEDIUM: 'Medium priority',
  LOW: 'Low priority',
};

export function formatPriorityLabel(priority) {
  const key = String(priority || '').toUpperCase();
  return PRIORITY_LABELS[key] || priority || 'Low priority';
}
