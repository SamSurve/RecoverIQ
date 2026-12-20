import { getActiveLanguage, getLocale, translateCurrent } from '../i18n';

export function formatInr(amount, lang) {
  const num = Number(amount);
  if (!Number.isFinite(num)) return '₹0';
  const hasPaise = Math.abs(num % 1) > 0.001;
  return new Intl.NumberFormat(getLocale(lang || getActiveLanguage()), {
    style: 'currency',
    currency: 'INR',
    numberingSystem: 'latn',
    minimumFractionDigits: hasPaise ? 2 : 0,
    maximumFractionDigits: hasPaise ? 2 : 0,
  }).format(num);
}

export function formatNumber(value, lang, options) {
  const num = Number(value);
  if (!Number.isFinite(num)) return '0';
  return new Intl.NumberFormat(getLocale(lang || getActiveLanguage()), {
    numberingSystem: 'latn',
    ...options,
  }).format(num);
}

export function formatDateTime(value, lang) {
  if (!value) return '';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '';
  return new Intl.DateTimeFormat(getLocale(lang || getActiveLanguage()), {
    numberingSystem: 'latn',
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: true,
  }).format(date);
}

export function formatRole(role) {
  const known = ['AGENT', 'L2_MANAGER', 'L1_MANAGER', 'EXECUTIVE'];
  if (known.includes(role)) return translateCurrent(`status.roles.${role}`);
  return role || translateCurrent('status.roles.UNKNOWN');
}

export function formatStatus(status) {
  const known = ['NEW', 'ASSIGNED', 'IN_PROGRESS', 'PROMISE_MADE', 'DISPUTED', 'PAID', 'CLOSED'];
  if (known.includes(status)) return translateCurrent(`status.case.${status}`);
  return status || translateCurrent('common.unknown');
}

export function formatCoords(lat, lon) {
  if (typeof lat !== 'number' || typeof lon !== 'number') return '';
  return `${lat.toFixed(5)}, ${lon.toFixed(5)}`;
}

export function getHomePathForRole(role) {
  return role === 'AGENT' ? '/agent' : '/overview';
}

export function formatPercent(value, lang) {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) {
    return translateCurrent('common.noData');
  }
  const num = Number(value);
  return `${new Intl.NumberFormat(getLocale(lang || getActiveLanguage()), {
    numberingSystem: 'latn',
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  }).format(num)}%`;
}

export function formatRatioPercent(ratio, lang) {
  const num = Number(ratio);
  const safe = !Number.isFinite(num) || num <= 0 ? 0 : num * 100;
  return `${new Intl.NumberFormat(getLocale(lang || getActiveLanguage()), {
    numberingSystem: 'latn',
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  }).format(safe)}%`;
}

export function formatCaseChannel(channel) {
  if (channel === 'FIELD' || channel === 'DIGITAL') {
    return translateCurrent(`status.caseChannel.${channel}`);
  }
  return translateCurrent('status.caseChannel.UNROUTED');
}

