export function maskPhone(phone) {
  if (!phone) return '';
  const str = String(phone).trim();
  if (/^\d{2}X+\d{3}$/i.test(str) || /^X+$/i.test(str)) return str;
  let digits = str.replace(/\D/g, '');
  if (digits.length === 12 && digits.startsWith('91')) {
    digits = digits.slice(2);
  }
  if (digits.length <= 5) return 'X'.repeat(digits.length);
  return `${digits.slice(0, 2)}${'X'.repeat(digits.length - 5)}${digits.slice(-3)}`;
}

export function maskEmail(email) {
  if (!email) return '';
  const cleaned = String(email).trim();
  if (!cleaned) return '';
  const atIndex = cleaned.indexOf('@');
  if (atIndex <= 0 || atIndex === cleaned.length - 1) return '*****';
  const local = cleaned.slice(0, atIndex);
  const domain = cleaned.slice(atIndex + 1);
  if (/^[a-zA-Z0-9]\*{3,}$/.test(local)) return cleaned;
  return `${local[0]}*****@${domain}`;
}

export function maskAccount(accountNumber) {
  if (!accountNumber) return 'XXXX';
  const trimmed = String(accountNumber).trim();
  if (!trimmed) return 'XXXX';
  if (/^XXXX-[A-Za-z0-9]{1,4}$/.test(trimmed)) return trimmed;
  const alnum = trimmed.replace(/[^A-Za-z0-9]/g, '');
  if (!alnum) return 'XXXX';
  return `XXXX-${alnum.slice(-4)}`;
}

export function getFirstName(fullName) {
  if (!fullName) return 'Borrower';
  const trimmed = String(fullName).trim();
  if (!trimmed) return 'Borrower';
  return trimmed.split(/\s+/)[0];
}

export function formatCaseReference(caseId, providedRef) {
  if (providedRef && /^CASE-\d+$/i.test(String(providedRef).trim())) {
    return String(providedRef).trim().toUpperCase();
  }
  const num = Number(caseId);
  if (!Number.isFinite(num) || num <= 0) return 'CASE-0000';
  return `CASE-${String(Math.trunc(num)).padStart(4, '0')}`;
}

export function formatMaskedArea(city, state, pinCode) {
  const parts = [city, state].filter((p) => p && String(p).trim()).map((p) => String(p).trim());
  const place = parts.join(', ');
  const pin = pinCode ? String(pinCode).trim() : '';
  if (place && pin) return `${place} ${pin}`;
  return place || pin || 'Not recorded';
}

export function formatAge(value) {
  if (!value) return 'Unknown';
  const dt = new Date(value);
  if (Number.isNaN(dt.getTime())) return 'Unknown';
  const diffMs = Date.now() - dt.getTime();
  if (diffMs < 60 * 1000) return 'Just now';
  const mins = Math.floor(diffMs / (60 * 1000));
  if (mins < 60) return `${mins}m ago`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  return `${days}d ago`;
}
