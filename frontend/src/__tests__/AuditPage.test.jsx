import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { managerApi } from '../api/client';
import { AuthContext } from '../context/AuthContext';
import { AuditPage } from '../pages/manager/AuditPage';

vi.mock('../api/client', async () => {
  const actual = await vi.importActual('../api/client');
  return {
    ...actual,
    managerApi: {
      getAuditLogs: vi.fn(),
      verifyAuditChain: vi.fn(),
      exportAuditCsv: vi.fn(),
    },
  };
});

const SAMPLE_LOGS = {
  total: 1,
  page: 1,
  page_size: 25,
  items: [
    {
      id: 1,
      created_at: '2026-12-19T12:00:00Z',
      actor_id: 4,
      actor_name: 'Agent One',
      actor_role: 'AGENT',
      action: 'CONTACT_REVEALED',
      entity_type: 'CASE',
      entity_id: '1',
      details: { agent_id: 4, case_id: 1, reason: 'CALL_BORROWER' },
    },
  ],
};

describe('AuditPage', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    managerApi.getAuditLogs.mockResolvedValue(SAMPLE_LOGS);
  });

  it('shows read-only note, events, and success banner when Verify chain passes', async () => {
    managerApi.verifyAuditChain.mockResolvedValue({
      ok: true,
      total_rows_checked: 12,
      first_broken_row_id: null,
      checked_at: '2026-12-19T12:05:00Z',
    });

    render(
      <AuthContext.Provider
        value={{
          token: 'l1-token',
          user: { id: 2, username: 'l1manager', role: 'L1_MANAGER', full_name: 'L1 Manager' },
        }}
      >
        <MemoryRouter>
          <AuditPage />
        </MemoryRouter>
      </AuthContext.Provider>,
    );

    expect(
      await screen.findByText('Audit rows are append-only and hash-chained. This screen is read-only.'),
    ).toBeInTheDocument();
    expect(await screen.findByText('CONTACT_REVEALED')).toBeInTheDocument();
    expect(screen.getByText('1 audit entry')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Verify chain' }));

    await waitFor(() => {
      const banner = screen.getByRole('status');
      expect(banner).toHaveTextContent(/Chain verified: 12 rows checked/i);
      expect(banner.className).toContain('notice--success');
    });
  });

  it('shows failure banner with first broken row id when Verify chain detects tampering', async () => {
    managerApi.verifyAuditChain.mockResolvedValue({
      ok: false,
      total_rows_checked: 12,
      first_broken_row_id: 4,
      checked_at: '2026-12-19T12:06:00Z',
    });

    render(
      <AuthContext.Provider
        value={{
          token: 'exec-token',
          user: { id: 1, username: 'exec', role: 'EXECUTIVE', full_name: 'Executive' },
        }}
      >
        <MemoryRouter>
          <AuditPage />
        </MemoryRouter>
      </AuthContext.Provider>,
    );

    await screen.findByText('CONTACT_REVEALED');
    fireEvent.click(screen.getByRole('button', { name: 'Verify chain' }));

    await waitFor(() => {
      const banner = screen.getByRole('status');
      expect(banner).toHaveTextContent(/Chain check failed at row #4 \(12 rows checked\)/i);
      expect(banner.className).toContain('notice--error');
    });
  });

  it('hides verify and export controls for L2 Manager and shows team-scope notice', async () => {
    render(
      <AuthContext.Provider
        value={{
          token: 'l2-token',
          user: { id: 3, username: 'l2manager', role: 'L2_MANAGER', full_name: 'L2 Manager' },
        }}
      >
        <MemoryRouter>
          <AuditPage />
        </MemoryRouter>
      </AuthContext.Provider>,
    );

    await screen.findByText('CONTACT_REVEALED');
    expect(screen.queryByRole('button', { name: 'Verify chain' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Export CSV' })).not.toBeInTheDocument();
    expect(screen.getByText(/Chain verification and CSV export require L1 Manager or Executive access/i)).toBeInTheDocument();
  });
});
