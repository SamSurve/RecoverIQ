import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { managerApi } from '../api/client';
import { AuthContext } from '../context/AuthContext';
import { DisputesPage } from '../pages/manager/DisputesPage';
import { EscalationsPage } from '../pages/manager/EscalationsPage';
import { SettingsPage } from '../pages/manager/SettingsPage';

vi.mock('../api/client', async (importOriginal) => {
  const actual = await importOriginal();
  return {
    ...actual,
    managerApi: {
      ...actual.managerApi,
      listEscalations: vi.fn(),
      acknowledgeEscalation: vi.fn(),
      listDisputes: vi.fn(),
      resolveDispute: vi.fn(),
      getSettings: vi.fn(),
      updateSettings: vi.fn(),
      reclassifyDefaults: vi.fn(),
    },
  };
});

const L1_AUTH = {
  token: 'l1-token',
  isAuthenticated: true,
  initializing: false,
  user: { id: 3, username: 'l1manager', full_name: 'L1 Manager Demo', role: 'L1_MANAGER' },
};

const L2_AUTH = {
  token: 'l2-token',
  isAuthenticated: true,
  initializing: false,
  user: { id: 2, username: 'l2manager', full_name: 'L2 Manager Demo', role: 'L2_MANAGER' },
};

const DEFAULT_SETTINGS = {
  field_score_threshold: 50,
  max_cases_per_agent: 25,
  default_missed_emis: 3,
  quiet_hours_start: '20:00',
  quiet_hours_end: '08:00',
  max_contacts_per_week: 3,
  promise_max_days: 14,
  promise_grace_hours: 24,
  payment_link_ttl_hours: 72,
  route_max_stops: 25,
  route_risk_weight: '1.00',
  route_distance_weight: '1.00',
  is_production: false,
};

describe('EscalationsPage, DisputesPage, and SettingsPage', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('acknowledges an escalation and shows who acknowledged and when without marking Paid', async () => {
    managerApi.listEscalations.mockResolvedValue({
      items: [
        {
          case_id: 1,
          case_reference: 'CASE-0001',
          masked_account: 'XXXX-0001',
          promise_id: 7,
          borrower_name: 'Ramesh Patil',
          reason: 'Broken promise: Rs 48,000.00 due 2026-12-22 not covered within the grace period.',
          promised_date: '2026-12-22',
          score_before: 92,
          score_after: 99,
          risk_score: 99,
          escalated_to_username: 'l2manager',
          escalated_at: '2026-12-19T12:00:00Z',
          case_status: 'IN_PROGRESS',
          next_action: 'ESCALATED_TO_MANAGER',
          acknowledged_by: null,
          acknowledged_at: null,
        },
      ],
    });
    managerApi.acknowledgeEscalation.mockResolvedValue({
      case_id: 1,
      promise_id: 7,
      next_action: 'RE-VISIT',
      note: 'Senior agent revisit scheduled',
      case_status: 'IN_PROGRESS',
      acknowledged_by: 'l2manager',
      acknowledged_at: '2026-12-19T14:30:00Z',
    });

    const { container } = render(
      <AuthContext.Provider value={L2_AUTH}>
        <MemoryRouter>
          <EscalationsPage />
        </MemoryRouter>
      </AuthContext.Provider>,
    );

    await waitFor(() => {
      expect(screen.getByText('CASE-0001')).toBeInTheDocument();
      expect(screen.getByText('92 to 99')).toBeInTheDocument();
    });
    expect(container.querySelector('table.data-table--compact')).not.toBeNull();
    expect(container.querySelector('td.data-table__reason')).not.toBeNull();
    expect(container.textContent).not.toContain('Patil');

    fireEvent.click(screen.getByRole('button', { name: 'Acknowledge' }));
    fireEvent.click(screen.getByRole('button', { name: 'Confirm acknowledgement' }));
    expect(await screen.findByText(/Enter an acknowledgement note/i)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Next action'), { target: { value: 'RE-VISIT' } });
    fireEvent.change(screen.getByLabelText('Note (required)'), {
      target: { value: 'Senior agent revisit scheduled' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Confirm acknowledgement' }));

    await waitFor(() => {
      expect(managerApi.acknowledgeEscalation).toHaveBeenCalledWith(
        'l2-token',
        1,
        'RE-VISIT',
        'Senior agent revisit scheduled',
      );
      expect(screen.getByText(/Re-visit borrower by l2manager/i)).toBeInTheDocument();
    });
    expect(screen.queryByRole('button', { name: /mark paid|close case/i })).not.toBeInTheDocument();
  });

  it('shows non-Paid reminder on DisputesPage and enforces bank note for adjustment required', async () => {
    managerApi.listDisputes.mockResolvedValue({
      items: [
        {
          id: 3,
          case_id: 2,
          case_reference: 'CASE-0002',
          masked_account: 'XXXX-0002',
          borrower_name: 'Sneha Kulkarni',
          reason_code: 'WRONG_AMOUNT',
          description: 'Claims fee waiver approved',
          status: 'OPEN',
          owner_username: 'l2manager',
          case_status: 'DISPUTED',
        },
      ],
    });

    render(
      <AuthContext.Provider value={L2_AUTH}>
        <MemoryRouter>
          <DisputesPage />
        </MemoryRouter>
      </AuthContext.Provider>,
    );

    expect(
      await screen.findByText(/Resolving a dispute never closes or marks a case Paid/i),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Resolve' }));
    fireEvent.change(screen.getByLabelText('Outcome'), {
      target: { value: 'ADJUSTMENT_REQUIRED' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Confirm resolution' }));
    expect(
      await screen.findByText(/A note for the bank is required when outcome is Adjustment required/i),
    ).toBeInTheDocument();
  });

  it('shows inline validation messages on SettingsPage and disables writes for L2_MANAGER', async () => {
    managerApi.getSettings.mockResolvedValue(DEFAULT_SETTINGS);
    managerApi.updateSettings.mockResolvedValue({
      ...DEFAULT_SETTINGS,
      field_score_threshold: 60,
    });

    const { unmount } = render(
      <AuthContext.Provider value={L1_AUTH}>
        <MemoryRouter>
          <SettingsPage />
        </MemoryRouter>
      </AuthContext.Provider>,
    );

    const thresholdInput = await screen.findByLabelText('Field score threshold');
    fireEvent.change(thresholdInput, { target: { value: '150' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save Routing' }));
    expect(
      await screen.findByText('Field score threshold must be between 0 and 100.'),
    ).toBeInTheDocument();
    expect(managerApi.updateSettings).not.toHaveBeenCalled();

    const quietStart = screen.getByLabelText('Quiet hours start (24h)');
    fireEvent.change(quietStart, { target: { value: '25:00' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save Contact rules' }));
    expect(
      await screen.findByText(/Quiet hours start \(24h\) must use 24-hour HH:MM format/i),
    ).toBeInTheDocument();

    fireEvent.change(thresholdInput, { target: { value: '60' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save Routing' }));
    await waitFor(() => {
      expect(managerApi.updateSettings).toHaveBeenCalledWith('l1-token', {
        field_score_threshold: 60,
        max_cases_per_agent: 25,
      });
    });
    unmount();

    render(
      <AuthContext.Provider value={L2_AUTH}>
        <MemoryRouter>
          <SettingsPage />
        </MemoryRouter>
      </AuthContext.Provider>,
    );

    expect(
      await screen.findByText(/Read-only view\. Only L1 Managers and Executives can modify settings/i),
    ).toBeInTheDocument();
    expect(screen.getByLabelText('Field score threshold')).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Save Routing' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Reclassify defaults' })).toBeDisabled();
  });
});
