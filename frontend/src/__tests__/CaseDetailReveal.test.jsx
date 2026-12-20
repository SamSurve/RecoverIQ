import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { agentApi } from '../api/client';
import { AuthContext } from '../context/AuthContext';
import { CaseDetailPage } from '../pages/CaseDetailPage';

vi.mock('../api/client', async () => {
  const actual = await vi.importActual('../api/client');
  return {
    ...actual,
    agentApi: {
      getCaseDetail: vi.fn(),
      getCaseTimeline: vi.fn(),
      getContactAttempts: vi.fn(),
      getCasePayments: vi.fn(),
      getCasePromises: vi.fn(),
      getCaseDisputes: vi.fn(),
      getCaseNotes: vi.fn(),
      getNextActions: vi.fn(),
      revealContact: vi.fn(),
    },
  };
});

const BASE_CASE = {
  id: 1,
  status: 'IN_PROGRESS',
  channel: 'FIELD',
  risk_score: 87,
  score_band: 'HIGH',
  reasons: ['DPD 92 days (+28)'],
  is_default: true,
  assigned_agent_id: 4,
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
    preferred_language: 'mr',
  },
  account: {
    id: 1,
    masked_account: 'XXXX-0001',
    overdue_amount: '48000.00',
    dpd: 92,
    missed_emis: 3,
  },
  score_history: [],
};

const AUTH_CTX = {
  token: 'agent-token',
  user: { id: 4, username: 'agent1', role: 'AGENT', full_name: 'Agent One' },
};

describe('CaseDetailPage audited phone reveal', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.localStorage.clear();
    window.sessionStorage.clear();
    agentApi.getCaseDetail.mockResolvedValue(BASE_CASE);
    agentApi.getCaseTimeline.mockResolvedValue({ items: [] });
    agentApi.getContactAttempts.mockResolvedValue({ items: [] });
    agentApi.getCasePayments.mockResolvedValue({ items: [] });
    agentApi.getCasePromises.mockResolvedValue({ items: [] });
    agentApi.getCaseDisputes.mockResolvedValue({ items: [] });
    agentApi.getCaseNotes.mockResolvedValue({ items: [] });
    agentApi.getNextActions.mockResolvedValue({ suggestions: [] });
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('reveals phone after confirmation, provides tel: link, stores nothing, and hides after 30s', async () => {
    agentApi.revealContact.mockResolvedValue({
      case_id: 1,
      phone: '9876543210',
      reason: 'CALL_BORROWER',
      expires_in_seconds: 30,
    });

    render(
      <AuthContext.Provider value={AUTH_CTX}>
        <MemoryRouter initialEntries={['/agent/cases/1']}>
          <Routes>
            <Route path="/agent/cases/:id" element={<CaseDetailPage />} />
          </Routes>
        </MemoryRouter>
      </AuthContext.Provider>,
    );

    const showBtn = await screen.findByRole('button', { name: 'Show phone number' });
    fireEvent.click(showBtn);

    expect(screen.getByText(/This is logged\./i)).toBeInTheDocument();

    vi.useFakeTimers();
    fireEvent.click(screen.getByRole('button', { name: 'Confirm reveal' }));

    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(agentApi.revealContact).toHaveBeenCalledWith('agent-token', '1', 'CALL_BORROWER');
    const telLink = screen.getByRole('link', { name: '9876543210' });
    expect(telLink).toHaveAttribute('href', 'tel:9876543210');

    // Verify nothing was persisted to browser storage or URL.
    expect(JSON.stringify(window.localStorage)).not.toContain('9876543210');
    expect(JSON.stringify(window.sessionStorage)).not.toContain('9876543210');
    expect(window.location.href).not.toContain('9876543210');

    // Advance 30 seconds -> phone hides back to masked value.
    act(() => {
      vi.advanceTimersByTime(30000);
    });

    expect(screen.queryByRole('link', { name: '9876543210' })).not.toBeInTheDocument();
    expect(screen.getByText('98XXXXX210')).toBeInTheDocument();
  });

  it('displays rate limit error clearly when 429 is returned', async () => {
    agentApi.revealContact.mockRejectedValue(
      new Error('Hourly contact reveal limit (20 per hour) reached. Try again later.'),
    );

    render(
      <AuthContext.Provider value={AUTH_CTX}>
        <MemoryRouter initialEntries={['/agent/cases/1']}>
          <Routes>
            <Route path="/agent/cases/:id" element={<CaseDetailPage />} />
          </Routes>
        </MemoryRouter>
      </AuthContext.Provider>,
    );

    fireEvent.click(await screen.findByRole('button', { name: 'Show phone number' }));
    fireEvent.click(screen.getByRole('button', { name: 'Confirm reveal' }));

    await waitFor(() => {
      expect(
        screen.getByText('Hourly contact reveal limit (20 per hour) reached. Try again later.'),
      ).toBeInTheDocument();
    });
  });
});
