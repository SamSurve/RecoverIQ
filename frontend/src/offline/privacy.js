import { maskAccount, maskEmail, maskPhone } from '../utils/masking';

const SENSITIVE_KEY_RE =
  /^(access_?token|sync_?token|token|password|passwd|secret|authorization|jwt|api_?key|credential|revealed_?phone|account_number)$/i;
const PAY_TOKEN_URL_RE = /\/pay\/[A-Za-z0-9_-]{8,}/g;

export function stripSensitiveKeys(value) {
  if (Array.isArray(value)) {
    return value.map((entry) => stripSensitiveKeys(entry));
  }
  if (value && typeof value === 'object') {
    const out = {};
    for (const [key, entry] of Object.entries(value)) {
      if (SENSITIVE_KEY_RE.test(key)) continue;
      out[key] = stripSensitiveKeys(entry);
    }
    return out;
  }
  return value;
}

function redactPaymentTokens(text) {
  if (typeof text !== 'string') return text;
  return text.replace(PAY_TOKEN_URL_RE, '/pay/[REDACTED]');
}

export function sanitizeWorklistItem(item) {
  if (!item || typeof item !== 'object') return item;
  const cleaned = stripSensitiveKeys(item);
  if (cleaned.phone !== undefined) {
    cleaned.phone = maskPhone(cleaned.phone);
  }
  if (cleaned.masked_account || item.account_number) {
    cleaned.masked_account = maskAccount(cleaned.masked_account || item.account_number);
  }
  return cleaned;
}

export function sanitizeCaseBundle(ownerUserId, bundle = {}) {
  const numericOwnerId = Number(ownerUserId);
  const rawDetail = bundle.detail ? stripSensitiveKeys(bundle.detail) : null;
  if (rawDetail) {
    if (rawDetail.borrower && typeof rawDetail.borrower === 'object') {
      rawDetail.borrower.phone = maskPhone(rawDetail.borrower.phone);
      if (rawDetail.borrower.email) {
        rawDetail.borrower.email = maskEmail(rawDetail.borrower.email);
      }
    }
    if (rawDetail.account && typeof rawDetail.account === 'object') {
      rawDetail.account.masked_account = maskAccount(
        rawDetail.account.masked_account || bundle.detail?.account?.account_number,
      );
      delete rawDetail.account.account_number;
    }
  }

  // Never cache notes authored by other agents.
  const ownNotes = Array.isArray(bundle.notes)
    ? bundle.notes
        .filter((note) => note && Number(note.agent_id) === numericOwnerId)
        .map((note) => stripSensitiveKeys(note))
    : [];

  const sanitizedAttempts = Array.isArray(bundle.contactAttempts)
    ? bundle.contactAttempts.map((attempt) => {
        const copy = stripSensitiveKeys(attempt);
        if (copy && typeof copy.reason === 'string') {
          copy.reason = redactPaymentTokens(copy.reason);
        }
        return copy;
      })
    : [];

  const sanitizedPromises = Array.isArray(bundle.promises)
    ? bundle.promises.map((promise) => {
        const copy = stripSensitiveKeys(promise);
        if (copy && copy.phone !== undefined) {
          copy.phone = maskPhone(copy.phone);
        }
        return copy;
      })
    : [];

  const sanitizedDisputes = Array.isArray(bundle.disputes)
    ? bundle.disputes.map((d) => stripSensitiveKeys(d))
    : [];

  const sanitizedPayments = Array.isArray(bundle.payments)
    ? bundle.payments.map((p) => stripSensitiveKeys(p))
    : [];

  const sanitizedTimeline = Array.isArray(bundle.timeline)
    ? bundle.timeline.map((event) => stripSensitiveKeys(event))
    : [];

  const sanitizedNextActions = Array.isArray(bundle.nextActions)
    ? bundle.nextActions.map((item) => stripSensitiveKeys(item))
    : [];

  return {
    detail: rawDetail,
    timeline: sanitizedTimeline,
    contactAttempts: sanitizedAttempts,
    payments: sanitizedPayments,
    promises: sanitizedPromises,
    disputes: sanitizedDisputes,
    notes: ownNotes,
    nextActions: sanitizedNextActions,
  };
}

export function generateClientActionId() {
  if (typeof globalThis.crypto?.randomUUID === 'function') {
    return globalThis.crypto.randomUUID();
  }
  const bytes = new Uint8Array(16);
  if (typeof globalThis.crypto?.getRandomValues === 'function') {
    globalThis.crypto.getRandomValues(bytes);
  } else {
    for (let i = 0; i < 16; i += 1) {
      bytes[i] = Math.floor(Math.random() * 256);
    }
  }
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}
