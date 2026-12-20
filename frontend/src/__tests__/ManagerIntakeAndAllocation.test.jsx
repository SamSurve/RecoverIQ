import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { managerApi } from '../api/client';
import { ReassignDialog } from '../components/ReassignDialog';
import { AuthContext } from '../context/AuthContext';
import { AllocationPage } from '../pages/manager/AllocationPage';
import { IntakePage } from '../pages/manager/IntakePage';

vi.mock('../api/client', async (importOriginal) => {
  const actual = await importOriginal();
  return {
    ...actual,
    managerApi: {
      ...actual.managerApi,
      intakeCsv: vi.fn(),
      getWorkload: vi.fn(),
      getUnassigned: vi.fn(),
      listAgents: vi.fn(),
      getSettings: vi.fn(),
      runAllocation: vi.fn(),
      runNudges: vi.fn(),
      reassignCase: vi.fn(),
      getCaseAllocations: vi.fn(),
    },
  };
});

const MANAGER_AUTH = {
  token: 'mgr-token',
  isAuthenticated: true,
  initializing: false,
  user: { id: 2, username: 'l2manager', full_name: 'L2 Manager Demo', role: 'L2_MANAGER' },
};

describe('IntakePage, AllocationPage, and ReassignDialog', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('rejects non-CSV files and renders intake summary and skipped rows table', async () => {
    managerApi.intakeCsv.mockResolvedValue({
      created: 10,
      updated: 2,
      duplicates_blocked: 2,
      skipped: [{ row: 14, account_number: 'DEMO-BAD-0001', reason: 'pin_code must be 6 digits' }],
      allocation: {
        routed_field: 6,
        routed_digital: 4,
        allocated: 5,
        unassigned: [],
      },
    });

    const { container } = render(
      <AuthContext.Provider value={MANAGER_AUTH}>
        <MemoryRouter>
          <IntakePage />
        </MemoryRouter>
      </AuthContext.Provider>,
    );

    const fileInput = container.querySelector('#intake-csv-input');
    const sampleLink = screen.getByRole('link', { name: 'Download sample CSV' });
    expect(sampleLink).toHaveAttribute('download', 'recoveriq-sample-template.csv');
    expect(sampleLink.getAttribute('href')).toContain('data:text/csv;charset=utf-8,');
    expect(screen.getByText(/recoveriq-sample-template\.csv/i)).toBeInTheDocument();
    expect(screen.getByText(/Unique loan account ID/i)).toBeInTheDocument();

    const badFile = new File(['hello'], 'notes.txt', { type: 'text/plain' });
    fireEvent.change(fileInput, { target: { files: [badFile] } });
    expect(await screen.findByText(/Only \.csv files are accepted/i)).toBeInTheDocument();

    const csvFile = new File(['account_number\nDEMO-1'], 'sample.csv', { type: 'text/csv' });
    fireEvent.change(fileInput, { target: { files: [csvFile] } });
    fireEvent.click(screen.getByLabelText(/Allocate automatically after upload/i));
    fireEvent.click(screen.getByRole('button', { name: 'Upload CSV' }));

    await waitFor(() => {
      expect(managerApi.intakeCsv).toHaveBeenCalledWith('mgr-token', csvFile, true);
      expect(screen.getByText('10')).toBeInTheDocument();
      expect(screen.getByText('pin_code must be 6 digits')).toBeInTheDocument();
      expect(screen.getByText('XXXX-0001')).toBeInTheDocument();
      expect(screen.getByRole('button', { name: 'Download skipped CSV' })).toBeInTheDocument();
    });
    expect(container.textContent).not.toContain('DEMO-BAD-0001');
  });

  it('requires confirmation, guards against double submit on allocation, and hides demo override in production', async () => {
    let resolveAlloc;
    managerApi.runAllocation.mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveAlloc = resolve;
        }),
    );
    managerApi.getWorkload.mockResolvedValue({
      max_cases_per_agent: 25,
      agents: [
        {
          agent_id: 4,
          username: 'agent1',
          full_name: 'Agent One Demo',
          open_cases: 5,
          capacity: 25,
          utilization_pct: 20,
          pin_codes: ['411030'],
          dpd_buckets: { '1-30': 2, '90+': 3 },
        },
      ],
    });
    managerApi.getUnassigned.mockResolvedValue({
      items: [
        {
          case_id: 12,
          status: 'NEW',
          risk_score: 75,
          pin_code: '999999',
          city: 'Satara',
          dpd: 72,
          dpd_bucket: '61-90',
          overdue_amount: '25000.00',
          reason: 'NO_AGENT_FOR_PIN',
        },
      ],
      total: 1,
    });
    managerApi.listAgents.mockResolvedValue({
      items: [
        {
          id: 4,
          username: 'agent1',
          full_name: 'Agent One Demo',
          pin_codes: ['411030'],
          is_active: true,
          open_cases: 5,
          capacity: 25,
        },
      ],
      total: 1,
    });
    managerApi.getSettings.mockResolvedValue({ is_production: true });

    render(
      <AuthContext.Provider value={MANAGER_AUTH}>
        <MemoryRouter>
          <AllocationPage />
        </MemoryRouter>
      </AuthContext.Provider>,
    );

    await waitFor(() => {
      expect(screen.getByText('Agent One Demo')).toBeInTheDocument();
      expect(screen.getByText('No agent for pin')).toBeInTheDocument();
    });

    // Demo time override is hidden when API reports production.
    expect(screen.queryByLabelText(/Demo time override/i)).not.toBeInTheDocument();

    // Clicking Run allocation opens confirmation before calling API.
    fireEvent.click(screen.getByRole('button', { name: 'Run allocation' }));
    expect(managerApi.runAllocation).not.toHaveBeenCalled();

    const confirmBtn = screen.getByRole('button', { name: 'Confirm run allocation' });
    fireEvent.click(confirmBtn);
    fireEvent.click(confirmBtn);
    expect(managerApi.runAllocation).toHaveBeenCalledTimes(1);
    expect(confirmBtn).toBeDisabled();

    resolveAlloc({
      routed_field: 3,
      routed_digital: 2,
      allocated: 2,
      unassigned: [{ case_id: 12, reason: 'NO_AGENT_FOR_PIN' }],
    });

    await waitFor(() => {
      expect(screen.getByText('Routed to field')).toBeInTheDocument();
      expect(screen.getByText('Allocation run finished.')).toBeInTheDocument();
    });
  });

  it('validates target agent and required reason before confirmation in ReassignDialog', async () => {
    managerApi.reassignCase.mockResolvedValue({ case_id: 12, agent_id: 4 });
    const onReassigned = vi.fn();
    const onClose = vi.fn();

    render(
      <AuthContext.Provider value={MANAGER_AUTH}>
        <ReassignDialog
          caseItem={{ case_id: 12, pin_code: '411030' }}
          agents={[
            {
              id: 4,
              username: 'agent1',
              full_name: 'Agent One Demo',
              pin_codes: ['411030'],
              is_active: true,
              open_cases: 5,
              capacity: 25,
            },
          ]}
          onClose={onClose}
          onReassigned={onReassigned}
        />
      </AuthContext.Provider>,
    );

    fireEvent.click(screen.getByRole('button', { name: 'Review reassignment' }));
    expect(await screen.findByText('Select an active agent to assign this case.')).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Target agent'), { target: { value: '4' } });
    fireEvent.click(screen.getByRole('button', { name: 'Review reassignment' }));
    expect(await screen.findByText('Enter a reason for the reassignment.')).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Reason (required)'), {
      target: { value: 'Covering Pune pin code' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Review reassignment' }));
    expect(managerApi.reassignCase).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: 'Confirm reassignment' }));
    await waitFor(() => {
      expect(managerApi.reassignCase).toHaveBeenCalledWith(
        'mgr-token',
        12,
        4,
        'Covering Pune pin code',
      );
      expect(onReassigned).toHaveBeenCalledTimes(1);
    });
  });
});
