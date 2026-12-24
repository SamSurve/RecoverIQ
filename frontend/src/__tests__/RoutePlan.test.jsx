import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { agentApi, managerApi } from '../api/client';
import { AuthContext } from '../context/AuthContext';
import { OfflineContext } from '../context/OfflineContext';
import { LanguageProvider } from '../i18n';
import * as idb from '../offline/idb';
import { RoutePlanPage } from '../pages/RoutePlanPage';
import { AgentTrailPage } from '../pages/manager/AgentTrailPage';
import { SettingsPage } from '../pages/manager/SettingsPage';

vi.mock('../api/client', async (importOriginal) => {
  const actual = await importOriginal();
  return {
    ...actual,
    agentApi: {
      ...actual.agentApi,
      getRoutePlan: vi.fn(),
    },
    managerApi: {
      ...actual.managerApi,
      listAgents: vi.fn(),
      getAgentTrail: vi.fn(),
      getAgentRoutePlan: vi.fn(),
      getSettings: vi.fn(),
      updateSettings: vi.fn(),
    },
  };
});

vi.mock('../offline/idb', async (importOriginal) => {
  const actual = await importOriginal();
  return {
    ...actual,
    saveRoutePlanCache: vi.fn().mockResolvedValue(undefined),
    getRoutePlanCache: vi.fn().mockResolvedValue(null),
  };
});

vi.mock('../components/LeafletMap', () => ({
  LeafletMap: ({ routeStart, routeStops, ariaLabel }) => (
    <div data-testid="mock-leaflet-map" aria-label={ariaLabel}>
      <span data-testid="map-start">{routeStart?.source || 'NONE'}</span>
      <span data-testid="map-stop-count">{routeStops?.length || 0}</span>
    </div>
  ),
}));

const AGENT_AUTH = {
  token: 'agent-token',
  isAuthenticated: true,
  initializing: false,
  user: { id: 4, username: 'agent1', full_name: 'Agent One Demo', role: 'AGENT' },
};

const L1_AUTH = {
  token: 'l1-token',
  isAuthenticated: true,
  initializing: false,
  user: { id: 3, username: 'l1manager', full_name: 'L1 Manager Demo', role: 'L1_MANAGER' },
};

const ONLINE_OFFLINE_CTX = (isOnline = true) => ({
  isOnline,
  pendingItems: [],
  failedItems: [],
  syncing: false,
  syncVersion: 0,
  lastSyncedAt: null,
  syncNow: vi.fn(),
  refreshQueue: vi.fn(),
});

const SAMPLE_PLAN = {
  agent_id: 4,
  agent_name: 'Agent One Demo',
  username: 'agent1',
  generated_at: '2026-12-25T05:00:00Z',
  algorithm: 'priority_weighted_nn_2opt',
  distance_method: 'haversine_straight_line_km',
  disclaimer: 'Suggestion only, straight-line distance, not road routing.',
  start_point: {
    source: 'ASSIGNED_PIN_CODE',
    label: 'Pin code 411030',
    lat: 18.5089,
    lng: 73.8446,
    pin_code: '411030',
    recorded_at: null,
  },
  stops: [
    {
      stop_number: 1,
      case_id: 1,
      case_reference: 'CASE-0001',
      first_name: 'Ramesh',
      city: 'Pune',
      pin_code: '411030',
      risk_score: 92,
      risk_band: 'HIGH',
      status: 'ASSIGNED',
      lat: 18.5089,
      lng: 73.8446,
      distance_from_prev_km: 0.0,
      cumulative_km: 0.0,
    },
    {
      stop_number: 2,
      case_id: 12,
      case_reference: 'CASE-0012',
      first_name: 'Meena',
      city: 'Pune',
      pin_code: '411001',
      risk_score: 68,
      risk_band: 'MEDIUM',
      status: 'ASSIGNED',
      lat: 18.5289,
      lng: 73.8744,
      distance_from_prev_km: 3.85,
      cumulative_km: 3.85,
    },
  ],
  location_unknown: [
    {
      case_id: 99,
      case_reference: 'CASE-0099',
      first_name: 'Kiran',
      city: 'Satara',
      pin_code: '415001',
      risk_score: 55,
      risk_band: 'MEDIUM',
      status: 'ASSIGNED',
      reason: 'Pin code coordinates missing',
    },
  ],
  totals: {
    stop_count: 2,
    unknown_count: 1,
    truncated_count: 0,
    excluded_disputed: 1,
    excluded_future_promises: 2,
    suggested_total_km: 3.85,
    current_order_total_km: 7.7,
    difference_km: -3.85,
  },
  weights: {
    max_stops: 25,
    risk_weight: 1.0,
    distance_weight: 1.0,
  },
  visit_window_start: '08:00',
  visit_window_end: '20:00',
  timezone: 'Asia/Kolkata',
  outside_visit_window: true,
  visit_window_warning: 'Outside visit hours',
  time_capped: false,
};

function renderAgentRoute({ isOnline = true } = {}) {
  return render(
    <LanguageProvider>
      <AuthContext.Provider value={AGENT_AUTH}>
        <OfflineContext.Provider value={ONLINE_OFFLINE_CTX(isOnline)}>
          <MemoryRouter initialEntries={['/agent/route']}>
            <RoutePlanPage />
          </MemoryRouter>
        </OfflineContext.Provider>
      </AuthContext.Provider>
    </LanguageProvider>,
  );
}

