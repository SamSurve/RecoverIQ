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
  return role === 'AGENT' ? '/agent' : '/dashboard';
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
  FAILED: 'Failed',
};

export function formatAttemptStatus(status) {
  return ATTEMPT_STATUS_LABELS[status] || status || 'Unknown';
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
