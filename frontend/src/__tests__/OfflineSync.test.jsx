import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { agentApi } from '../api/client';
import { AgentLayout } from '../components/AgentLayout';
import { OfflineBanner } from '../components/OfflineBanner';
import { ScrollToTop } from '../components/ScrollToTop';
import { SyncStatusChip } from '../components/SyncStatusChip';
import { AuthContext } from '../context/AuthContext';
import { OfflineContext, OfflineProvider } from '../context/OfflineContext';
import {
  addOutboxItem,
  clearAllOfflineData,
  ensureOwnerOrClear,
  getCaseCache,
  getWorklistCache,
  listOutboxItems,
  listSyncLog,
  resetIndexedDbConnectionForTests,
  saveCaseCache,
  saveWorklistCache,
} from '../offline/idb';
import { sanitizeCaseBundle } from '../offline/privacy';
import { computeNextRetryDelay, syncPendingBatch } from '../offline/syncEngine';
import { AgentHomePage } from '../pages/AgentHomePage';
import { CaseDetailPage } from '../pages/CaseDetailPage';
import { SyncPage } from '../pages/SyncPage';
import { installMockIndexedDB } from './helpers/mockIndexedDB';

vi.mock('../api/client', async () => {
  const actual = await vi.importActual('../api/client');
  return {
    ...actual,
    agentApi: {
      getSummary: vi.fn(),
      listCases: vi.fn(),
      getCaseDetail: vi.fn(),
      getCaseTimeline: vi.fn(),
      getContactAttempts: vi.fn(),
      getCasePayments: vi.fn(),
      getCasePromises: vi.fn(),
      getCaseDisputes: vi.fn(),
      getCaseNotes: vi.fn(),
      createVisit: vi.fn(),
      createCall: vi.fn(),
      createNote: vi.fn(),
      createPromise: vi.fn(),
      syncBatch: vi.fn(),
      getActiveShift: vi.fn().mockResolvedValue({ active: false, shift: null }),
      startShift: vi.fn(),
      endShift: vi.fn(),
      sendLocation: vi.fn(),
    },
  };
});

const AGENT_USER = {
  id: 1,
  username: 'agent1',
  full_name: 'Aarav Field',
  role: 'AGENT',
  pin_codes: ['411030'],
};

function makeAuthValue(overrides = {}) {
  return {
    token: 'jwt-agent-1',
    user: AGENT_USER,
    initializing: false,
    authNotice: '',
    idleWarning: false,
    idleSecondsLeft: 60,
    staySignedIn: vi.fn(),
    clearAuthNotice: vi.fn(),
    login: vi.fn(),
    logout: vi.fn().mockResolvedValue(undefined),
    expireSessionPreserveOutbox: vi.fn(),
    isAuthenticated: true,
    ...overrides,
  };
}

function setOnlineStatus(online) {
  Object.defineProperty(window.navigator, 'onLine', {
    value: online,
    configurable: true,
  });
}