describe('Module R route plan views', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('renders disclaimer, straight-line totals, stops, warning, map, and location-unknown cases', async () => {
    agentApi.getRoutePlan.mockResolvedValue(SAMPLE_PLAN);
    renderAgentRoute();

    await waitFor(() => {
      expect(screen.getByText(/Suggestion only, straight-line distance/i)).toBeInTheDocument();
    });

    expect(screen.getByText('7.70 km')).toBeInTheDocument();
    expect(screen.getByText('3.85 km')).toBeInTheDocument();
    expect(screen.getByText('-3.85 km')).toBeInTheDocument();
    expect(screen.getByText(/Outside configured visit hours/i)).toBeInTheDocument();
    expect(screen.getByText(/CASE-0001 · Ramesh/i)).toBeInTheDocument();
    expect(screen.getByText(/CASE-0012 · Meena/i)).toBeInTheDocument();
    expect(screen.getByText(/Location unknown \(1\)/i)).toBeInTheDocument();
    expect(screen.getByText(/CASE-0099 · Kiran/i)).toBeInTheDocument();
    expect(screen.getByTestId('map-stop-count')).toHaveTextContent('2');
    expect(idb.saveRoutePlanCache).toHaveBeenCalledWith(4, SAMPLE_PLAN, expect.any(String));
  });

  it('shows empty state when there are no open field cases', async () => {
    agentApi.getRoutePlan.mockResolvedValue({
      ...SAMPLE_PLAN,
      stops: [],
      location_unknown: [],
      outside_visit_window: false,
      totals: {
        ...SAMPLE_PLAN.totals,
        stop_count: 0,
        unknown_count: 0,
        suggested_total_km: 0,
        current_order_total_km: 0,
        difference_km: 0,
      },
    });
    renderAgentRoute();

    await waitFor(() => {
      expect(screen.getByText('No open field cases')).toBeInTheDocument();
    });
  });

  it('loads cached route with saved-route banner when offline', async () => {
    idb.getRoutePlanCache.mockResolvedValue({
      plan: SAMPLE_PLAN,
      saved_at: '2026-12-25T04:00:00Z',
    });
    renderAgentRoute({ isOnline: false });

    await waitFor(() => {
      expect(screen.getByText(/Showing saved route/i)).toBeInTheDocument();
    });
    expect(agentApi.getRoutePlan).not.toHaveBeenCalled();
    expect(screen.getByText(/CASE-0001 · Ramesh/i)).toBeInTheDocument();
  });

  it('switches to Route tab inside AgentTrailPage and fetches manager route plan', async () => {
    managerApi.listAgents.mockResolvedValue({
      items: [{ id: 4, username: 'agent1', full_name: 'Agent One Demo' }],
    });
    managerApi.getAgentTrail.mockResolvedValue({
      agent_id: 4,
      agent_name: 'Agent One Demo',
      pings: [],
      visits: [],
    });
    managerApi.getAgentRoutePlan.mockResolvedValue(SAMPLE_PLAN);

    render(
      <LanguageProvider>
        <AuthContext.Provider value={L1_AUTH}>
          <MemoryRouter initialEntries={['/map/trail']}>
            <AgentTrailPage />
          </MemoryRouter>
        </AuthContext.Provider>
      </LanguageProvider>,
    );

    await waitFor(() => {
      expect(managerApi.getAgentTrail).toHaveBeenCalled();
    });

    fireEvent.click(screen.getByRole('tab', { name: 'Route' }));

    await waitFor(() => {
      expect(managerApi.getAgentRoutePlan).toHaveBeenCalledWith('l1-token', '4');
    });
    expect(screen.getByText(/Suggestion only, straight-line distance/i)).toBeInTheDocument();
    expect(screen.getByTestId('map-stop-count')).toHaveTextContent('2');
  });

  it('validates route suggestion settings on SettingsPage', async () => {
    managerApi.getSettings.mockResolvedValue({
      field_score_threshold: 50,
      max_cases_per_agent: 25,
      default_missed_emis: 3,
      quiet_hours_start: '20:00',
      quiet_hours_end: '08:00',
      max_contacts_per_week: 3,
      promise_max_days: 14,
      promise_grace_hours: 24,
      payment_link_ttl_hours: 72,
      cost_per_visit: '250.00',
      cost_per_nudge: '2.00',
      cost_per_call: '15.00',
      learning_min_cases: 20,
      learning_retention_days: 365,
      route_max_stops: 25,
      route_risk_weight: '1.00',
      route_distance_weight: '1.00',
      is_production: false,
    });
    managerApi.updateSettings.mockResolvedValue({
      field_score_threshold: 50,
      max_cases_per_agent: 25,
      default_missed_emis: 3,
      quiet_hours_start: '20:00',
      quiet_hours_end: '08:00',
      max_contacts_per_week: 3,
      promise_max_days: 14,
      promise_grace_hours: 24,
      payment_link_ttl_hours: 72,
      cost_per_visit: '250.00',
      cost_per_nudge: '2.00',
      cost_per_call: '15.00',
      learning_min_cases: 20,
      learning_retention_days: 365,
      route_max_stops: 20,
      route_risk_weight: '1.50',
      route_distance_weight: '1.00',
      is_production: false,
    });

    render(
      <LanguageProvider>
        <AuthContext.Provider value={L1_AUTH}>
          <MemoryRouter initialEntries={['/settings']}>
            <SettingsPage />
          </MemoryRouter>
        </AuthContext.Provider>
      </LanguageProvider>,
    );

    await waitFor(() => {
      expect(screen.getByLabelText('Max route stops')).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText('Max route stops'), { target: { value: '150' } });
    expect(screen.getByText(/Max route stops must be between 1 and 100/i)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Max route stops'), { target: { value: '20' } });
    fireEvent.change(screen.getByLabelText('Route risk weight'), { target: { value: '1.5' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save Route suggestions' }));

    await waitFor(() => {
      expect(managerApi.updateSettings).toHaveBeenCalledWith('l1-token', {
        route_max_stops: 20,
        route_risk_weight: 1.5,
        route_distance_weight: 1,
      });
    });
  });
});
