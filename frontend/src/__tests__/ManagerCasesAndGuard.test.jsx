import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { managerApi } from '../api/client';
import { IdleWarningModal } from '../components/IdleWarningModal';
import { RouteGuard } from '../components/RouteGuard';
import { AuthContext } from '../context/AuthContext';
import { CasesPage } from '../pages/manager/CasesPage';

vi.mock('../api/client', async (importOriginal) => {
  const actual = await importOriginal();
  return {
    ...actual,
    managerApi: {
      ...actual.managerApi,
      listCases: vi.fn(),
      getCaseDetail: vi.fn(),
      getCaseTimeline: vi.fn(),
      getContactAttempts: vi.fn(),
      getCasePromises: vi.fn(),
      getCaseDisputes: vi.fn(),
      getCaseNotes: vi.fn(),
    },
  };
});

const MANAGER_AUTH = {
  token: 'mgr-token',
  isAuthenticated: true,
  initializing: false,
  user: { id: 2, username: 'l2manager', full_name: 'L2 Manager Demo', role: 'L2_MANAGER' },
  idleWarning: false,
  idleSecondsLeft: 60,
  staySignedIn: vi.fn(),
  logout: vi.fn(),
};

const AGENT_AUTH = {
  token: 'agent-token',
  isAuthenticated: true,
  initializing: false,
  user: { id: 4, username: 'agent1', full_name: 'Agent One Demo', role: 'AGENT' },
  idleWarning: false,
  idleSecondsLeft: 60,
  staySignedIn: vi.fn(),
  logout: vi.fn(),
};

