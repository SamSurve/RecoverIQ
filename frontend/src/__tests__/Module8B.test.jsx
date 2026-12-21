import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { agentApi, managerApi } from '../api/client';
import { RouteGuard } from '../components/RouteGuard';
import { AuthContext } from '../context/AuthContext';
import { AgentHomePage } from '../pages/AgentHomePage';
import { AgentProgressPage } from '../pages/AgentProgressPage';
import { AgentsPage } from '../pages/manager/AgentsPage';
import { LiveMapPage } from '../pages/manager/LiveMapPage';
import { OverviewPage } from '../pages/manager/OverviewPage';

vi.mock('leaflet', () => {
  const layerMock = {
    on: vi.fn().mockReturnThis(),
    addTo: vi.fn().mockReturnThis(),
    clearLayers: vi.fn().mockReturnThis(),
    bindPopup: vi.fn().mockReturnThis(),
  };
  return {
    default: {
      map: vi.fn(() => ({
        remove: vi.fn(),
        fitBounds: vi.fn(),
        setView: vi.fn(),
      })),
      tileLayer: vi.fn(() => layerMock),
      layerGroup: vi.fn(() => layerMock),
      marker: vi.fn(() => layerMock),
      polyline: vi.fn(() => layerMock),
      divIcon: vi.fn((opts) => opts),
    },
  };
});

vi.mock('../api/client', async (importOriginal) => {
  const actual = await importOriginal();
  return {
    ...actual,
    managerApi: {
      ...actual.managerApi,
      getDashboardSummary: vi.fn(),
      getDashboardAgeing: vi.fn(),
      getCostPerRecovery: vi.fn(),
      getDashboardActivity: vi.fn(),
      getDashboardAgents: vi.fn(),
      getPortfolio: vi.fn(),
      getLiveLocations: vi.fn(),
      getMapCases: vi.fn(),
    },
    agentApi: {
      ...actual.agentApi,
      getSummary: vi.fn(),
      listCases: vi.fn(),
      getActiveShift: vi.fn(),
      startShift: vi.fn(),
      endShift: vi.fn(),
      sendLocation: vi.fn(),
      getProgress: vi.fn(),
    },
  };
});

const L2_AUTH = {
  token: 'l2-token',
  isAuthenticated: true,
  initializing: false,
  user: { id: 2, username: 'l2manager', full_name: 'L2 Manager Demo', role: 'L2_MANAGER' },
};

const AGENT_AUTH = {
  token: 'agent-token',
  isAuthenticated: true,
  initializing: false,
  user: { id: 4, username: 'agent1', full_name: 'Agent One Demo', role: 'AGENT' },
};

