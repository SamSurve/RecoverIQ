import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { agentApi, authApi, managerApi } from '../api/client';
import { CaseDrawer } from '../components/CaseDrawer';
import { NextActionsList } from '../components/NextActionsList';
import { AuthContext } from '../context/AuthContext';
import { OfflineContext } from '../context/OfflineContext';
import { CaseDetailPage } from '../pages/CaseDetailPage';
import { CasesPage } from '../pages/manager/CasesPage';
import { LearningPage } from '../pages/manager/LearningPage';

vi.mock('../api/client', async (importOriginal) => {
  const actual = await importOriginal();
  return {
    ...actual,
    authApi: {
      ...actual.authApi,
      login: vi.fn(),
      logout: vi.fn(),
      me: vi.fn(),
    },
    managerApi: {
      ...actual.managerApi,
      getLearningOutcomes: vi.fn(),
      getLearningSuggestions: vi.fn(),
      runLearning: vi.fn(),
      decideLearningSuggestion: vi.fn(),
      rescoreOpenCases: vi.fn(),
      listCases: vi.fn(),
      getCaseDetail: vi.fn(),
      getCaseTimeline: vi.fn(),
      getContactAttempts: vi.fn(),
      getCasePromises: vi.fn(),
      getCaseDisputes: vi.fn(),
      getCaseNotes: vi.fn(),
      getNextActions: vi.fn(),
      setScoreOverride: vi.fn(),
      revokeScoreOverride: vi.fn(),
    },
    agentApi: {
      ...actual.agentApi,
      getCaseDetail: vi.fn(),
      getCaseTimeline: vi.fn(),
      getContactAttempts: vi.fn(),
      getCasePayments: vi.fn(),
      getCasePromises: vi.fn(),
      getCaseDisputes: vi.fn(),
      getCaseNotes: vi.fn(),
      getNextActions: vi.fn(),
      syncBatch: vi.fn(),
    },
  };
});

const L1_AUTH = {
  token: 'l1-token',
  syncToken: null,
  isAuthenticated: true,
  initializing: false,
  user: { id: 3, username: 'l1manager', full_name: 'L1 Manager Demo', role: 'L1_MANAGER' },
  logout: vi.fn(),
};

const L2_AUTH = {
  token: 'l2-token',
  syncToken: null,
  isAuthenticated: true,
  initializing: false,
  user: { id: 2, username: 'l2manager', full_name: 'L2 Manager Demo', role: 'L2_MANAGER' },
  logout: vi.fn(),
};

const AGENT_AUTH = {
  token: 'agent-token',
  syncToken: 'sync-token-8h',
  isAuthenticated: true,
  initializing: false,
  user: { id: 4, username: 'agent1', full_name: 'Agent One Demo', role: 'AGENT' },
  logout: vi.fn(),
};

const EMPTY_OUTCOMES = {
  model_version: 'rules-v1',
  active_weights: { dpd: 35, missed_emis: 20, overdue_amount: 15, broken_promises: 15, days_since_last_payment: 15 },
  weight_caps: { dpd: 60, missed_emis: 45, overdue_amount: 40, broken_promises: 40, days_since_last_payment: 40 },
  min_cases: 20,
  total_cases: 12,
  decided_cases: 3,
  enough_data: false,
  message: 'Not enough data yet (3 of 20 decided cases required).',
  overall_counts: { PAID_IN_FULL: 1, PARTIAL_PAID: 1, PROMISE_KEPT: 0, PROMISE_BROKEN: 1, NO_CONTACT: 0, DISPUTED: 0, STILL_OPEN: 9 },
  by_score_band: [
    { band: 'HIGH', sample_size: 4, decided_count: 1, has_min_sample: false, counts: { PAID_IN_FULL: 0, PARTIAL_PAID: 0, PROMISE_KEPT: 0, PROMISE_BROKEN: 1, NO_CONTACT: 0, DISPUTED: 0, STILL_OPEN: 3 }, rates: {} },
  ],
  by_factor: [
    {
      factor: 'dpd',
      label: 'Days past due (DPD)',
      current_weight: 35,
      cap: 60,
      separation: null,
      has_min_contrast: false,
      buckets: [
        { bucket: 'HIGH_EXPOSURE', label: 'High exposure (>= 50% of cap)', sample_size: 4, decided_count: 1, positive_count: 0, negative_count: 1, bad_rate: 1.0, counts: {}, rates: {} },
        { bucket: 'LOW_EXPOSURE', label: 'Low exposure (< 50% of cap)', sample_size: 8, decided_count: 2, positive_count: 2, negative_count: 0, bad_rate: 0.0, counts: {}, rates: {} },
      ],
    },
  ],
};

