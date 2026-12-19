const DEFAULT_API_BASE = 'http://localhost:8000';

export const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || DEFAULT_API_BASE
).replace(/\/+$/, '');

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

let unauthorizedHandler = null;

export function setUnauthorizedHandler(fn) {
  unauthorizedHandler = fn;
}

export async function apiRequest(
  path,
  { method = 'GET', body, token, headers: extraHeaders, skipAuthRedirect = false } = {},
) {
  const headers = { ...(extraHeaders || {}) };
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }

  let response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError(0, 'Unable to reach the server. Check your connection and try again.');
  }

  let data = null;
  const contentType = response.headers.get('content-type') || '';
  if (contentType.includes('application/json')) {
    try {
      data = await response.json();
    } catch {
      data = null;
    }
  }

  if (!response.ok) {
    let message = 'Request failed. Please try again.';
    if (typeof data?.detail === 'string') {
      message = data.detail;
    } else if (Array.isArray(data?.detail) && data.detail.length > 0) {
      message = data.detail.map((entry) => entry.msg).filter(Boolean).join('. ');
    }

    if (response.status === 401 && !skipAuthRedirect && typeof unauthorizedHandler === 'function') {
      unauthorizedHandler('Your session has expired. Please sign in again.');
    }
    throw new ApiError(response.status, message);
  }

  return data;
}

export const authApi = {
  login: (username, password) =>
    apiRequest('/auth/login', {
      method: 'POST',
      body: { username, password },
      skipAuthRedirect: true,
    }),
  logout: (token) =>
    apiRequest('/auth/logout', {
      method: 'POST',
      token,
      skipAuthRedirect: true,
    }),
  refresh: (token) =>
    apiRequest('/auth/refresh', {
      method: 'POST',
      token,
      skipAuthRedirect: true,
    }),
  me: (token) => apiRequest('/auth/me', { token }),
};

export const agentApi = {
  getSummary: (token) => apiRequest('/agent/summary', { token }),
  listCases: (token, { status, page = 1, pageSize = 50 } = {}) => {
    const params = new URLSearchParams({ page: String(page), page_size: String(pageSize) });
    if (status) params.set('status', status);
    return apiRequest(`/cases?${params.toString()}`, { token });
  },
  getCaseDetail: (token, caseId) => apiRequest(`/cases/${caseId}`, { token }),
  getCaseTimeline: (token, caseId) => apiRequest(`/cases/${caseId}/timeline`, { token }),
  createVisit: (token, caseId, payload) =>
    apiRequest(`/cases/${caseId}/visits`, { method: 'POST', token, body: payload }),
  createCall: (token, caseId, payload) =>
    apiRequest(`/cases/${caseId}/calls`, { method: 'POST', token, body: payload }),
  getContactAttempts: (token, caseId) =>
    apiRequest(`/cases/${caseId}/contact-attempts`, { token }),
  getCasePayments: (token, caseId) =>
    apiRequest(`/cases/${caseId}/payments`, { token }),
  createOnSpotPayment: (token, caseId, amount, idempotencyKey) =>
    apiRequest(`/cases/${caseId}/payments`, {
      method: 'POST',
      token,
      headers: { 'Idempotency-Key': idempotencyKey },
      body: { amount },
    }),
  getPayment: (token, paymentId) =>
    apiRequest(`/payments/${paymentId}`, { token }),
  getPaymentReceipt: (token, paymentId) =>
    apiRequest(`/payments/${paymentId}/receipt`, { token }),
  getCasePromises: (token, caseId) =>
    apiRequest(`/cases/${caseId}/promises`, { token }),
  createPromise: (token, caseId, payload) =>
    apiRequest(`/cases/${caseId}/promises`, { method: 'POST', token, body: payload }),
  cancelPromise: (token, promiseId, reason) =>
    apiRequest(`/promises/${promiseId}/cancel`, {
      method: 'POST',
      token,
      body: { reason },
    }),
  getCaseDisputes: (token, caseId) =>
    apiRequest(`/cases/${caseId}/disputes`, { token }),
  createDispute: (token, caseId, payload) =>
    apiRequest(`/cases/${caseId}/disputes`, { method: 'POST', token, body: payload }),
};

export const publicPayApi = {
  getLink: (token) =>
    apiRequest(`/pay/${encodeURIComponent(token)}`, { skipAuthRedirect: true }),
  initiatePayment: (token, amount, idempotencyKey) =>
    apiRequest(`/pay/${encodeURIComponent(token)}/initiate`, {
      method: 'POST',
      headers: idempotencyKey ? { 'Idempotency-Key': idempotencyKey } : undefined,
      body: amount !== undefined && amount !== null ? { amount } : {},
      skipAuthRedirect: true,
    }),
  getPaymentStatus: (token, paymentId) =>
    apiRequest(`/pay/${encodeURIComponent(token)}/payments/${paymentId}`, {
      skipAuthRedirect: true,
    }),
  getReceipt: (token) =>
    apiRequest(`/pay/${encodeURIComponent(token)}/receipt`, {
      skipAuthRedirect: true,
    }),
  mockGatewayPay: (gatewayReference, outcome) =>
    apiRequest('/mock-gateway/pay', {
      method: 'POST',
      body: { gateway_reference: gatewayReference, outcome },
      skipAuthRedirect: true,
    }),
};
