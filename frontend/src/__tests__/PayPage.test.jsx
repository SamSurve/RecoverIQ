import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError, publicPayApi } from '../api/client';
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
    },
  };
});

function renderPay(token = 'demo-token-123') {
  return render(
    <MemoryRouter initialEntries={[`/pay/${token}`]}>
      <Routes>
        <Route path="/pay/:token" element={<PayPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

const ACTIVE_LINK = {
  first_name: 'Sneha',
  amount_due: '6500.00',
  original_amount: '6500.00',
  amount_paid: '0.00',
  status: 'ACTIVE',
  payment_summary: 'UNPAID',
  expires_at: '2026-12-22T04:30:00Z',
  is_mock: true,
  demo_label: 'Demo payment, no real money',
};

describe('PayPage', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('shows loading state and then generic invalid state for expired or unknown links', async () => {
    let rejectLink;
    publicPayApi.getLink.mockReturnValue(
      new Promise((_, reject) => {
        rejectLink = reject;
      }),
    );
    renderPay('bad-token');

    expect(screen.getByText(/checking your payment link/i)).toBeInTheDocument();
    expect(screen.getByText(/demo payment, no real money/i)).toBeInTheDocument();

    rejectLink(new ApiError(404, 'Link not valid.'));
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Link not valid' })).toBeInTheDocument();
    });
    expect(screen.getByRole('alert')).toHaveTextContent(/link not valid/i);
  });

  it('guards against double-submit and never marks paid before CONFIRMED', async () => {
    publicPayApi.getLink.mockResolvedValue(ACTIVE_LINK);

    let resolveInit;
    publicPayApi.initiatePayment.mockReturnValue(
      new Promise((resolve) => {
        resolveInit = resolve;
      }),
    );
    publicPayApi.getPaymentStatus.mockResolvedValue({
      id: 42,
      amount: '6500.00',
      status: 'INITIATED',
      gateway_reference: 'MOCK-GW-001',
      confirmed_at: null,
      case_status: 'NEW',
      amount_due: '6500.00',
      payment_summary: 'UNPAID',
      receipt_available: false,
      is_mock: true,
    });

    renderPay();
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Hello Sneha' })).toBeInTheDocument();
    });

    const payButton = screen.getByRole('button', { name: 'Pay now (demo gateway)' });
    fireEvent.click(payButton);
    fireEvent.click(payButton);

    expect(publicPayApi.initiatePayment).toHaveBeenCalledTimes(1);

    resolveInit({
      payment_id: 42,
      amount: '6500.00',
      mode: 'LINK',
      status: 'INITIATED',
      idempotency_key: 'link-key-1',
      gateway_reference: 'MOCK-GW-001',
      is_mock: true,
    });

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Waiting for confirmation' })).toBeInTheDocument();
    });
    expect(screen.getByText(/not marked paid yet/i)).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Payment confirmed' })).not.toBeInTheDocument();
  });

  it('transitions to confirmed with receipt only after server returns CONFIRMED', async () => {
    publicPayApi.getLink.mockResolvedValue(ACTIVE_LINK);
    publicPayApi.initiatePayment.mockResolvedValue({
      payment_id: 77,
      amount: '6500.00',
      mode: 'LINK',
      status: 'INITIATED',
      idempotency_key: 'link-key-77',
      gateway_reference: 'MOCK-GW-077',
      is_mock: true,
    });
    publicPayApi.getPaymentStatus
      .mockResolvedValueOnce({
        id: 77,
        amount: '6500.00',
        status: 'INITIATED',
        gateway_reference: 'MOCK-GW-077',
        case_status: 'NEW',
        amount_due: '6500.00',
        payment_summary: 'UNPAID',
        receipt_available: false,
      })
      .mockResolvedValueOnce({
        id: 77,
        amount: '6500.00',
        status: 'CONFIRMED',
        gateway_reference: 'MOCK-GW-077',
        confirmed_at: '2026-12-19T05:00:00Z',
        case_status: 'PAID',
        amount_due: '0.00',
        payment_summary: 'PAID',
        receipt_available: true,
      });
    publicPayApi.mockGatewayPay.mockResolvedValue({ webhook_status_code: 200 });
    publicPayApi.getReceipt.mockResolvedValue({
      receipt_number: 'RCPT-20261219-000077',
      payment_id: 77,
      masked_account: 'XXXX-0002',
      amount: '6500.00',
      amount_due_after: '0.00',
      case_status: 'PAID',
      confirmed_at: '2026-12-19T05:00:00Z',
      label: 'MOCK RECEIPT - Demo payment, no real money',
    });

    renderPay();
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Pay now (demo gateway)' })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: 'Pay now (demo gateway)' }));
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Confirm (MOCK)' })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: 'Confirm (MOCK)' }));
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Payment confirmed' })).toBeInTheDocument();
    });
    expect(screen.getByText('RCPT-20261219-000077')).toBeInTheDocument();
    expect(screen.getByText('XXXX-0002')).toBeInTheDocument();
    expect(screen.getByText(/MOCK RECEIPT/i)).toBeInTheDocument();
  });

  it('shows failed state with Try again and recovers cleanly', async () => {
    publicPayApi.getLink.mockResolvedValue(ACTIVE_LINK);
    publicPayApi.initiatePayment.mockResolvedValue({
      payment_id: 91,
      amount: '6500.00',
      mode: 'LINK',
      status: 'INITIATED',
      idempotency_key: 'link-key-91',
      gateway_reference: 'MOCK-GW-091',
      is_mock: true,
    });
    publicPayApi.getPaymentStatus.mockResolvedValue({
      id: 91,
      amount: '6500.00',
      status: 'FAILED',
      gateway_reference: 'MOCK-GW-091',
      case_status: 'NEW',
      amount_due: '6500.00',
      payment_summary: 'UNPAID',
      receipt_available: false,
    });

    renderPay();
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Pay now (demo gateway)' })).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole('button', { name: 'Pay now (demo gateway)' }));

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Payment failed' })).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Hello Sneha' })).toBeInTheDocument();
    });
  });

  it('defaults to preferred_language and lets borrowers switch between English, Hindi, and Marathi', async () => {
    publicPayApi.getLink.mockResolvedValue({
      ...ACTIVE_LINK,
      preferred_language: 'mr',
    });

    renderPay();
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'नमस्कार Sneha' })).toBeInTheDocument();
    });
    expect(document.documentElement.lang).toBe('mr');
    expect(screen.getByText('डेमो पेमेंट, खरे पैसे नाहीत')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'मराठी' })).toHaveAttribute('aria-pressed', 'true');

    fireEvent.click(screen.getByRole('button', { name: 'हिन्दी' }));
    expect(document.documentElement.lang).toBe('hi');
    expect(screen.getByRole('heading', { name: 'नमस्ते Sneha' })).toBeInTheDocument();
    expect(screen.getByText('डेमो भुगतान, असली पैसा नहीं')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'अभी भुगतान करें (डेमो गेटवे)' })).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'English' }));
    expect(document.documentElement.lang).toBe('en');
    expect(screen.getByRole('heading', { name: 'Hello Sneha' })).toBeInTheDocument();
    expect(screen.getByText('Demo payment, no real money')).toBeInTheDocument();
  });
});