describe('Module 5B offline privacy, outbox, sync engine, and UI', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    resetIndexedDbConnectionForTests();
    installMockIndexedDB();
    setOnlineStatus(true);
  });

  afterEach(async () => {
    await clearAllOfflineData().catch(() => {});
    setOnlineStatus(true);
  });

  it('sanitizes cached cases: masks PII, strips tokens/passwords, and drops other agents notes', () => {
    const cleaned = sanitizeCaseBundle(1, {
      detail: {
        id: 7,
        access_token: 'secret-jwt',
        password: 'plain-password',
        revealed_phone: '9876543210',
        borrower: {
          full_name: 'Ramesh Patil',
          phone: '9876543210',
          email: 'ramesh.patil@demo.invalid',
          address: 'Pune 411030',
        },
        account: {
          masked_account: 'DEMO-ACC-0001',
          account_number: 'DEMO-ACC-0001',
        },
      },
      contactAttempts: [{ id: 1, reason: 'Link http://localhost/pay/abcdefgh123456 sent' }],
      notes: [
        { id: 1, agent_id: 1, text: 'Own note' },
        { id: 2, agent_id: 2, text: 'Another agent private note' },
      ],
    });

    expect(cleaned.detail.access_token).toBeUndefined();
    expect(cleaned.detail.password).toBeUndefined();
    expect(cleaned.detail.revealed_phone).toBeUndefined();
    expect(cleaned.detail.borrower.phone).toBe('98XXXXX210');
    expect(cleaned.detail.account.account_number).toBeUndefined();
    expect(cleaned.detail.account.masked_account).toBe('XXXX-0001');
    expect(cleaned.contactAttempts[0].reason).toContain('/pay/[REDACTED]');
    expect(cleaned.notes).toHaveLength(1);
    expect(cleaned.notes[0].text).toBe('Own note');
  });

  it('keeps outbox items on network failure/401, retries with backoff, and removes only after confirm', async () => {
    await addOutboxItem({
      client_action_id: '11111111-1111-4111-8111-111111111111',
      owner_user_id: 1,
      type: 'CALL',
      case_id: 7,
      case_label: 'Ramesh Patil (CASE-0007)',
      payload: { outcome: 'No answer', notes: null },
      captured_at: '2026-12-20T09:00:00Z',
    });
    await addOutboxItem({
      client_action_id: '22222222-2222-4222-8222-222222222222',
      owner_user_id: 1,
      type: 'PROMISE',
      case_id: 7,
      case_label: 'Ramesh Patil (CASE-0007)',
      payload: { promised_date: '2026-12-10', promised_amount: '500.00' },
      captured_at: '2026-12-20T09:05:00Z',
    });

    expect(computeNextRetryDelay(1)).toBe(2000);
    expect(computeNextRetryDelay(2)).toBe(5000);
    expect(computeNextRetryDelay(9)).toBe(60000);

    // 1. Network failure keeps both items PENDING.
    const netFail = await syncPendingBatch({
      token: 'jwt-1',
      ownerUserId: 1,
      apiSyncBatch: vi.fn().mockRejectedValue(Object.assign(new Error('Offline'), { status: 0 })),
    });
    expect(netFail.networkFailed).toBe(true);
    let outbox = await listOutboxItems(1);
    expect(outbox).toHaveLength(2);
    expect(outbox.every((item) => item.status === 'PENDING' && item.attempts === 1)).toBe(true);

    // 2. 401 pauses sync without deleting items.
    const onUnauth = vi.fn();
    const authFail = await syncPendingBatch({
      token: 'expired',
      ownerUserId: 1,
      apiSyncBatch: vi.fn().mockRejectedValue(Object.assign(new Error('Expired'), { status: 401 })),
      onUnauthorized: onUnauth,
    });
    expect(authFail.pausedForAuth).toBe(true);
    expect(onUnauth).toHaveBeenCalledTimes(1);
    expect(await listOutboxItems(1)).toHaveLength(2);

    // 3. Partial confirmation: first DUPLICATE_IGNORED (removed to sync_log), second REJECTED (kept with reason).
    const ok = await syncPendingBatch({
      token: 'jwt-1',
      ownerUserId: 1,
      apiSyncBatch: vi.fn().mockResolvedValue({
        results: [
          {
            client_action_id: '11111111-1111-4111-8111-111111111111',
            status: 'DUPLICATE_IGNORED',
            entity_id: 99,
            server_time: '2026-12-20T10:00:00Z',
            recorded_offline: true,
          },
          {
            client_action_id: '22222222-2222-4222-8222-222222222222',
            status: 'REJECTED',
            reason: 'Promised date must be today or later.',
          },
        ],
      }),
    });
    expect(ok.duplicateIgnored).toBe(1);
    expect(ok.rejected).toBe(1);

    outbox = await listOutboxItems(1);
    expect(outbox).toHaveLength(1);
    expect(outbox[0].status).toBe('REJECTED');
    expect(outbox[0].reject_reason).toContain('today or later');

    const log = await listSyncLog(1);
    expect(log).toHaveLength(1);
    expect(log[0].duplicate_ignored).toBe(true);
  });

  it('wipes cache and outbox on clearAllOfflineData and when a different user signs in', async () => {
    await saveWorklistCache(1, { summary: { open_cases: 1 }, items: [{ id: 1, phone: '9876543210' }] });
    await saveCaseCache(1, 7, { detail: { id: 7, borrower: { full_name: 'Ramesh', phone: '9876543210' } } });
    await addOutboxItem({
      client_action_id: '33333333-3333-4333-8333-333333333333',
      owner_user_id: 1,
      type: 'CALL',
      case_id: 7,
      case_label: 'CASE-0007',
      payload: { outcome: 'No answer' },
      captured_at: '2026-12-20T09:00:00Z',
    });

    // Switching to agent 2 clears agent 1's entire offline store.
    await ensureOwnerOrClear(2);
    expect(await getWorklistCache(1)).toBeNull();
    expect(await getCaseCache(1, 7)).toBeNull();
    expect(await listOutboxItems(1)).toEqual([]);

    // Explicit clearAllOfflineData (logout / idle auto-logout) wipes everything too.
    await saveWorklistCache(2, { summary: { open_cases: 1 }, items: [] });
    await clearAllOfflineData();
    expect(await getWorklistCache(2)).toBeNull();
  });

  it('renders all SyncStatusChip states and OfflineBanner copy', () => {
    const baseState = {
      isOnline: true,
      isSyncing: false,
      pendingCount: 0,
      rejectedCount: 0,
    };

    const { rerender } = render(
      <MemoryRouter>
        <OfflineContext.Provider value={baseState}>
          <SyncStatusChip />
        </OfflineContext.Provider>
      </MemoryRouter>,
    );
    expect(screen.getByText('Online')).toBeInTheDocument();

    rerender(
      <MemoryRouter>
        <OfflineContext.Provider value={{ ...baseState, isOnline: false, pendingCount: 2 }}>
          <SyncStatusChip />
        </OfflineContext.Provider>
      </MemoryRouter>,
    );
    expect(screen.getByText('Offline · 2')).toBeInTheDocument();

    rerender(
      <MemoryRouter>
        <OfflineContext.Provider value={{ ...baseState, isSyncing: true, pendingCount: 2 }}>
          <SyncStatusChip />
        </OfflineContext.Provider>
      </MemoryRouter>,
    );
    expect(screen.getByText('Syncing (2)')).toBeInTheDocument();

    rerender(
      <MemoryRouter>
        <OfflineContext.Provider value={{ ...baseState, pendingCount: 3 }}>
          <SyncStatusChip />
        </OfflineContext.Provider>
      </MemoryRouter>,
    );
    expect(screen.getByText('3 waiting')).toBeInTheDocument();

    render(<OfflineBanner savedAt="2026-12-20T09:00:00Z" />);
    expect(screen.getByText(/You are offline\. Showing saved data from/i)).toBeInTheDocument();
  });

  it('shows cached worklist/case offline, disables restricted actions, and queues call offline', async () => {
    setOnlineStatus(false);
    await saveWorklistCache(1, {
      savedAt: '2026-12-20T09:00:00Z',
      summary: { open_cases: 1, high_risk_count: 1, visits_today: 0 },
      items: [
        {
          id: 7,
          borrower_name: 'Ramesh Patil',
          city: 'Pune',
          pin_code: '411030',
          risk_score: 87,
          score_band: 'HIGH',
          overdue_amount: '48000.00',
          dpd: 92,
          status: 'ASSIGNED',
        },
      ],
    });
    await saveCaseCache(
      1,
      7,
      {
        detail: {
          id: 7,
          status: 'ASSIGNED',
          risk_score: 87,
          score_band: 'HIGH',
          reasons: ['DPD 92'],
          borrower: {
            full_name: 'Ramesh Patil',
            phone: '9876543210',
            city: 'Pune',
            state: 'Maharashtra',
            pin_code: '411030',
            preferred_language: 'en',
          },
          account: {
            masked_account: 'XXXX-0001',
            overdue_amount: '48000.00',
            dpd: 92,
            emi_amount: '5000.00',
            missed_emis: 3,
            loan_amount: '100000.00',
          },
          amount_due: '48000.00',
          amount_paid: '0.00',
          payment_summary: 'UNPAID',
          score_history: [],
        },
        timeline: [],
        contactAttempts: [],
        payments: [],
        promises: [],
        disputes: [],
        notes: [],
      },
      '2026-12-20T09:00:00Z',
    );

    const auth = makeAuthValue();
    render(
      <AuthContext.Provider value={auth}>
        <OfflineProvider>
          <MemoryRouter initialEntries={['/agent']}>
            <Routes>
              <Route
                path="/agent"
                element={
                  <AgentLayout>
                    <AgentHomePage />
                  </AgentLayout>
                }
              />
              <Route
                path="/agent/cases/:id"
                element={
                  <AgentLayout>
                    <CaseDetailPage />
                  </AgentLayout>
                }
              />
              <Route
                path="/agent/sync"
                element={
                  <AgentLayout>
                    <SyncPage />
                  </AgentLayout>
                }
              />
            </Routes>
          </MemoryRouter>
        </OfflineProvider>
      </AuthContext.Provider>,
    );

    // Offline worklist shows cached case + banner + Start shift disabled.
    expect(await screen.findByText('Ramesh Patil')).toBeInTheDocument();
    expect(screen.getByText(/You are offline\. Showing saved data from/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Start shift/i })).toBeDisabled();
    expect(screen.getByText(/Needs a connection to start live location sharing/i)).toBeInTheDocument();

    // Navigate into cached case detail.
    fireEvent.click(screen.getByText('Ramesh Patil'));
    expect(await screen.findByRole('button', { name: 'Show phone number' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Raise a dispute' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Collect payment' })).toBeDisabled();
    expect(screen.getAllByText(/Needs a connection/i).length).toBeGreaterThanOrEqual(3);

    // Queue a call offline -> displays a single "Waiting to sync" notice in the call panel without calling API.
    fireEvent.click(screen.getByRole('button', { name: 'Save call log' }));
    await waitFor(() => {
      expect(screen.getByText(/Waiting to sync: Spoke with borrower/i)).toBeInTheDocument();
    });
    expect(screen.queryByText(/Call saved offline/i)).not.toBeInTheDocument();
    expect(agentApi.createCall).not.toHaveBeenCalled();

    // Clicking Log out with unsynced items warns the agent and lets them Cancel.
    fireEvent.click(screen.getByRole('button', { name: 'Log out' }));
    expect(await screen.findByText('Unsynced offline actions')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(auth.logout).not.toHaveBeenCalled();

    // Confirming logout calls auth.logout.
    fireEvent.click(screen.getByRole('button', { name: 'Log out' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Log out and clear' }));
    expect(auth.logout).toHaveBeenCalledTimes(1);
  });

  it('SyncPage shows pending, rejected reason with Dismiss, and disables Sync now offline', async () => {
    setOnlineStatus(false);
    await addOutboxItem({
      client_action_id: '44444444-4444-4444-8444-444444444444',
      owner_user_id: 1,
      type: 'PROMISE',
      case_id: 7,
      case_label: 'Ramesh Patil (CASE-0007)',
      payload: { promised_date: '2026-12-01', promised_amount: '500.00' },
      captured_at: '2026-12-20T09:00:00Z',
      status: 'REJECTED',
      reject_reason: 'Promised date must be today or later.',
    });

    const auth = makeAuthValue();
    render(
      <AuthContext.Provider value={auth}>
        <OfflineProvider>
          <MemoryRouter initialEntries={['/agent/sync']}>
            <SyncPage />
          </MemoryRouter>
        </OfflineProvider>
      </AuthContext.Provider>,
    );

    expect(await screen.findByText('Promised date must be today or later.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Sync now/i })).toBeDisabled();

    fireEvent.click(screen.getByRole('button', { name: 'Dismiss' }));
    await waitFor(() => {
      expect(screen.queryByText('Promised date must be today or later.')).not.toBeInTheDocument();
    });
  });

  it('ScrollToTop resets scroll position when route pathname changes', () => {
    const scrollSpy = vi.spyOn(window, 'scrollTo').mockImplementation(() => {});
    render(
      <MemoryRouter initialEntries={['/agent/cases/1']}>
        <ScrollToTop />
        <Routes>
          <Route path="/agent/cases/1" element={<a href="/agent/sync">Go</a>} />
        </Routes>
      </MemoryRouter>,
    );
    expect(scrollSpy).toHaveBeenCalledWith(0, 0);
    scrollSpy.mockRestore();
  });

  it('SyncPage shows accurate notice tone and preserves rejected reminder on manual sync', async () => {
    setOnlineStatus(true);
    const auth = makeAuthValue();
    const { unmount } = render(
      <AuthContext.Provider value={auth}>
        <OfflineProvider>
          <MemoryRouter initialEntries={['/agent/sync']}>
            <SyncPage />
          </MemoryRouter>
        </OfflineProvider>
      </AuthContext.Provider>,
    );

    fireEvent.click(screen.getByRole('button', { name: /Sync now/i }));
    const upToDate = await screen.findByText('Everything is up to date.');
    expect(upToDate.closest('.notice')).toHaveClass('notice--success');
    unmount();

    await addOutboxItem({
      client_action_id: '55555555-5555-4555-8555-555555555555',
      owner_user_id: 1,
      type: 'PROMISE',
      case_id: 7,
      case_label: 'Ramesh Patil (CASE-0007)',
      payload: { promised_date: '2026-01-01', promised_amount: '500.00' },
      captured_at: '2026-12-20T09:00:00Z',
      status: 'REJECTED',
      reject_reason: 'Promised date must be today or later.',
    });

    render(
      <AuthContext.Provider value={auth}>
        <OfflineProvider>
          <MemoryRouter initialEntries={['/agent/sync']}>
            <SyncPage />
          </MemoryRouter>
        </OfflineProvider>
      </AuthContext.Provider>,
    );
    await screen.findByText('Promised date must be today or later.');
    fireEvent.click(screen.getByRole('button', { name: /Sync now/i }));
    const reviewMsg = await screen.findByText(
      'Nothing pending to sync. Review rejected actions below.',
    );
    expect(reviewMsg.closest('.notice')).toHaveClass('notice--warning');
  });
});