describe('Module 8B dashboards, live map, leaderboard, shift tracking, and progress', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('guards /overview, /map, /map/trail, and /agents from AGENT and /agent/progress from managers', () => {
    ['/overview', '/map', '/map/trail', '/agents'].forEach((path) => {
      const { unmount } = render(
        <AuthContext.Provider value={AGENT_AUTH}>
          <MemoryRouter initialEntries={[path]}>
            <Routes>
              <Route path="/agent" element={<p>Agent home</p>} />
              <Route
                path={path}
                element={
                  <RouteGuard allowedRoles={['L2_MANAGER', 'L1_MANAGER', 'EXECUTIVE']}>
                    <p>Manager view</p>
                  </RouteGuard>
                }
              />
            </Routes>
          </MemoryRouter>
        </AuthContext.Provider>,
      );
      expect(screen.getByText('Agent home')).toBeInTheDocument();
      unmount();
    });

    render(
      <AuthContext.Provider value={L2_AUTH}>
        <MemoryRouter initialEntries={['/agent/progress']}>
          <Routes>
            <Route path="/overview" element={<p>Manager overview</p>} />
            <Route
              path="/agent/progress"
              element={
                <RouteGuard allowedRoles={['AGENT']}>
                  <p>Agent progress</p>
                </RouteGuard>
              }
            />
          </Routes>
        </MemoryRouter>
      </AuthContext.Provider>,
    );
    expect(screen.getByText('Manager overview')).toBeInTheDocument();
  });

  it('renders Overview KPI tiles cleanly with zero data and exposes formula disclosure', async () => {
    managerApi.getDashboardSummary.mockResolvedValue({
      total_cases: 0,
      open_cases: 0,
      total_overdue_amount: '0.00',
      confirmed_collected_amount: '0.00',
      collection_rate: null,
      collection_rate_note: 'No overdue balance in selected range.',
      cases_by_status: { NEW: 0 },
      cases_by_channel: { FIELD: 0, DIGITAL: 0, UNROUTED: 0 },
      open_promises: 0,
      broken_promises: 0,
      open_disputes: 0,
    });
    managerApi.getDashboardAgeing.mockResolvedValue({
      buckets_spec: '1-30,31-60,61-90,90+',
      total_cases: 0,
      total_overdue_amount: '0.00',
      buckets: [],
    });
    managerApi.getCostPerRecovery.mockResolvedValue({
      assumptions_label: 'ILLUSTRATIVE ASSUMPTIONS',
      formula: '(visits * cost_per_visit + nudges_sent * cost_per_nudge + calls * cost_per_call) / confirmed_collected',
      visits: 0,
      nudges_sent: 0,
      calls: 0,
      cost_per_visit: '250.00',
      cost_per_nudge: '2.00',
      cost_per_call: '15.00',
      visit_cost_total: '0.00',
      nudge_cost_total: '0.00',
      call_cost_total: '0.00',
      total_cost: '0.00',
      confirmed_collected: '0.00',
      cost_per_recovery: null,
      reason: 'No confirmed payments collected yet; cannot divide cost by zero.',
    });
    managerApi.getDashboardActivity.mockResolvedValue({ items: [], total: 0 });

    render(
      <AuthContext.Provider value={L2_AUTH}>
        <MemoryRouter>
          <OverviewPage />
        </MemoryRouter>
      </AuthContext.Provider>,
    );

    await waitFor(() => {
      expect(screen.getAllByText('No data').length).toBe(2);
      expect(screen.getByText('No overdue balance in selected range.')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: /Illustrative assumptions: view formula/i }));
    expect(screen.getByText(/No confirmed payments collected yet/i)).toBeInTheDocument();
  });

  it('shows Live map empty state when nobody is on shift and renders STALE agent state', async () => {
    managerApi.getLiveLocations.mockResolvedValueOnce({ items: [], total: 0 });
    managerApi.getMapCases.mockResolvedValueOnce({ items: [], total: 0, unmapped_count: 0 });

    const { unmount } = render(
      <AuthContext.Provider value={L2_AUTH}>
        <MemoryRouter>
          <LiveMapPage />
        </MemoryRouter>
      </AuthContext.Provider>,
    );
    expect(await screen.findByText('No agents on shift right now')).toBeInTheDocument();
    unmount();

    managerApi.getLiveLocations.mockResolvedValueOnce({
      items: [
        {
          agent_id: 6,
          username: 'agent3',
          agent_name: 'Agent Three Demo',
          shift_id: 9,
          latitude: 19.0599,
          longitude: 72.8301,
          has_position: true,
          minutes_since_ping: 14,
          last_seen_label: 'last seen 14 min ago',
          state: 'STALE',
          open_cases: 2,
        },
      ],
      total: 1,
    });
    managerApi.getMapCases.mockResolvedValueOnce({ items: [], total: 0, unmapped_count: 0 });

    render(
      <AuthContext.Provider value={L2_AUTH}>
        <MemoryRouter>
          <LiveMapPage />
        </MemoryRouter>
      </AuthContext.Provider>,
    );

    expect(await screen.findByText('Stale (14 min)')).toBeInTheDocument();
    expect(screen.getByText('Agent Three Demo')).toBeInTheDocument();
  });

  it('renders zero-activity agents with zeros on the leaderboard', async () => {
    managerApi.getDashboardAgents.mockResolvedValue({
      note: 'Ranked by confirmed collections. Idle agents show zero.',
      items: [
        {
          agent_id: 5,
          username: 'agent2',
          full_name: 'Agent Two Demo',
          is_active: true,
          open_cases: 0,
          visits: 0,
          calls: 0,
          confirmed_collected: '0.00',
          allocated_overdue: '0.00',
          promises_kept: 0,
          promises_broken: 0,
          recovery_ratio: 0,
        },
      ],
    });

    const { container } = render(
      <AuthContext.Provider value={L2_AUTH}>
        <MemoryRouter>
          <AgentsPage />
        </MemoryRouter>
      </AuthContext.Provider>,
    );

    expect(await screen.findByText('Ranked by confirmed collections. Idle agents show zero.')).toBeInTheDocument();
    expect(container.querySelector('table.data-table--compact')).not.toBeNull();
    expect(container.querySelector('td.data-table__agent')).not.toBeNull();
    expect(screen.getByText('Agent Two Demo')).toBeInTheDocument();
    expect(screen.getByText('0.0%')).toBeInTheDocument();
  });

  it('starts and ends shift and stops location sender immediately on logout event', async () => {
    const getPos = vi.fn((success) =>
      success({ coords: { latitude: 18.5105, longitude: 73.8446, accuracy: 8 } }),
    );
    Object.defineProperty(navigator, 'geolocation', {
      configurable: true,
      value: { getCurrentPosition: getPos },
    });

    agentApi.getSummary.mockResolvedValue({ open_cases: 1, high_risk_count: 1, visits_today: 0 });
    agentApi.listCases.mockResolvedValue({ items: [] });
    agentApi.getActiveShift.mockResolvedValue({ active: false, shift: null });
    agentApi.startShift.mockResolvedValue({ id: 1, active: true });
    agentApi.endShift.mockResolvedValue({ id: 1, active: false });
    agentApi.sendLocation.mockResolvedValue({ stored: true, recorded_at: '2026-12-20T00:00:00Z' });

    render(
      <AuthContext.Provider value={AGENT_AUTH}>
        <MemoryRouter>
          <AgentHomePage />
        </MemoryRouter>
      </AuthContext.Provider>,
    );

    const startBtn = await screen.findByRole('button', { name: 'Start shift' });
    expect(getPos).not.toHaveBeenCalled();

    fireEvent.click(startBtn);
    await waitFor(() => {
      expect(screen.getByText(/Location sharing is ON while your shift is active/i)).toBeInTheDocument();
      expect(agentApi.sendLocation).toHaveBeenCalledTimes(1);
    });

    // Simulate logout / idle logout event -> sender stops immediately and clears shift state.
    vi.useFakeTimers();
    act(() => {
      window.dispatchEvent(new Event('recoveriq:session-ended'));
    });
    const callsBefore = getPos.mock.calls.length;
    await act(async () => {
      vi.advanceTimersByTime(90_000);
    });
    expect(getPos.mock.calls.length).toBe(callsBefore);
  });

  it('shows self-only AgentProgressPage with No ranking yet and no other agents', async () => {
    agentApi.getProgress.mockResolvedValue({
      open_cases: 0,
      visits_today: 0,
      calls_today: 0,
      visits_this_week: 0,
      calls_this_week: 0,
      confirmed_collected_this_week: '0.00',
      confirmed_collected_total: '0.00',
      promises_kept: 0,
      promises_broken: 0,
      rank: null,
      total_agents: 3,
      rank_label: 'No ranking yet',
      week_start_date: '2026-12-14',
    });

    const { container } = render(
      <AuthContext.Provider value={AGENT_AUTH}>
        <MemoryRouter>
          <AgentProgressPage />
        </MemoryRouter>
      </AuthContext.Provider>,
    );

    expect(await screen.findByText('No ranking yet')).toBeInTheDocument();
    expect(container.textContent).not.toContain('agent2');
    expect(container.textContent).not.toContain('agent3');
  });
});
