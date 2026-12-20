import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { agentApi, managerApi, publicPayApi } from '../api/client';
import { CaseDrawer } from '../components/CaseDrawer';
import { AuthContext } from '../context/AuthContext';
import { CaseDetailPage } from '../pages/CaseDetailPage';
import { PayPage } from '../pages/PayPage';

vi.mock('../api/client', async () => {
  const actual = await vi.importActual('../api/client');
  return {
    ...actual,
    publicPayApi: {
      getLink: vi.fn(),
      initiatePayment: vi.fn(),
      getPaymentStatus: vi.fn(),
      getReceipt: vi.fn(),
      mockGatewayPay: vi.fn(),
      optOut: vi.fn(),
    },
    agentApi: {
      getCaseDetail: vi.fn(),
      getCaseTimeline: vi.fn(),
      getContactAttempts: vi.fn(),
      getCasePayments: vi.fn(),
      getCasePromises: vi.fn(),
      getCaseDisputes: vi.fn(),
      getCaseNotes: vi.fn(),
      getNextActions: vi.fn(),
    },
    managerApi: {
      getCaseDetail: vi.fn(),
      getCaseTimeline: vi.fn(),
      getContactAttempts: vi.fn(),
      getCasePromises: vi.fn(),
      getCaseDisputes: vi.fn(),
      getCaseNotes: vi.fn(),
      getNextActions: vi.fn(),
      updateContactPreference: vi.fn(),
    },
  };
});

const ACTIVE_LINK = {
  first_name: 'Sneha',
  amount_due: '6500.00',
  original_amount: '6500.00',
  amount_paid: '0.00',
  status: 'ACTIVE',
  payment_summary: 'UNPAID',
  expires_at: '2026-12-22T10:00:00Z',
  do_not_contact: false,
  is_mock: true,
  demo_label: 'Demo payment, no real money',
};