const PENDING_SUGGESTION = {
  id: 11,
  factor: 'dpd',
  factor_label: 'Days past due (DPD)',
  current_weight: 35,
  proposed_weight: 42,
  delta: 7,
  delta_pct: 20,
  status: 'PENDING',
  created_at: '2026-12-20T10:00:00Z',
  evidence: {
    decided_cases: 24,
    high_count: 12,
    low_count: 12,
    rationale: 'High-exposure cases ended in broken/no-contact 83.3% of the time versus 16.7% for low-exposure cases.',
  },
};

const DECIDED_SUGGESTION = {
  id: 9,
  factor: 'missed_emis',
  factor_label: 'Missed EMIs',
  current_weight: 20,
  proposed_weight: 18,
  delta: -2,
  delta_pct: -10,
  status: 'REJECTED',
  created_at: '2026-12-19T10:00:00Z',
  decided_by: 3,
  decided_by_name: 'L1 Manager Demo',
  decided_at: '2026-12-19T12:00:00Z',
  decision_note: 'Keep current weight until next quarter.',
};

describe('Module 9B Learning page, score override validation, and next-actions UI', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('shows honest Not enough data yet empty state on LearningPage', async () => {
    managerApi.getLearningOutcomes.mockResolvedValue(EMPTY_OUTCOMES);
    managerApi.getLearningSuggestions.mockResolvedValue({ model_version: 'rules-v1', items: [], total: 0 });

    render(
      <AuthContext.Provider value={L1_AUTH}>
        <MemoryRouter>
          <LearningPage />
        </MemoryRouter>
      </AuthContext.Provider>,
    );

    expect(await screen.findByText('Not enough data yet')).toBeInTheDocument();
    expect(screen.getByText(/3 of 20 decided cases required/i)).toBeInTheDocument();
    expect(screen.getByText(/No black-box model or machine learning accuracy claim/i)).toBeInTheDocument();
    expect(screen.getByText('No past decisions yet')).toBeInTheDocument();
  });

  it('shows pending suggestion, requires note to approve, displays decided history, and disables L2 writes', async () => {
    managerApi.getLearningOutcomes.mockResolvedValue({ ...EMPTY_OUTCOMES, enough_data: true, decided_cases: 24 });
    managerApi.getLearningSuggestions.mockResolvedValue({
      model_version: 'rules-v1',
      items: [PENDING_SUGGESTION, DECIDED_SUGGESTION],
      total: 2,
    });
    managerApi.decideLearningSuggestion.mockResolvedValue({
      suggestion: { ...PENDING_SUGGESTION, status: 'APPROVED' },
      model_version: 'rules-v2',
      weights_changed: true,
    });

    const { unmount } = render(
      <AuthContext.Provider value={L1_AUTH}>
        <MemoryRouter>
          <LearningPage />
        </MemoryRouter>
      </AuthContext.Provider>,
    );

    expect(await screen.findByText('Pending review')).not.toBeNull();
    expect(screen.getByText('Keep current weight until next quarter.')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Approve' }));
    fireEvent.click(screen.getByRole('button', { name: 'Confirm approve' }));
    expect(await screen.findByText(/Enter a decision note/i)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Decision note (required)'), {
      target: { value: 'Approved after quarterly review.' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Confirm approve' }));
    await waitFor(() => {
      expect(managerApi.decideLearningSuggestion).toHaveBeenCalledWith('l1-token', 11, {
        decision: 'APPROVE',
        note: 'Approved after quarterly review.',
      });
    });
    unmount();

    // L2 Manager sees read-only notice and disabled buttons.
    render(
      <AuthContext.Provider value={L2_AUTH}>
        <MemoryRouter>
          <LearningPage />
        </MemoryRouter>
      </AuthContext.Provider>,
    );
    expect(await screen.findByText(/Read-only view/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Recompute suggestions' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Rescore open cases' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Approve' })).toBeDisabled();
  });

  it('validates score override reason and L2 +/-30 limit inside CaseDrawer and renders NextActionsList', async () => {
    managerApi.getCaseDetail.mockResolvedValue({
      id: 1,
      status: 'IN_PROGRESS',
      channel: 'FIELD',
      risk_score: 50,
      original_risk_score: 50,
      score_band: 'MEDIUM',
      active_override: null,
      reasons: ['DPD 60 days (+23.3)'],
      is_default: false,
      amount_due: '20000.00',
      amount_paid: '0.00',
      payment_summary: 'UNPAID',
      contact_reveal_count: 0,
      borrower: { full_name: 'Ramesh Patil', phone: '98XXXXX210', email: 'r*****@demo.invalid', city: 'Pune', state: 'Maharashtra', pin_code: '411030', preferred_language: 'mr', do_not_contact: false },
      account: { masked_account: 'XXXX-0001', overdue_amount: '20000.00', dpd: 60, missed_emis: 2, broken_promises: 0 },
      score_history: [{ id: 1, score: 50, band: 'MEDIUM', reasons: ['DPD 60 days (+23.3)'], model_version: 'rules-v1', created_at: '2026-12-20T09:00:00Z' }],
    });
    managerApi.getCaseTimeline.mockResolvedValue({ items: [] });
    managerApi.getContactAttempts.mockResolvedValue({ items: [] });
    managerApi.getCasePromises.mockResolvedValue({ items: [] });
    managerApi.getCaseDisputes.mockResolvedValue({ items: [] });
    managerApi.getCaseNotes.mockResolvedValue({ items: [] });
    managerApi.getNextActions.mockResolvedValue({
      suggestions: [
        {
          rule_id: 'broken_promise_twice',
          priority: 'HIGH',
          action: 'Suggest a manager visit or reassignment',
          reason: 'Broken promise recorded twice or more.',
        },
      ],
      disclaimer: 'Suggestions are rule-based hints only. No automated action is taken.',
    });
    managerApi.setScoreOverride.mockResolvedValue({ id: 5, active: true });

    render(
      <AuthContext.Provider value={L2_AUTH}>
        <MemoryRouter>
          <CaseDrawer caseId={1} caseSummary={{ id: 1, case_reference: 'CASE-0001' }} onClose={vi.fn()} />
        </MemoryRouter>
      </AuthContext.Provider>,
    );

    expect(await screen.findByText('Suggest a manager visit or reassignment')).toBeInTheDocument();
    expect(screen.getByText('Broken promise recorded twice or more.')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Set score override' }));
    fireEvent.change(screen.getByLabelText('Override type'), { target: { value: 'score' } });
    fireEvent.change(screen.getByLabelText('New score (0 to 100)'), { target: { value: '95' } });
    fireEvent.change(screen.getByLabelText(/Reason \(required/i), { target: { value: 'short' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save override' }));
    expect(await screen.findByText(/Reason must be at least 10 characters/i)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/Reason \(required/i), {
      target: { value: 'Valid manager reason for priority increase' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Save override' }));
    expect(await screen.findByText(/at most 30 points/i)).toBeInTheDocument();
    expect(managerApi.setScoreOverride).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText('New score (0 to 100)'), { target: { value: '75' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save override' }));
    await waitFor(() => {
      expect(managerApi.setScoreOverride).toHaveBeenCalledWith('l2-token', 1, {
        new_score: 75,
        reason: 'Valid manager reason for priority increase',
        expires_in_days: 7,
      });
    });
  });

  it('shows Manager override marker in Cases table and read-only badge + next actions on agent detail', async () => {
    const activeOv = {
      id: 7,
      original_score: 40,
      override_score: 85,
      original_band: 'MEDIUM',
      override_band: 'HIGH',
      reason: 'Supervisor escalation after field call',
      created_by_name: 'L1 Manager Demo',
      expires_at: '2026-12-27T10:00:00Z',
      active: true,
    };

    managerApi.listCases.mockResolvedValue({
      total: 1,
      page: 1,
      page_size: 20,
      items: [
        {
          id: 1,
          case_reference: 'CASE-0001',
          masked_account: 'XXXX-0001',
          status: 'IN_PROGRESS',
          channel: 'FIELD',
          risk_score: 85,
          original_risk_score: 40,
          score_band: 'HIGH',
          active_override: activeOv,
          borrower_name: 'Ramesh Patil',
          city: 'Pune',
          overdue_amount: '48000.00',
          dpd: 92,
          updated_at: '2026-12-20T09:00:00Z',
        },
      ],
    });

    const { unmount } = render(
      <AuthContext.Provider value={L1_AUTH}>
        <MemoryRouter>
          <CasesPage />
        </MemoryRouter>
      </AuthContext.Provider>,
    );
    expect(await screen.findByText('Manager override')).toBeInTheDocument();
    expect(screen.getByText('Computed 40')).toBeInTheDocument();
    unmount();

    agentApi.getCaseDetail.mockResolvedValue({
      id: 1,
      status: 'IN_PROGRESS',
      channel: 'FIELD',
      risk_score: 85,
      original_risk_score: 40,
      score_band: 'HIGH',
      active_override: activeOv,
      reasons: ['DPD 92 days (+35)'],
      amount_due: '48000.00',
      amount_paid: '0.00',
      payment_summary: 'UNPAID',
      borrower: { full_name: 'Ramesh Patil', phone: '98XXXXX210', email: 'r*****@demo.invalid', address: 'Pune, 411030', city: 'Pune', state: 'Maharashtra', pin_code: '411030', preferred_language: 'mr', do_not_contact: false },
      account: { masked_account: 'XXXX-0001', loan_amount: '100000.00', emi_amount: '16000.00', overdue_amount: '48000.00', missed_emis: 3, dpd: 92, broken_promises: 2 },
      score_history: [],
    });
    agentApi.getCaseTimeline.mockResolvedValue({ items: [] });
    agentApi.getContactAttempts.mockResolvedValue({ items: [] });
    agentApi.getCasePayments.mockResolvedValue({ items: [] });
    agentApi.getCasePromises.mockResolvedValue({ items: [] });
    agentApi.getCaseDisputes.mockResolvedValue({ items: [] });
    agentApi.getCaseNotes.mockResolvedValue({ items: [] });
    agentApi.getNextActions.mockResolvedValue({
      suggestions: [
        {
          rule_id: 'hardship_note',
          priority: 'MEDIUM',
          action: 'Suggest a re-visit with a payment plan discussion',
          reason: 'Recent borrower note indicated hardship.',
        },
      ],
      disclaimer: 'Suggestions are rule-based hints only. No automated action is taken.',
    });

    const mockOffline = {
      isOnline: true,
      pendingItems: [],
      syncVersion: 0,
      queueAction: vi.fn(),
    };

    render(
      <AuthContext.Provider value={AGENT_AUTH}>
        <OfflineContext.Provider value={mockOffline}>
          <MemoryRouter initialEntries={['/agent/cases/1']}>
            <Routes>
              <Route path="/agent/cases/:id" element={<CaseDetailPage />} />
            </Routes>
          </MemoryRouter>
        </OfflineContext.Provider>
      </AuthContext.Provider>,
    );

    expect(await screen.findByText('Manager override')).toBeInTheDocument();
    expect(screen.getByText(/Supervisor escalation after field call/i)).toBeInTheDocument();
    expect(screen.getByText('Suggest a re-visit with a payment plan discussion')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Set score override/i })).not.toBeInTheDocument();
  });

  it('renders clean empty NextActionsList', () => {
    render(<NextActionsList suggestions={[]} />);
    expect(screen.getByText(/No follow-up suggestions for this case right now/i)).toBeInTheDocument();
  });
});