export function formatUnassignedReason(reason) {
  const known = ['NO_AGENT_FOR_PIN', 'AGENTS_AT_CAPACITY', 'READY_FOR_ALLOCATION'];
  if (known.includes(reason)) return translateCurrent(`status.unassignedReason.${reason}`);
  return reason || translateCurrent('status.unassignedReason.DEFAULT');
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

export function formatChannel(channel) {
  const known = ['WHATSAPP', 'SMS', 'EMAIL', 'CALL', 'VISIT'];
  if (known.includes(channel)) return translateCurrent(`status.channel.${channel}`);
  return channel || translateCurrent('common.unknown');
}

export function formatAttemptStatus(status) {
  const known = ['SENT', 'BLOCKED_QUIET_HOURS', 'BLOCKED_FREQUENCY_CAP', 'SKIPPED', 'FAILED'];
  if (known.includes(status)) return translateCurrent(`status.attempt.${status}`);
  return status || translateCurrent('common.unknown');
}

export function formatPromiseStatus(status) {
  const known = ['OPEN', 'KEPT', 'BROKEN', 'CANCELLED'];
  if (known.includes(status)) return translateCurrent(`status.promise.${status}`);
  return status || translateCurrent('common.unknown');
}

export function formatDisputeStatus(status) {
  const known = ['OPEN', 'IN_REVIEW', 'RESOLVED', 'REJECTED'];
  if (known.includes(status)) return translateCurrent(`status.dispute.${status}`);
  return status || translateCurrent('common.unknown');
}

export const DISPUTE_REASON_OPTIONS = [
  { value: 'ALREADY_PAID', label: 'Already paid' },
  { value: 'WRONG_AMOUNT', label: 'Wrong amount' },
  { value: 'NOT_THE_BORROWER', label: 'Not the borrower' },
  { value: 'HARDSHIP', label: 'Hardship' },
  { value: 'OTHER', label: 'Other' },
];

export function formatDisputeReason(code) {
  const known = ['ALREADY_PAID', 'WRONG_AMOUNT', 'NOT_THE_BORROWER', 'HARDSHIP', 'OTHER'];
  if (known.includes(code)) return translateCurrent(`status.disputeReason.${code}`);
  return code || translateCurrent('status.disputeReason.OTHER');
}

export function formatDisputeOutcome(outcome) {
  const known = ['CONTINUE_COLLECTION', 'ADJUSTMENT_REQUIRED', 'WITHDRAWN'];
  if (known.includes(outcome)) return translateCurrent(`status.disputeOutcome.${outcome}`);
  return outcome || '';
}

export function formatNextAction(action) {
  const known = ['ESCALATED_TO_MANAGER', 'REASSIGN', 'RE-VISIT', 'DIGITAL_FOLLOWUP', 'LEGAL_REVIEW'];
  if (known.includes(action)) return translateCurrent(`status.nextAction.${action}`);
  return action || '';
}

export function formatDate(value, lang) {
  if (!value) return '';
  const parts = String(value).split('-');
  if (parts.length === 3) {
    const dt = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
    if (!Number.isNaN(dt.getTime())) {
      return new Intl.DateTimeFormat(getLocale(lang || getActiveLanguage()), {
        numberingSystem: 'latn',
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

export function formatPaymentSummary(summary) {
  const known = ['UNPAID', 'PARTIALLY_PAID', 'PAID'];
  if (known.includes(summary)) return translateCurrent(`status.paymentSummary.${summary}`);
  return summary || translateCurrent('status.paymentSummary.UNPAID');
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

const KNOWN_LANG_CODES = ['en', 'hi', 'mr', 'bn', 'gu', 'kn', 'ml', 'or', 'pa', 'ta', 'te', 'ur'];

export function formatLanguage(code) {
  const key = String(code || '').trim().toLowerCase();
  if (KNOWN_LANG_CODES.includes(key)) {
    return translateCurrent(`status.languages.${key}`);
  }
  return key ? key.toUpperCase() : translateCurrent('status.languages.en');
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

export function formatNoteReason(code) {
  const known = ['JOB_LOSS', 'MEDICAL', 'BUSINESS_SLOWDOWN', 'DISPUTE', 'FORGOT', 'TRAVEL', 'OTHER'];
  if (known.includes(code)) return translateCurrent(`status.noteReason.${code}`);
  return code || '';
}

export function formatSentimentLabel(value) {
  const key = String(value || '').toUpperCase();
  const known = ['POSITIVE', 'NEUTRAL', 'NEGATIVE', 'MIXED'];
  if (known.includes(key)) return translateCurrent(`status.sentiment.${key}`);
  return value || translateCurrent('status.sentiment.NEUTRAL');
}

export function formatOutcomeLabel(outcome) {
  const key = String(outcome || '').toUpperCase();
  const known = [
    'PAID_IN_FULL',
    'PARTIAL_PAID',
    'PROMISE_KEPT',
    'PROMISE_BROKEN',
    'NO_CONTACT',
    'DISPUTED',
    'STILL_OPEN',
  ];
  if (known.includes(key)) return translateCurrent(`status.outcome.${key}`);
  return outcome || translateCurrent('common.unknown');
}

export function formatSuggestionStatus(status) {
  const key = String(status || '').toUpperCase();
  const known = ['PENDING', 'APPROVED', 'REJECTED'];
  if (known.includes(key)) return translateCurrent(`status.suggestion.${key}`);
  return status || translateCurrent('common.unknown');
}

export function formatPriorityLabel(priority) {
  const key = String(priority || '').toUpperCase();
  const known = ['HIGH', 'MEDIUM', 'LOW'];
  if (known.includes(key)) return translateCurrent(`status.priority.${key}`);
  return priority || translateCurrent('status.priority.LOW');
}
