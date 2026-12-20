/**
 * Maps HTTP statuses and known stable API error codes/messages to i18n keys.
 * Unknown server details are NOT shown raw to the user; a translated generic
 * message is returned instead.
 */

const STATUS_TO_KEY = {
  0: 'errors.networkOffline',
  401: 'errors.unauthorized',
  403: 'errors.forbidden',
  404: 'errors.notFound',
  409: 'errors.conflict',
  413: 'errors.payloadTooLarge',
  422: 'errors.validation',
  423: 'errors.accountLocked',
  429: 'errors.rateLimited',
  500: 'errors.server',
  502: 'errors.server',
  503: 'errors.server',
  504: 'errors.server',
};

const CODE_TO_KEY = {
  INVALID_CREDENTIALS: 'auth.invalidCredentials',
  ACCOUNT_LOCKED: 'auth.accountLocked',
  TOKEN_REVOKED: 'errors.sessionExpired',
  TOKEN_EXPIRED: 'errors.sessionExpired',
  QUIET_HOURS: 'errors.quietHours',
  FREQUENCY_CAP: 'errors.frequencyCap',
  DO_NOT_CONTACT: 'errors.doNotContact',
  AGENT_AT_CAPACITY: 'errors.agentAtCapacity',
  DUPLICATE_ACCOUNT: 'errors.duplicateAccount',
  OFF_SHIFT: 'errors.offShift',
  CASE_CLOSED: 'errors.caseClosed',
  CASE_PAID: 'errors.casePaid',
  RATE_LIMIT_EXCEEDED: 'errors.rateLimited',
  REVEAL_LIMIT_EXCEEDED: 'errors.revealLimit',
  OVERRIDE_LIMIT_EXCEEDED: 'errors.overrideLimit',
};

const KNOWN_MESSAGE_PATTERNS = [
  [/invalid username or password/i, 'auth.invalidCredentials'],
  [/account is.*locked/i, 'auth.accountLocked'],
  [/quiet hours/i, 'errors.quietHours'],
  [/frequency cap/i, 'errors.frequencyCap'],
  [/do not contact/i, 'errors.doNotContact'],
  [/opted out/i, 'errors.doNotContact'],
  [/at capacity/i, 'errors.agentAtCapacity'],
  [/off[- ]shift|start (a )?shift/i, 'errors.offShift'],
  [/rate limit|too many requests/i, 'errors.rateLimited'],
  [/reveal limit|20.*hour/i, 'errors.revealLimit'],
  [/promised date must be within/i, 'errors.promiseWindowExceeded'],
  [/already paid|closed/i, 'errors.caseClosed'],
  [/override.*30|exceed.*limit/i, 'errors.overrideLimit'],
  [/link not valid/i, 'pay.invalidTitle'],
  [/expired|already been used/i, 'pay.invalidBody'],
];

/**
 * Translate an API error object to a safe, user-facing localized string.
 * Never leaks unmapped raw server detail strings to the UI.
 */
export function translateApiError(err, t, fallbackKey = 'errors.generic') {
  if (!err) return t(fallbackKey);

  const code = typeof err === 'object' ? (err.code || err.error_code) : null;
  if (code && CODE_TO_KEY[code]) {
    return t(CODE_TO_KEY[code]);
  }

  const rawMsg = typeof err === 'string' ? err : String(err.message || '');
  if (rawMsg) {
    for (const [pattern, key] of KNOWN_MESSAGE_PATTERNS) {
      if (pattern.test(rawMsg)) {
        return t(key);
      }
    }
  }

  const status = typeof err === 'object' ? Number(err.status) : NaN;
  if (Number.isFinite(status) && STATUS_TO_KEY[status]) {
    return t(STATUS_TO_KEY[status]);
  }

  return t(fallbackKey);
}