describe('Borrower opt-out UI states', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('lets borrower stop reminder messages on PayPage while keeping Pay button active', async () => {
    publicPayApi.getLink.mockResolvedValue(ACTIVE_LINK);
    publicPayApi.optOut.mockResolvedValue({
      opted_out: true,
      message:
        'You will not receive more reminder messages. Your loan balance is unchanged and you can still pay with this link.',
    });

    render(
      <MemoryRouter initialEntries={['/pay/tok-123']}>
        <Routes>
          <Route path="/pay/:token" element={<PayPage />} />
        </Routes>
      </MemoryRouter>,
    );

    const optOutBtn = await screen.findByRole('button', { name: 'Stop reminder messages' });
    fireEvent.click(optOutBtn);

    await waitFor(() => {
      expect(publicPayApi.optOut).toHaveBeenCalledWith('tok-123');
      expect(
        screen.getByText(/You will not receive more reminder messages\./i),
      ).toBeInTheDocument();
    });
    expect(screen.getByRole('button', { name: /Pay now/i })).toBeEnabled();
  });

  it('shows confirmation immediately when link is already opted out and handles errors', async () => {
    publicPayApi.getLink.mockResolvedValueOnce({ ...ACTIVE_LINK, do_not_contact: true });

    const { unmount } = render(
      <MemoryRouter initialEntries={['/pay/tok-opted']}>
        <Routes>
          <Route path="/pay/:token" element={<PayPage />} />
        </Routes>
      </MemoryRouter>,
    );

    expect(
      await screen.findByText(/You will not receive more reminder messages\./i),
    ).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Stop reminder messages' })).not.toBeInTheDocument();
    unmount();

    publicPayApi.getLink.mockResolvedValueOnce(ACTIVE_LINK);
    publicPayApi.optOut.mockRejectedValueOnce(new Error('Link not valid.'));

    render(
      <MemoryRouter initialEntries={['/pay/tok-err']}>
        <Routes>
          <Route path="/pay/:token" element={<PayPage />} />
        </Routes>
      </MemoryRouter>,
    );

    fireEvent.click(await screen.findByRole('button', { name: 'Stop reminder messages' }));
    expect(await screen.findByText('Link not valid.')).toBeInTheDocument();
  });

  it('shows opt-out note to agents and lets managers update contact preference in drawer', async () => {
    const optedOutCase = {
      id: 2,
      status: 'ASSIGNED',
      channel: 'FIELD',
      risk_score: 40,
      score_band: 'MEDIUM',
      reasons: ['DPD 12 days (+4.7)'],
      is_default: false,
      amount_paid: '0.00',
      amount_due: '6500.00',
      payment_summary: 'UNPAID',
      contact_reveal_count: 1,
      borrower: {
        id: 2,
        full_name: 'Sneha Kulkarni',
        phone: '98XXXXX455',
        email: 's*****@demo.invalid',
        address: 'Nashik, 422001',
        city: 'Nashik',
        state: 'Maharashtra',
        pin_code: '422001',
        preferred_language: 'mr',
        do_not_contact: true,
        do_not_contact_source: 'BORROWER_LINK',
      },
      account: {
        id: 2,
        masked_account: 'XXXX-0002',
        overdue_amount: '6500.00',
        dpd: 12,
        missed_emis: 1,
      },
      score_history: [],
    };

    agentApi.getCaseDetail.mockResolvedValue(optedOutCase);
    agentApi.getCaseTimeline.mockResolvedValue({ items: [] });
    agentApi.getContactAttempts.mockResolvedValue({ items: [] });
    agentApi.getCasePayments.mockResolvedValue({ items: [] });
    agentApi.getCasePromises.mockResolvedValue({ items: [] });
    agentApi.getCaseDisputes.mockResolvedValue({ items: [] });
    agentApi.getCaseNotes.mockResolvedValue({ items: [] });
    agentApi.getNextActions.mockResolvedValue({ suggestions: [] });

    const { unmount } = render(
      <AuthContext.Provider value={{ token: 'a-tok', user: { id: 4, role: 'AGENT' } }}>
        <MemoryRouter initialEntries={['/agent/cases/2']}>
          <Routes>
            <Route path="/agent/cases/:id" element={<CaseDetailPage />} />
          </Routes>
        </MemoryRouter>
      </AuthContext.Provider>,
    );

    expect(
      await screen.findByText(/Borrower asked to stop reminder messages/i),
    ).toBeInTheDocument();
    unmount();

    managerApi.getCaseDetail
      .mockResolvedValueOnce(optedOutCase)
      .mockResolvedValueOnce({
        ...optedOutCase,
        borrower: { ...optedOutCase.borrower, do_not_contact: false, do_not_contact_source: null },
      });
    managerApi.getCaseTimeline.mockResolvedValue({ items: [] });
    managerApi.getContactAttempts.mockResolvedValue({ items: [] });
    managerApi.getCasePromises.mockResolvedValue({ items: [] });
    managerApi.getCaseDisputes.mockResolvedValue({ items: [] });
    managerApi.getCaseNotes.mockResolvedValue({ items: [] });
    managerApi.getNextActions.mockResolvedValue({ suggestions: [] });
    managerApi.updateContactPreference.mockResolvedValue({
      case_id: 2,
      borrower_id: 2,
      do_not_contact: false,
      do_not_contact_source: null,
    });

    render(
      <AuthContext.Provider value={{ token: 'm-tok', user: { id: 3, role: 'L2_MANAGER' } }}>
        <MemoryRouter>
          <CaseDrawer caseId={2} caseSummary={{ case_reference: 'CASE-0002' }} onClose={vi.fn()} />
        </MemoryRouter>
      </AuthContext.Provider>,
    );

    expect(await screen.findByText('Opted out (BORROWER_LINK)')).toBeInTheDocument();
    expect(screen.getByText('Contact revealed 1 time')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Clear opt-out' }));
    fireEvent.change(screen.getByLabelText(/Reason to clear opt-out/i), {
      target: { value: 'Withdrew request at branch' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Confirm clear opt-out' }));

    await waitFor(() => {
      expect(managerApi.updateContactPreference).toHaveBeenCalledWith('m-tok', 2, {
        doNotContact: false,
        reason: 'Withdrew request at branch',
      });
      expect(screen.getByText('Allowed')).toBeInTheDocument();
    });
  });
});
