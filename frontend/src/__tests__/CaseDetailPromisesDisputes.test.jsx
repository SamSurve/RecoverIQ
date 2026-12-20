import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { agentApi } from '../api/client';
import {
  DisputeStatusChip,
  EscalationChip,
  PromiseStatusChip,
  StatusChip,
} from '../components/StatusChip';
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
      createPromise: vi.fn(),
      cancelPromise: vi.fn(),
      createDispute: vi.fn(),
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
  risk_score: 92,
  score_band: 'HIGH',
  reasons: ['DPD 92 days (+35)'],
  is_default: true,
  assigned_agent_id: 4,
  next_action: null,
  next_action_note: null,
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
    broken_promises: 1,
    last_payment_date: '2026-08-21',
  },
  score_history: [],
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

describe('Module 7 status chips, promises, disputes, and Paid guard', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    agentApi.getCaseTimeline.mockResolvedValue({ items: [] });
    agentApi.getCasePayments.mockResolvedValue({ items: [] });
    agentApi.getContactAttempts.mockResolvedValue({ items: [] });
    agentApi.getCasePromises.mockResolvedValue({ items: [] });
    agentApi.getCaseDisputes.mockResolvedValue({ items: [] });
    agentApi.getCaseNotes.mockResolvedValue({ items: [] });
    agentApi.getNextActions.mockResolvedValue({ suggestions: [] });
  });

  it('renders icon + text on Promise, Dispute, and Case status chips', () => {
    const { container } = render(
      <div>
        <PromiseStatusChip status="OPEN" />
        <PromiseStatusChip status="KEPT" />
        <PromiseStatusChip status="BROKEN" />
        <PromiseStatusChip status="CANCELLED" />
        <DisputeStatusChip status="OPEN" />
        <StatusChip status="PROMISE_MADE" />
        <StatusChip status="DISPUTED" />
        <EscalationChip nextAction="ESCALATED_TO_MANAGER" />
      </div>,
    );

    const chips = container.querySelectorAll('.status-chip');
    expect(chips.length).toBe(8);
    chips.forEach((chip) => {
      expect(chip.querySelector('svg')).not.toBeNull();
      expect(chip.textContent.trim().length).toBeGreaterThan(0);
    });
    expect(screen.getAllByText('Open').length).toBe(2);
    expect(screen.getByText('Kept')).toBeInTheDocument();
    expect(screen.getByText('Broken')).toBeInTheDocument();
    expect(screen.getByText('Cancelled')).toBeInTheDocument();
    expect(screen.getByText('Promise made')).toBeInTheDocument();
    expect(screen.getByText('Disputed')).toBeInTheDocument();
    expect(screen.getByText('Escalated')).toBeInTheDocument();
  });

  it('defaults promise amount to due, validates client and API errors, and keeps Paid off', async () => {
    agentApi.getCaseDetail.mockResolvedValue(BASE_CASE);
    agentApi.createPromise.mockRejectedValue(
      new Error('Promised date must be within 14 days (on or before 2027-01-03).'),
    );

    renderCaseDetail();
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Record promise' })).toBeInTheDocument();
    });

    const amountInput = screen.getByLabelText('Promised amount (INR)');
    expect(amountInput).toHaveValue(48000);

    // Client validation rejects zero amount without calling API.
    fireEvent.change(amountInput, { target: { value: '0' } });
    fireEvent.click(screen.getByRole('button', { name: 'Record promise' }));
    expect(await screen.findByText('Enter an amount greater than 0.')).toBeInTheDocument();
    expect(agentApi.createPromise).not.toHaveBeenCalled();

    // API validation message maps to a safe translated message.
    fireEvent.change(amountInput, { target: { value: '25000' } });
    fireEvent.click(screen.getByRole('button', { name: 'Record promise' }));
    expect(
      await screen.findByText(/Promised date must be within the allowed promise window/i),
    ).toBeInTheDocument();
    expect(screen.queryByText('Paid')).not.toBeInTheDocument();
  });

  it('supports inline cancel confirmation and never shows Paid for KEPT or BROKEN escalations', async () => {
    agentApi.getCaseDetail.mockResolvedValue({
      ...BASE_CASE,
      status: 'PROMISE_MADE',
    });
    agentApi.getCasePromises.mockResolvedValue({
      items: [
        {
          id: 9,
          case_id: 1,
          promised_date: '2026-12-23',
          promised_amount: '20000.00',
          status: 'OPEN',
          note: 'Salary credit on Tuesday',
        },
      ],
    });
    agentApi.cancelPromise.mockResolvedValue({
      id: 9,
      status: 'CANCELLED',
    });

    renderCaseDetail();
    await waitFor(() => {
      expect(screen.getByText('Promise made')).toBeInTheDocument();
    });
    expect(screen.getByText('Open')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Cancel promise' }));
    fireEvent.click(screen.getByRole('button', { name: 'Confirm cancel' }));
    expect(await screen.findByText('Enter a reason to cancel this promise.')).toBeInTheDocument();
    expect(agentApi.cancelPromise).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText('Reason for cancelling'), {
      target: { value: 'Borrower asked to reschedule' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Confirm cancel' }));
    await waitFor(() => {
      expect(agentApi.cancelPromise).toHaveBeenCalledWith(
        'demo-jwt',
        9,
        'Borrower asked to reschedule',
      );
    });
    expect(screen.queryByText('Paid')).not.toBeInTheDocument();
  });

  it('shows Escalated chip, KEPT non-Paid message, dispute submission, and timeline events', async () => {
    agentApi.getCaseDetail.mockResolvedValue({
      ...BASE_CASE,
      status: 'IN_PROGRESS',
      next_action: 'ESCALATED_TO_MANAGER',
    });
    agentApi.getCasePromises.mockResolvedValue({
      items: [
        {
          id: 11,
          case_id: 1,
          promised_date: '2026-12-20',
          promised_amount: '20000.00',
          status: 'KEPT',
          escalated_to_username: 'l2manager',
        },
      ],
    });
    agentApi.getCaseTimeline.mockResolvedValue({
      items: [
        {
          id: 'promise-11-created',
          event_type: 'PROMISE',
          timestamp: '2026-12-19T10:00:00Z',
          title: 'Promise recorded',
          detail: 'Promised Rs 20,000.00 by 2026-12-20',
        },
        {
          id: 'dispute-4-raised',
          event_type: 'DISPUTE',
          timestamp: '2026-12-19T12:00:00Z',
          title: 'Dispute raised (WRONG_AMOUNT)',
          detail: 'Fee mismatch reported',
        },
      ],
    });
    agentApi.createDispute.mockResolvedValue({
      id: 5,
      reason_code: 'WRONG_AMOUNT',
      status: 'OPEN',
    });

    renderCaseDetail();
    await waitFor(() => {
      expect(screen.getByText('Escalated')).toBeInTheDocument();
    });
    expect(screen.getByText('Kept')).toBeInTheDocument();
    expect(screen.getByText(/stays open until full payment is confirmed/i)).toBeInTheDocument();
    expect(screen.getByText(/Promise: Promise recorded/i)).toBeInTheDocument();
    expect(screen.getByText(/Dispute: Dispute raised/i)).toBeInTheDocument();
    expect(screen.queryByText('Paid')).not.toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Dispute reason'), {
      target: { value: 'WRONG_AMOUNT' },
    });
    fireEvent.change(screen.getByLabelText('Description'), {
      target: { value: 'Borrower disputes late charge' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Raise a dispute' }));
    await waitFor(() => {
      expect(agentApi.createDispute).toHaveBeenCalledWith('demo-jwt', '1', {
        reason_code: 'WRONG_AMOUNT',
        description: 'Borrower disputes late charge',
      });
    });
  });
});
