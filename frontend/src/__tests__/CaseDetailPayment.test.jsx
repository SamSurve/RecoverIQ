import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { agentApi, publicPayApi } from '../api/client';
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
      createVisit: vi.fn(),
      createCall: vi.fn(),
      createOnSpotPayment: vi.fn(),
      getPayment: vi.fn(),
      getPaymentReceipt: vi.fn(),
    },
    publicPayApi: {
      mockGatewayPay: vi.fn(),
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
    account_number: 'DEMO-ACC-0001',
    loan_amount: '250000.00',
    emi_amount: '16000.00',
    overdue_amount: '48000.00',
    missed_emis: 3,
    dpd: 92,
    last_payment_date: '2026-08-21',
  },
  score_history: [
    {
      id: 1,
      score: 87,
      band: 'HIGH',
      reasons: ['DPD 92 days (+28)'],
      model_version: 'rules-v1',
      created_at: '2026-12-19T04:00:00Z',
    },
  ],
};

function renderCaseDetail() {
  return render(
    <AuthContext.Provider value={{ token: 'demo-jwt', user: { id: 4, role: 'AGENT' } }}>
      <MemoryRouter initialEntries={['/agent/cases/1']}>
        <Routes>
          <Route path="/agent/cases/:id" element={<CaseDetailPage />} />
        </Routes>
      </MemoryRouter>
    </AuthContext.Provider>,
  );
}

describe('CaseDetailPage payments and contact history', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    agentApi.getCaseTimeline.mockResolvedValue({ items: [] });
    agentApi.getCasePayments.mockResolvedValue({ items: [] });
    agentApi.getCasePromises.mockResolvedValue({ items: [] });
    agentApi.getCaseDisputes.mockResolvedValue({ items: [] });
    agentApi.getCaseNotes.mockResolvedValue({ items: [] });
    agentApi.getNextActions.mockResolvedValue({ suggestions: [] });
    agentApi.getContactAttempts.mockResolvedValue({
      items: [
        {
          id: 10,
          case_id: 1,
          channel: 'WHATSAPP',
          status: 'BLOCKED_QUIET_HOURS',
          reason: 'Blocked: quiet hours (20:00-08:00 Asia/Kolkata); local time was 21:00.',
          sent_at: '2026-12-19T15:30:00Z',
          is_mock: true,
        },
      ],
    });
  });

  it('shows masked email/area and blocked quiet-hours attempt in contact history', async () => {
    agentApi.getCaseDetail.mockResolvedValue(BASE_CASE);
    renderCaseDetail();

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Ramesh Patil' })).toBeInTheDocument();
    });
    expect(screen.getByText('r*****@demo.invalid')).toBeInTheDocument();
    expect(screen.getByText('Pune, 411030')).toBeInTheDocument();
    expect(screen.getByText('XXXX-0001')).toBeInTheDocument();
    expect(screen.queryByText('DEMO-ACC-0001')).not.toBeInTheDocument();
    expect(screen.getByText('Blocked: quiet hours')).toBeInTheDocument();
    expect(screen.getByText(/local time was 21:00/i)).toBeInTheDocument();
  });

  it('guards double submit and flips status to Paid only after CONFIRMED', async () => {
    agentApi.getCaseDetail.mockResolvedValue(BASE_CASE);

    let resolvePay;
    agentApi.createOnSpotPayment.mockReturnValue(
      new Promise((resolve) => {
        resolvePay = resolve;
      }),
    );
    agentApi.getPayment
      .mockResolvedValueOnce({
        id: 55,
        case_id: 1,
        amount: '48000.00',
        status: 'INITIATED',
        gateway_reference: 'MOCK-GW-055',
        case_status: 'IN_PROGRESS',
        amount_due: '48000.00',
        payment_summary: 'UNPAID',
        receipt_available: false,
      })
      .mockResolvedValueOnce({
        id: 55,
        case_id: 1,
        amount: '48000.00',
        status: 'CONFIRMED',
        gateway_reference: 'MOCK-GW-055',
        confirmed_at: '2026-12-19T06:00:00Z',
        case_status: 'PAID',
        amount_due: '0.00',
        payment_summary: 'PAID',
        receipt_available: true,
      });
    publicPayApi.mockGatewayPay.mockResolvedValue({ webhook_status_code: 200 });
    agentApi.getPaymentReceipt.mockResolvedValue({
      receipt_number: 'RCPT-20261219-000055',
      payment_id: 55,
      masked_account: 'XXXX-0001',
      amount: '48000.00',
      amount_due_after: '0.00',
      case_status: 'PAID',
      confirmed_at: '2026-12-19T06:00:00Z',
      label: 'MOCK RECEIPT - Demo payment, no real money',
    });

    renderCaseDetail();
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Collect payment' })).toBeInTheDocument();
    });

    const submitBtn = screen.getByRole('button', { name: 'Collect payment' });
    fireEvent.click(submitBtn);
    fireEvent.click(submitBtn);

    expect(agentApi.createOnSpotPayment).toHaveBeenCalledTimes(1);
    const [, , , sentIdempotencyKey] = agentApi.createOnSpotPayment.mock.calls[0];
    expect(sentIdempotencyKey).toMatch(/^spot-/);

    resolvePay({
      payment_id: 55,
      case_id: 1,
      amount: '48000.00',
      mode: 'ON_SPOT',
      status: 'INITIATED',
      idempotency_key: sentIdempotencyKey,
      gateway_reference: 'MOCK-GW-055',
    });

    // Waiting for confirmation: case status MUST still be In progress, NOT Paid.
    await waitFor(() => {
      expect(screen.getByText(/waiting for confirmation/i)).toBeInTheDocument();
    });
    expect(screen.getByText('In progress')).toBeInTheDocument();
    expect(screen.queryByText('Paid')).not.toBeInTheDocument();

    // Update mocked case detail to PAID only when the gateway confirms.
    agentApi.getCaseDetail.mockResolvedValue({
      ...BASE_CASE,
      status: 'PAID',
      amount_paid: '48000.00',
      amount_due: '0.00',
      payment_summary: 'PAID',
    });

    fireEvent.click(screen.getByRole('button', { name: 'Confirm (MOCK)' }));
    await waitFor(() => {
      expect(screen.getByText('RCPT-20261219-000055')).toBeInTheDocument();
    });
    expect(screen.getAllByText('Paid').length).toBeGreaterThanOrEqual(1);
  });
});