describe('Manager role guard, idle warning, Cases table, drawer, and masking', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('redirects AGENT away from every manager route', () => {
    const managerRoutes = ['/cases', '/intake', '/allocation', '/escalations', '/disputes', '/settings'];
    managerRoutes.forEach((route) => {
      const { unmount } = render(
        <AuthContext.Provider value={AGENT_AUTH}>
          <MemoryRouter initialEntries={[route]}>
            <Routes>
              <Route path="/agent" element={<p>Agent home</p>} />
              <Route
                path={route}
                element={
                  <RouteGuard allowedRoles={['L2_MANAGER', 'L1_MANAGER', 'EXECUTIVE']}>
                    <p>Protected manager screen</p>
                  </RouteGuard>
                }
              />
            </Routes>
          </MemoryRouter>
        </AuthContext.Provider>,
      );
      expect(screen.getByText('Agent home')).toBeInTheDocument();
      expect(screen.queryByText('Protected manager screen')).not.toBeInTheDocument();
      unmount();
    });
  });

  it('renders 1-minute idle warning with Stay signed in button', () => {
    const staySignedIn = vi.fn();
    render(
      <AuthContext.Provider
        value={{ ...MANAGER_AUTH, idleWarning: true, idleSecondsLeft: 45, staySignedIn }}
      >
        <IdleWarningModal />
      </AuthContext.Provider>,
    );
    expect(screen.getByText('Session expiring soon')).toBeInTheDocument();
    expect(screen.getByText('0:45')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Stay signed in' }));
    expect(staySignedIn).toHaveBeenCalledTimes(1);
  });

  it('masks phone, email, street address, and account number in Cases table and drawer', async () => {
    managerApi.listCases.mockResolvedValue({
      total: 1,
      page: 1,
      page_size: 20,
      items: [
        {
          id: 1,
          case_reference: 'CASE-0001',
          masked_account: 'XXXX-0001',
          account_number: 'DEMO-ACC-0001',
          status: 'IN_PROGRESS',
          channel: 'FIELD',
          risk_score: 92,
          score_band: 'HIGH',
          is_default: true,
          assigned_agent_name: 'Agent One Demo',
          next_action: 'ESCALATED_TO_MANAGER',
          last_activity_at: '2026-12-19T12:00:00Z',
          borrower_name: 'Ramesh Patil',
          phone: '9876543210',
          city: 'Pune',
          pin_code: '411030',
          overdue_amount: '48000.00',
          dpd: 92,
        },
      ],
    });

    managerApi.getCaseDetail.mockResolvedValue({
      id: 1,
      status: 'IN_PROGRESS',
      channel: 'FIELD',
      risk_score: 92,
      score_band: 'HIGH',
      is_default: true,
      next_action: 'ESCALATED_TO_MANAGER',
      reasons: ['DPD 92 days (+35)', '3 missed EMIs (+20)'],
      amount_paid: '0.00',
      amount_due: '48000.00',
      payment_summary: 'UNPAID',
      borrower: {
        id: 1,
        full_name: 'Ramesh Patil',
        phone: '9876543210',
        email: 'ramesh.patil@demo.invalid',
        address: '12 Sadashiv Peth',
        city: 'Pune',
        state: 'Maharashtra',
        pin_code: '411030',
        preferred_language: 'mr',
      },
      account: {
        id: 1,
        account_number: 'DEMO-ACC-0001',
        overdue_amount: '48000.00',
        dpd: 92,
        missed_emis: 3,
        broken_promises: 1,
        last_payment_date: '2026-08-21',
      },
      score_history: [
        {
          id: 1,
          score: 92,
          band: 'HIGH',
          reasons: ['DPD 92 days (+35)'],
          model_version: 'rules-v1',
          created_at: '2026-12-19T10:00:00Z',
        },
      ],
    });

    managerApi.getCaseTimeline.mockResolvedValue({
      items: [
        {
          id: 'score-1',
          event_type: 'SCORE',
          timestamp: '2026-12-19T10:00:00Z',
          title: 'Risk scored 92 (HIGH)',
          detail: 'DPD 92 days (+35)',
          actor: 'rules-v1',
        },
      ],
    });
    managerApi.getContactAttempts.mockResolvedValue({
      items: [
        {
          id: 1,
          channel: 'WHATSAPP',
          status: 'BLOCKED_QUIET_HOURS',
          reason: 'Blocked by quiet hours',
          sent_at: '2026-12-19T15:30:00Z',
          is_mock: true,
        },
      ],
    });
    managerApi.getCasePromises.mockResolvedValue({ items: [] });
    managerApi.getCaseDisputes.mockResolvedValue({ items: [] });
    managerApi.getCaseNotes.mockResolvedValue({ items: [] });

    const { container } = render(
      <AuthContext.Provider value={MANAGER_AUTH}>
        <MemoryRouter initialEntries={['/cases']}>
          <CasesPage />
        </MemoryRouter>
      </AuthContext.Provider>,
    );

    await waitFor(() => {
      expect(screen.getByText('CASE-0001')).toBeInTheDocument();
    });

    // Sort header announces sort state.
    const riskHeader = screen.getByText('Risk').closest('th');
    expect(riskHeader).toHaveAttribute('aria-sort', 'descending');

    // Open side drawer by clicking case ref button.
    fireEvent.click(screen.getByRole('button', { name: 'Open details for CASE-0001' }));
    await waitFor(() => {
      expect(screen.getByRole('dialog', { name: 'Case CASE-0001 details' })).toBeInTheDocument();
      expect(screen.getByText('98XXXXX210')).toBeInTheDocument();
      expect(screen.getByText('r*****@demo.invalid')).toBeInTheDocument();
      expect(screen.getAllByText('XXXX-0001').length).toBeGreaterThanOrEqual(1);
    });

    const renderedText = container.textContent || '';
    expect(renderedText).not.toContain('9876543210');
    expect(renderedText).not.toContain('ramesh.patil@demo.invalid');
    expect(renderedText).not.toContain('12 Sadashiv Peth');
    expect(renderedText).not.toContain('DEMO-ACC-0001');
    expect(screen.queryByRole('button', { name: /mark paid|close case/i })).not.toBeInTheDocument();
  });

  it('shows friendly error state with Retry when API is unreachable', async () => {
    managerApi.listCases.mockRejectedValueOnce(new Error('Unable to reach the server.'));

    render(
      <AuthContext.Provider value={MANAGER_AUTH}>
        <MemoryRouter initialEntries={['/cases']}>
          <CasesPage />
        </MemoryRouter>
      </AuthContext.Provider>,
    );

    expect(await screen.findByRole('button', { name: 'Retry' })).toBeInTheDocument();
    expect(screen.getByText('Could not load cases')).toBeInTheDocument();
  });

  it('derives drawer Broken promises from score reasons so the two never disagree', async () => {
    managerApi.listCases.mockResolvedValueOnce({
      total: 1,
      page: 1,
      page_size: 20,
      items: [
        {
          id: 1,
          case_reference: 'CASE-0001',
          masked_account: 'XXXX-0001',
          borrower_name: 'Ramesh Patil',
          risk_score: 92,
          score_band: 'HIGH',
          status: 'IN_PROGRESS',
          channel: 'FIELD',
          assigned_agent_name: 'Agent One',
          city: 'Pune',
          pin_code: '411030',
          overdue_amount: '48000.00',
          dpd: 92,
        },
      ],
    });
    managerApi.getCaseDetail.mockResolvedValueOnce({
      id: 1,
      status: 'IN_PROGRESS',
      channel: 'FIELD',
      risk_score: 92,
      score_band: 'HIGH',
      is_default: true,
      reasons: ['DPD 92 days (+35)', '2 broken promises (+15)'],
      amount_paid: '0.00',
      amount_due: '48000.00',
      payment_summary: 'UNPAID',
      borrower: {
        id: 1,
        full_name: 'Ramesh Patil',
        phone: '98XXXXX210',
        email: 'r*****@demo.invalid',
        address: 'Pune, 411030',
        city: 'Pune',
        state: 'Maharashtra',
        pin_code: '411030',
      },
      account: {
        id: 1,
        masked_account: 'XXXX-0001',
        overdue_amount: '48000.00',
        dpd: 92,
        missed_emis: 3,
        broken_promises: 0,
      },
      score_history: [],
    });
    managerApi.getCaseTimeline.mockResolvedValueOnce({ items: [] });
    managerApi.getContactAttempts.mockResolvedValueOnce({ items: [] });
    managerApi.getCasePromises.mockResolvedValueOnce({ items: [] });
    managerApi.getCaseDisputes.mockResolvedValueOnce({ items: [] });
    managerApi.getCaseNotes.mockResolvedValueOnce({ items: [] });

    render(
      <AuthContext.Provider value={MANAGER_AUTH}>
        <MemoryRouter initialEntries={['/cases']}>
          <CasesPage />
        </MemoryRouter>
      </AuthContext.Provider>,
    );

    fireEvent.click(await screen.findByRole('button', { name: 'Open details for CASE-0001' }));
    const brokenTerm = await screen.findByText('Broken promises');
    expect(brokenTerm.nextElementSibling).toHaveTextContent('2');
    expect(screen.getByText('2 broken promises (+15)')).toBeInTheDocument();
  });
});
