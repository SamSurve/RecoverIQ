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
  { method = 'GET', body, formData, token, headers: extraHeaders, skipAuthRedirect = false } = {},
) {
  const headers = { ...(extraHeaders || {}) };
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }
  let requestBody;
  if (formData !== undefined) {
    requestBody = formData;
  } else if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
    requestBody = JSON.stringify(body);
  }

  let response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method,
      headers,
      body: requestBody,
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
  logout: (token, syncToken = null) =>
    apiRequest('/auth/logout', {
      method: 'POST',
      token,
      body: syncToken ? { sync_token: syncToken } : undefined,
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
  getNextActions: (token, caseId) => apiRequest(`/cases/${caseId}/next-actions`, { token }),
  revealContact: (token, caseId, reason) =>
    apiRequest(`/cases/${caseId}/reveal-contact`, {
      method: 'POST',
      token,
      body: { reason },
    }),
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
  getCaseNotes: (token, caseId) =>
    apiRequest(`/cases/${caseId}/notes`, { token }),
  createNote: (token, caseId, payload) =>
    apiRequest(`/cases/${caseId}/notes`, { method: 'POST', token, body: payload }),
  syncBatch: (token, actions) =>
    apiRequest('/sync/batch', {
      method: 'POST',
      token,
      body: { actions },
      skipAuthRedirect: true,
    }),
  getActiveShift: (token) => apiRequest('/agent/shift/active', { token }),
  startShift: (token) => apiRequest('/agent/shift/start', { method: 'POST', token }),
  endShift: (token) => apiRequest('/agent/shift/end', { method: 'POST', token }),
  sendLocation: (token, payload) =>
    apiRequest('/agent/location', { method: 'POST', token, body: payload }),
  getProgress: (token) => apiRequest('/agent/progress', { token }),
  getRoutePlan: (token) => apiRequest('/agent/route-plan', { token }),
};

export const managerApi = {
  listCases: (
    token,
    {
      status,
      channel,
      riskBand,
      pinCode,
      branch,
      region,
      portfolioCode,
      isDefault,
      q,
      sortBy = 'risk_score',
      sortDir = 'desc',
      page = 1,
      pageSize = 20,
    } = {},
  ) => {
    const params = new URLSearchParams({
      page: String(page),
      page_size: String(pageSize),
      sort_by: sortBy,
      sort_dir: sortDir,
    });
    if (status) params.set('status', status);
    if (channel) params.set('channel', channel);
    if (riskBand) params.set('risk_band', riskBand);
    if (pinCode) params.set('pin_code', pinCode.trim());
    if (branch) params.set('branch', branch.trim());
    if (region) params.set('region', region.trim());
    if (portfolioCode) params.set('portfolio_code', portfolioCode.trim());
    if (isDefault === 'true' || isDefault === true) params.set('is_default', 'true');
    if (isDefault === 'false' || isDefault === false) params.set('is_default', 'false');
    if (q && q.trim()) params.set('q', q.trim());
    return apiRequest(`/cases?${params.toString()}`, { token });
  },
  getCaseDetail: (token, caseId) => apiRequest(`/cases/${caseId}`, { token }),
  getNextActions: (token, caseId) => apiRequest(`/cases/${caseId}/next-actions`, { token }),
  setScoreOverride: (token, caseId, payload) =>
    apiRequest(`/cases/${caseId}/score-override`, {
      method: 'POST',
      token,
      body: payload,
    }),
  revokeScoreOverride: (token, caseId) =>
    apiRequest(`/cases/${caseId}/score-override/revoke`, {
      method: 'POST',
      token,
    }),
  getLearningOutcomes: (token) => apiRequest('/learning/outcomes', { token }),
  getLearningSuggestions: (token, status) => {
    const qs = status ? `?status=${encodeURIComponent(status)}` : '';
    return apiRequest(`/learning/suggestions${qs}`, { token });
  },
  runLearning: (token) => apiRequest('/learning/run', { method: 'POST', token }),
  decideLearningSuggestion: (token, suggestionId, { decision, note }) =>
    apiRequest(`/learning/suggestions/${suggestionId}/decide`, {
      method: 'POST',
      token,
      body: { decision, note },
    }),
  rescoreOpenCases: (token) => apiRequest('/learning/rescore', { method: 'POST', token }),
  updateContactPreference: (token, caseId, { doNotContact, reason }) =>
    apiRequest(`/cases/${caseId}/contact-preference`, {
      method: 'POST',
      token,
      body: { do_not_contact: doNotContact, reason },
    }),
  getCaseTimeline: (token, caseId) => apiRequest(`/cases/${caseId}/timeline`, { token }),
  getContactAttempts: (token, caseId) =>
    apiRequest(`/cases/${caseId}/contact-attempts`, { token }),
  getCasePromises: (token, caseId) =>
    apiRequest(`/cases/${caseId}/promises`, { token }),
  getCaseDisputes: (token, caseId) =>
    apiRequest(`/cases/${caseId}/disputes`, { token }),
  getCaseNotes: (token, caseId) =>
    apiRequest(`/cases/${caseId}/notes`, { token }),
  overrideNoteSentiment: (token, noteId, { sentiment, reason }) =>
    apiRequest(`/notes/${noteId}/sentiment-override`, {
      method: 'POST',
      token,
      body: { sentiment, reason },
    }),
  getCaseAllocations: (token, caseId) =>
    apiRequest(`/cases/${caseId}/allocations`, { token }),
  intakeCsv: (token, file, autoRoute = false) => {
    const formData = new FormData();
    formData.append('file', file);
    const params = autoRoute ? '?auto_route=true' : '';
    return apiRequest(`/cases/intake${params}`, {
      method: 'POST',
      token,
      formData,
    });
  },
  listAgents: (token) => apiRequest('/agents', { token }),
  runAllocation: (token) => apiRequest('/allocation/run', { method: 'POST', token }),
  getWorkload: (token) => apiRequest('/allocation/workload', { token }),
  getUnassigned: (token) => apiRequest('/allocation/unassigned', { token }),
  reassignCase: (token, caseId, agentId, reason) =>
    apiRequest(`/cases/${caseId}/reassign`, {
      method: 'POST',
      token,
      body: { agent_id: Number(agentId), reason },
    }),
  runNudges: (token, { channel, at } = {}) => {
    const body = {};
    if (channel) body.channel = channel;
    if (at) body.at = at;
    return apiRequest('/nudges/run', { method: 'POST', token, body });
  },
  listEscalations: (token, { page = 1, pageSize = 50 } = {}) =>
    apiRequest(`/escalations?page=${page}&page_size=${pageSize}`, { token }),
  acknowledgeEscalation: (token, caseId, nextAction, note) =>
    apiRequest(`/escalations/${caseId}/acknowledge`, {
      method: 'POST',
      token,
      body: { next_action: nextAction, note },
    }),
  listDisputes: (token, { status, page = 1, pageSize = 50 } = {}) => {
    const params = new URLSearchParams({
      page: String(page),
      page_size: String(pageSize),
    });
    if (status) params.set('status', status);
    return apiRequest(`/disputes?${params.toString()}`, { token });
  },
  resolveDispute: (token, disputeId, outcome, note) =>
    apiRequest(`/disputes/${disputeId}/resolve`, {
      method: 'POST',
      token,
      body: { outcome, note: note && note.trim() ? note.trim() : null },
    }),
  getSettings: (token) => apiRequest('/config/settings', { token }),
  updateSettings: (token, payload) =>
    apiRequest('/config/settings', {
      method: 'PUT',
      token,
      body: payload,
    }),
  reclassifyDefaults: (token) =>
    apiRequest('/config/reclassify', { method: 'POST', token }),
  getDashboardSummary: (token, { from, to, branch, region, portfolioCode } = {}) => {
    const params = new URLSearchParams();
    if (from) params.set('from', from);
    if (to) params.set('to', to);
    if (branch) params.set('branch', branch.trim());
    if (region) params.set('region', region.trim());
    if (portfolioCode) params.set('portfolio_code', portfolioCode.trim());
    const qs = params.toString();
    return apiRequest(`/dashboard/summary${qs ? `?${qs}` : ''}`, { token });
  },
  getDashboardAgeing: (token, { branch, region, portfolioCode } = {}) => {
    const params = new URLSearchParams();
    if (branch) params.set('branch', branch.trim());
    if (region) params.set('region', region.trim());
    if (portfolioCode) params.set('portfolio_code', portfolioCode.trim());
    const qs = params.toString();
    return apiRequest(`/dashboard/ageing${qs ? `?${qs}` : ''}`, { token });
  },
  getCostPerRecovery: (token) => apiRequest('/dashboard/cost-per-recovery', { token }),
  getDashboardAgents: (token, { sortBy = 'confirmed_collected', sortDir = 'desc' } = {}) =>
    apiRequest(`/dashboard/agents?sort_by=${encodeURIComponent(sortBy)}&sort_dir=${encodeURIComponent(sortDir)}`, { token }),
  getDashboardActivity: (token, limit = 25) =>
    apiRequest(`/dashboard/activity?limit=${limit}`, { token }),
  getMapCases: (token) => apiRequest('/dashboard/map-cases', { token }),
  getSentiment: (token, { level = 'state', from, to } = {}) => {
    const params = new URLSearchParams({ level });
    if (from) params.set('from', from);
    if (to) params.set('to', to);
    return apiRequest(`/dashboard/sentiment?${params.toString()}`, { token });
  },
  getPortfolio: (token) => apiRequest('/dashboard/portfolio', { token }),
  getLiveLocations: (token) => apiRequest('/manager/live-locations', { token }),
  getAgentTrail: (token, agentId, date) => {
    const qs = date ? `?date=${encodeURIComponent(date)}` : '';
    return apiRequest(`/manager/agents/${agentId}/trail${qs}`, { token });
  },
  getAgentRoutePlan: (token, agentId) =>
    apiRequest(`/manager/agents/${agentId}/route-plan`, { token }),
  getAuditLogs: (
    token,
    { action, actor, entityType, entityId, dateFrom, dateTo, page = 1, pageSize = 25 } = {},
  ) => {
    const params = new URLSearchParams({ page: String(page), page_size: String(pageSize) });
    if (action) params.set('action', action);
    if (actor) params.set('actor', actor);
    if (entityType) params.set('entity_type', entityType);
    if (entityId) params.set('entity_id', entityId);
    if (dateFrom) params.set('date_from', dateFrom);
    if (dateTo) params.set('date_to', dateTo);
    return apiRequest(`/audit?${params.toString()}`, { token });
  },
  verifyAuditChain: (token) => apiRequest('/audit/verify', { token }),
  exportAuditCsv: async (
    token,
    { action, actor, entityType, entityId, dateFrom, dateTo } = {},
  ) => {
    const params = new URLSearchParams();
    if (action) params.set('action', action);
    if (actor) params.set('actor', actor);
    if (entityType) params.set('entity_type', entityType);
    if (entityId) params.set('entity_id', entityId);
    if (dateFrom) params.set('date_from', dateFrom);
    if (dateTo) params.set('date_to', dateTo);
    const qs = params.toString();
    const res = await fetch(`${API_BASE_URL}/audit/export.csv${qs ? `?${qs}` : ''}`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!res.ok) {
      throw new ApiError(res.status, 'Unable to export audit CSV.');
    }
    return res.text();
  },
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
  optOut: (token) =>
    apiRequest(`/pay/${encodeURIComponent(token)}/opt-out`, {
      method: 'POST',
      skipAuthRedirect: true,
    }),
  mockGatewayPay: (gatewayReference, outcome) =>
    apiRequest('/mock-gateway/pay', {
      method: 'POST',
      body: { gateway_reference: gatewayReference, outcome },
      skipAuthRedirect: true,
    }),
};
