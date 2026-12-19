import { useCallback, useEffect, useRef, useState } from 'react';
import { managerApi } from '../../api/client';
import { AllocationHistoryDialog } from '../../components/AllocationHistoryDialog';
import { ApiErrorState } from '../../components/ApiErrorState';
import {
  AlertIcon,
  CheckCircleIcon,
  HistoryIcon,
  RefreshIcon,
  RouteIcon,
  SendIcon,
} from '../../components/Icons';
import { ModalDialog } from '../../components/ModalDialog';
import { ReassignDialog } from '../../components/ReassignDialog';
import { UnassignedReasonChip } from '../../components/StatusChip';
import { useAuth } from '../../context/AuthContext';
import { formatInr, formatUnassignedReason, pluralize } from '../../utils/format';
import { formatCaseReference } from '../../utils/masking';

export function AllocationPage() {
  const { token } = useAuth();

  const [workload, setWorkload] = useState(null);
  const [unassigned, setUnassigned] = useState([]);
  const [agents, setAgents] = useState([]);
  const [isProduction, setIsProduction] = useState(true);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const [confirmAction, setConfirmAction] = useState(null); // 'allocate' | 'nudges' | null
  const [runningAlloc, setRunningAlloc] = useState(false);
  const [runningNudges, setRunningNudges] = useState(false);
  const [demoAt, setDemoAt] = useState('');
  const [allocResult, setAllocResult] = useState(null);
  const [nudgeResult, setNudgeResult] = useState(null);
  const [actionError, setActionError] = useState('');
  const [actionMessage, setActionMessage] = useState('');

  const [reassignTarget, setReassignTarget] = useState(null);
  const [historyTarget, setHistoryTarget] = useState(null);

  const allocLockRef = useRef(false);
  const nudgeLockRef = useRef(false);

  const loadData = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError('');
    try {
      const [workloadRes, unassignedRes, agentsRes, settingsRes] = await Promise.all([
        managerApi.getWorkload(token),
        managerApi.getUnassigned(token),
        managerApi.listAgents(token),
        managerApi.getSettings(token),
      ]);
      setWorkload(workloadRes);
      setUnassigned(unassignedRes?.items || []);
      setAgents(agentsRes?.items || []);
      setIsProduction(settingsRes?.is_production !== false);
    } catch (err) {
      setError(err.message || 'Unable to load allocation data.');
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleRunAllocation = async () => {
    if (allocLockRef.current) return;
    allocLockRef.current = true;
    setRunningAlloc(true);
    setActionError('');
    setActionMessage('');
    try {
      const summary = await managerApi.runAllocation(token);
      setAllocResult(summary);
      setConfirmAction(null);
      await loadData();
    } catch (err) {
      setActionError(err.message || 'Allocation run failed.');
      setConfirmAction(null);
    } finally {
      allocLockRef.current = false;
      setRunningAlloc(false);
    }
  };

  const handleRunNudges = async () => {
    if (nudgeLockRef.current) return;
    nudgeLockRef.current = true;
    setRunningNudges(true);
    setActionError('');
    setActionMessage('');
    try {
      const payload = {};
      if (import.meta.env.DEV && !isProduction && demoAt.trim()) {
        payload.at = demoAt.trim();
      }
      const summary = await managerApi.runNudges(token, payload);
      setNudgeResult(summary);
      setConfirmAction(null);
    } catch (err) {
      setActionError(err.message || 'Nudge run failed.');
      setConfirmAction(null);
    } finally {
      nudgeLockRef.current = false;
      setRunningNudges(false);
    }
  };

  const showDemoTimeOverride = import.meta.env.DEV && !isProduction;
  const bucketLabels = (() => {
    const keys = new Set();
    (workload?.agents || []).forEach((agent) => {
      Object.keys(agent.dpd_buckets || {}).forEach((label) => keys.add(label));
    });
    return Array.from(keys);
  })();

  return (
    <>
      <header className="mgr-page-head">
        <div className="mgr-page-head__text">
          <h1 className="mgr-page-title">Allocation</h1>
          <p className="mgr-page-subtitle">
            Route unrouted cases, balance field workloads by pin code, resolve unassigned cases, and trigger mock digital nudges.
          </p>
        </div>
        <div className="mgr-page-actions">
          <button
            type="button"
            className="btn btn--secondary"
            onClick={loadData}
            disabled={loading || runningAlloc || runningNudges}
          >
            <RefreshIcon size={16} />
            <span>Refresh</span>
          </button>
          <button
            type="button"
            className="btn btn--secondary"
            disabled={loading || runningAlloc || runningNudges}
            aria-busy={runningNudges}
            onClick={() => {
              setActionError('');
              setConfirmAction('nudges');
            }}
          >
            {runningNudges ? <span className="spinner" aria-hidden="true" /> : <SendIcon size={16} />}
            <span>{runningNudges ? 'Sending nudges…' : 'Send nudges now'}</span>
          </button>
          <button
            type="button"
            className="btn"
            disabled={loading || runningAlloc || runningNudges}
            aria-busy={runningAlloc}
            onClick={() => {
              setActionError('');
              setConfirmAction('allocate');
            }}
          >
            {runningAlloc ? <span className="spinner" aria-hidden="true" /> : <RouteIcon size={16} />}
            <span>{runningAlloc ? 'Running allocation…' : 'Run allocation'}</span>
          </button>
        </div>
      </header>

      {showDemoTimeOverride && (
        <section className="mgr-panel mgr-panel--padded" aria-label="Development time override">
          <div className="field">
            <label className="field__label" htmlFor="nudge-demo-at">
              Demo time override for nudges (development only)
            </label>
            <input
              id="nudge-demo-at"
              type="text"
              className="field__control num"
              placeholder="2026-12-19T21:00:00+05:30"
              value={demoAt}
              onChange={(e) => setDemoAt(e.target.value)}
            />
            <span className="field__helper">
              Optional ISO timestamp sent as &quot;at&quot; to POST /nudges/run to test quiet hours. Excluded from production builds.
            </span>
          </div>
        </section>
      )}

      {actionError && (
        <div className="notice notice--error" role="alert">
          <span className="notice__icon"><AlertIcon size={16} /></span>
          <span>{actionError}</span>
        </div>
      )}

      {actionMessage && (
        <div className="notice notice--success" role="status">
          <span className="notice__icon"><CheckCircleIcon size={16} /></span>
          <span>{actionMessage}</span>
        </div>
      )}

      {allocResult && (
        <section className="form-stack" aria-label="Allocation run summary">
          <div className="notice notice--success" role="status">
            <span className="notice__icon"><CheckCircleIcon size={16} /></span>
            <span>Allocation run finished.</span>
          </div>
          <div className="mgr-stat-strip">
            <div className="mgr-stat">
              <span className="mgr-stat__value">{allocResult.routed_field}</span>
              <span className="mgr-stat__label">Routed to field</span>
            </div>
            <div className="mgr-stat">
              <span className="mgr-stat__value">{allocResult.routed_digital}</span>
              <span className="mgr-stat__label">Routed to digital</span>
            </div>
            <div className="mgr-stat">
              <span className="mgr-stat__value">{allocResult.allocated}</span>
              <span className="mgr-stat__label">Allocated</span>
            </div>
            <div className="mgr-stat">
              <span className="mgr-stat__value">{allocResult.unassigned?.length || 0}</span>
              <span className="mgr-stat__label">Unassigned</span>
            </div>
          </div>
          {allocResult.unassigned?.length > 0 && (
            <div className="notice notice--warning" role="status">
              <span className="notice__icon"><AlertIcon size={16} /></span>
              <span>
                Unassigned cases:{' '}
                {allocResult.unassigned
                  .map(
                    (item) =>
                      `${formatCaseReference(item.case_id)} (${formatUnassignedReason(item.reason)})`,
                  )
                  .join(', ')}
              </span>
            </div>
          )}
        </section>
      )}

      {nudgeResult && (
        <section className="form-stack" aria-label="Nudge run summary">
          <div className="notice notice--success" role="status">
            <span className="notice__icon"><CheckCircleIcon size={16} /></span>
            <span>
              Mock digital nudges evaluated ({pluralize(nudgeResult.evaluated, 'case')}). Quiet hours and frequency caps were enforced.
            </span>
          </div>
          <div className="mgr-stat-strip">
            <div className="mgr-stat">
              <span className="mgr-stat__value">{nudgeResult.sent}</span>
              <span className="mgr-stat__label">Sent (MOCK)</span>
            </div>
            <div className="mgr-stat">
              <span className="mgr-stat__value">{nudgeResult.blocked_quiet_hours}</span>
              <span className="mgr-stat__label">Blocked: quiet hours</span>
            </div>
            <div className="mgr-stat">
              <span className="mgr-stat__value">{nudgeResult.blocked_frequency_cap}</span>
              <span className="mgr-stat__label">Blocked: frequency cap</span>
            </div>
            <div className="mgr-stat">
              <span className="mgr-stat__value">{nudgeResult.skipped}</span>
              <span className="mgr-stat__label">Skipped</span>
            </div>
          </div>
        </section>
      )}

      {loading && (
        <section className="mgr-panel mgr-panel--padded" role="status" aria-label="Loading allocation data">
          <div className="skeleton-stack">
            <div className="skeleton-row" />
            <div className="skeleton-row" />
            <div className="skeleton-row" />
          </div>
        </section>
      )}

      {!loading && error && (
        <ApiErrorState
          title="Could not load allocation view"
          message={error}
          onRetry={loadData}
        />
      )}

      {!loading && !error && (
        <>
          <section className="mgr-panel" aria-labelledby="workload-heading">
            <div className="mgr-panel__head">
              <h2 id="workload-heading" className="mgr-panel__title">Agent workload</h2>
              <span className="mgr-panel__meta num">
                Capacity limit: {workload?.max_cases_per_agent ?? 25} open cases per agent
              </span>
            </div>

            {!workload?.agents?.length ? (
              <div className="empty-state">
                <p className="empty-state__title">No active field agents in your scope</p>
                <p className="empty-state__body">Active agents assigned to your team appear here.</p>
              </div>
            ) : (
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th scope="col">Agent</th>
                      <th scope="col">Workload</th>
                      <th scope="col">Pin codes</th>
                      {bucketLabels.map((bucket) => (
                        <th key={bucket} scope="col" className="data-table__num">
                          DPD {bucket}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {workload.agents.map((agent) => {
                      const pct = Math.max(0, Math.min(100, Number(agent.utilization_pct) || 0));
                      const fillClass =
                        pct >= 100
                          ? 'workload-fill workload-fill--full'
                          : pct >= 80
                            ? 'workload-fill workload-fill--warn'
                            : 'workload-fill';
                      return (
                        <tr key={agent.agent_id}>
                          <td>
                            <span className="data-table__primary">{agent.full_name}</span>
                            <span className="data-table__secondary">{agent.username}</span>
                          </td>
                          <td>
                            <div className="workload-cell">
                              <span className="num">
                                {agent.open_cases} / {agent.capacity} ({pct.toFixed(0)}%)
                              </span>
                              <div
                                className="workload-track"
                                role="progressbar"
                                aria-valuenow={agent.open_cases}
                                aria-valuemin={0}
                                aria-valuemax={agent.capacity}
                                aria-label={`${agent.full_name} open cases`}
                              >
                                <div className={fillClass} style={{ width: `${pct}%` }} />
                              </div>
                            </div>
                          </td>
                          <td>
                            <div className="pin-chips">
                              {(agent.pin_codes || []).map((pin) => (
                                <span key={pin} className="pin-tag">{pin}</span>
                              ))}
                            </div>
                          </td>
                          {bucketLabels.map((bucket) => (
                            <td key={bucket} className="data-table__num">
                              {agent.dpd_buckets?.[bucket] ?? 0}
                            </td>
                          ))}
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="mgr-panel" aria-labelledby="unassigned-heading">
            <div className="mgr-panel__head">
              <h2 id="unassigned-heading" className="mgr-panel__title">Unassigned field queue</h2>
              <span className="mgr-panel__meta num">{unassigned.length} unassigned</span>
            </div>

            {unassigned.length === 0 ? (
              <div className="empty-state">
                <p className="empty-state__title">No unassigned field cases</p>
                <p className="empty-state__body">
                  Every routed field case currently has an agent, or no new cases are waiting.
                </p>
              </div>
            ) : (
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th scope="col">Case reference</th>
                      <th scope="col">City and pin</th>
                      <th scope="col" className="data-table__num">Overdue</th>
                      <th scope="col" className="data-table__num">DPD</th>
                      <th scope="col" className="data-table__num">Risk</th>
                      <th scope="col">Reason</th>
                      <th scope="col">Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {unassigned.map((item) => {
                      const caseRef = formatCaseReference(item.case_id);
                      return (
                        <tr key={item.case_id}>
                          <td className="data-table__primary num">{caseRef}</td>
                          <td>
                            <span>{item.city}</span>
                            <span className="data-table__secondary num">{item.pin_code}</span>
                          </td>
                          <td className="data-table__num">{formatInr(item.overdue_amount)}</td>
                          <td className="data-table__num">{item.dpd} ({item.dpd_bucket})</td>
                          <td className="data-table__num">{item.risk_score ?? '-'}</td>
                          <td>
                            <UnassignedReasonChip reason={item.reason} />
                          </td>
                          <td>
                            <div className="data-table__actions">
                              <button
                                type="button"
                                className="btn btn--secondary"
                                onClick={() => setReassignTarget(item)}
                              >
                                Reassign
                              </button>
                              <button
                                type="button"
                                className="btn btn--quiet"
                                onClick={() => setHistoryTarget(item)}
                              >
                                <HistoryIcon size={15} />
                                <span>History</span>
                              </button>
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}

      <ModalDialog
        open={confirmAction === 'allocate'}
        title="Confirm allocation run"
        description="Routes all NEW unrouted cases to Field or Digital and assigns Field cases by pin code and workload."
        onClose={() => setConfirmAction(null)}
        busy={runningAlloc}
      >
        <div className="modal-actions">
          <button
            type="button"
            className="btn btn--secondary"
            disabled={runningAlloc}
            onClick={() => setConfirmAction(null)}
          >
            Cancel
          </button>
          <button
            type="button"
            className="btn"
            disabled={runningAlloc}
            aria-busy={runningAlloc}
            onClick={handleRunAllocation}
          >
            {runningAlloc && <span className="spinner" aria-hidden="true" />}
            <span>{runningAlloc ? 'Running allocation…' : 'Confirm run allocation'}</span>
          </button>
        </div>
      </ModalDialog>

      <ModalDialog
        open={confirmAction === 'nudges'}
        title="Confirm sending mock nudges"
        description="Evaluates quiet hours and weekly frequency caps across open Digital cases and sends MOCK payment link nudges."
        onClose={() => setConfirmAction(null)}
        busy={runningNudges}
      >
        <div className="modal-actions">
          <button
            type="button"
            className="btn btn--secondary"
            disabled={runningNudges}
            onClick={() => setConfirmAction(null)}
          >
            Cancel
          </button>
          <button
            type="button"
            className="btn"
            disabled={runningNudges}
            aria-busy={runningNudges}
            onClick={handleRunNudges}
          >
            {runningNudges && <span className="spinner" aria-hidden="true" />}
            <span>{runningNudges ? 'Sending nudges…' : 'Confirm send nudges'}</span>
          </button>
        </div>
      </ModalDialog>

      <ReassignDialog
        caseItem={reassignTarget}
        agents={agents}
        onClose={() => setReassignTarget(null)}
        onReassigned={async (res, chosenAgent) => {
          setActionMessage(
            `Reassigned ${formatCaseReference(res?.case_id)} to ${chosenAgent.full_name}.`,
          );
          await loadData();
        }}
      />

      <AllocationHistoryDialog
        caseItem={historyTarget}
        onClose={() => setHistoryTarget(null)}
      />
    </>
  );
}
