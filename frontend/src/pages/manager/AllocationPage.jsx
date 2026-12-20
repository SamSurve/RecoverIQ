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
import { useT } from '../../i18n';
import { translateApiError } from '../../i18n/errorMap';
import { formatInr, formatUnassignedReason } from '../../utils/format';
import { formatCaseReference } from '../../utils/masking';

export function AllocationPage() {
  const { token } = useAuth();
  const { t, lang } = useT();

  const [workload, setWorkload] = useState(null);
  const [unassigned, setUnassigned] = useState([]);
  const [agents, setAgents] = useState([]);
  const [isProduction, setIsProduction] = useState(true);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const [confirmAction, setConfirmAction] = useState(null);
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
      setError(translateApiError(err, t, 'allocation.loadError'));
    } finally {
      setLoading(false);
    }
  }, [token, t]);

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
      setActionError(translateApiError(err, t, 'allocation.runError'));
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
      setActionError(translateApiError(err, t, 'allocation.nudgeError'));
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
          <h1 className="mgr-page-title">{t('allocation.title')}</h1>
          <p className="mgr-page-subtitle">
            {t('allocation.subtitle')}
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
            <span>{t('common.refresh')}</span>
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
            <span>{runningNudges ? t('allocation.sendingNudges') : t('allocation.sendNudges')}</span>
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
            <span>{runningAlloc ? t('allocation.runningAllocation') : t('allocation.runAllocation')}</span>
          </button>
        </div>
      </header>

      {showDemoTimeOverride && (
        <section className="mgr-panel mgr-panel--padded" aria-label={t('allocation.demoOverrideAria')}>
          <div className="field">
            <label className="field__label" htmlFor="nudge-demo-at">
              {t('allocation.demoOverrideLabel')}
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
              {t('allocation.demoOverrideHelp')}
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
        <section className="form-stack" aria-label={t('allocation.runFinished')}>
          <div className="notice notice--success" role="status">
            <span className="notice__icon"><CheckCircleIcon size={16} /></span>
            <span>{t('allocation.runFinished')}</span>
          </div>
          <div className="mgr-stat-strip">
            <div className="mgr-stat">
              <span className="mgr-stat__value">{allocResult.routed_field}</span>
              <span className="mgr-stat__label">{t('allocation.routedField')}</span>
            </div>
            <div className="mgr-stat">
              <span className="mgr-stat__value">{allocResult.routed_digital}</span>
              <span className="mgr-stat__label">{t('allocation.routedDigital')}</span>
            </div>
            <div className="mgr-stat">
              <span className="mgr-stat__value">{allocResult.allocated}</span>
              <span className="mgr-stat__label">{t('allocation.allocated')}</span>
            </div>
            <div className="mgr-stat">
              <span className="mgr-stat__value">{allocResult.unassigned?.length || 0}</span>
              <span className="mgr-stat__label">{t('allocation.unassigned')}</span>
            </div>
          </div>
          {allocResult.unassigned?.length > 0 && (
            <div className="notice notice--warning" role="status">
              <span className="notice__icon"><AlertIcon size={16} /></span>
              <span>
                {t('allocation.unassignedCasesList', {
                  list: allocResult.unassigned
                    .map(
                      (item) =>
                        `${formatCaseReference(item.case_id)} (${formatUnassignedReason(item.reason)})`,
                    )
                    .join(', '),
                })}
              </span>
            </div>
          )}
        </section>
      )}

      {nudgeResult && (
        <section className="form-stack" aria-label={t('allocation.sendNudges')}>
          <div className="notice notice--success" role="status">
            <span className="notice__icon"><CheckCircleIcon size={16} /></span>
            <span>
              {t('allocation.nudgesEvaluated', { count: t('common.caseCount', { count: nudgeResult.evaluated }) })}
            </span>
          </div>
          <div className="mgr-stat-strip">
            <div className="mgr-stat">
              <span className="mgr-stat__value">{nudgeResult.sent}</span>
              <span className="mgr-stat__label">{t('allocation.sentMock')}</span>
            </div>
            <div className="mgr-stat">
              <span className="mgr-stat__value">{nudgeResult.blocked_quiet_hours}</span>
              <span className="mgr-stat__label">{t('allocation.blockedQuiet')}</span>
            </div>
            <div className="mgr-stat">
              <span className="mgr-stat__value">{nudgeResult.blocked_frequency_cap}</span>
              <span className="mgr-stat__label">{t('allocation.blockedCap')}</span>
            </div>
            <div className="mgr-stat">
              <span className="mgr-stat__value">{nudgeResult.skipped}</span>
              <span className="mgr-stat__label">{t('allocation.skipped')}</span>
            </div>
          </div>
        </section>
      )}

      {loading && (
        <section className="mgr-panel mgr-panel--padded" role="status" aria-label={t('common.loading')}>
          <div className="skeleton-stack">
            <div className="skeleton-row" />
            <div className="skeleton-row" />
            <div className="skeleton-row" />
          </div>
        </section>
      )}

      {!loading && error && (
        <ApiErrorState
          title={t('allocation.loadErrorTitle')}
          message={error}
          onRetry={loadData}
        />
      )}

      {!loading && !error && (
        <>
          <section className="mgr-panel" aria-labelledby="workload-heading">
            <div className="mgr-panel__head">
              <h2 id="workload-heading" className="mgr-panel__title">{t('allocation.workloadHeading')}</h2>
              <span className="mgr-panel__meta num">
                {t('allocation.capacityLimit', { max: workload?.max_cases_per_agent ?? 25 })}
              </span>
            </div>

            {!workload?.agents?.length ? (
              <div className="empty-state">
                <p className="empty-state__title">{t('allocation.noAgentsTitle')}</p>
                <p className="empty-state__body">{t('allocation.noAgentsBody')}</p>
              </div>
            ) : (
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th scope="col">{t('allocation.colAgent')}</th>
                      <th scope="col">{t('allocation.colWorkload')}</th>
                      <th scope="col">{t('allocation.colPins')}</th>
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
              <h2 id="unassigned-heading" className="mgr-panel__title">{t('allocation.unassignedHeading')}</h2>
              <span className="mgr-panel__meta num">{t('allocation.unassignedCount', { count: unassigned.length })}</span>
            </div>

            {unassigned.length === 0 ? (
              <div className="empty-state">
                <p className="empty-state__title">{t('allocation.noUnassignedTitle')}</p>
                <p className="empty-state__body">
                  {t('allocation.noUnassignedBody')}
                </p>
              </div>
            ) : (
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th scope="col">{t('cases.colCaseRef')}</th>
                      <th scope="col">{t('allocation.colCityPin')}</th>
                      <th scope="col" className="data-table__num">{t('cases.colOverdue')}</th>
                      <th scope="col" className="data-table__num">{t('cases.colDpd')}</th>
                      <th scope="col" className="data-table__num">{t('cases.colRisk')}</th>
                      <th scope="col">{t('intake.colReason')}</th>
                      <th scope="col">{t('allocation.colActions')}</th>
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
                          <td className="data-table__num">{formatInr(item.overdue_amount, lang)}</td>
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
                                {t('allocation.reassign')}
                              </button>
                              <button
                                type="button"
                                className="btn btn--quiet"
                                onClick={() => setHistoryTarget(item)}
                              >
                                <HistoryIcon size={15} />
                                <span>{t('allocation.history')}</span>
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
        title={t('allocation.confirmAllocTitle')}
        description={t('allocation.confirmAllocDesc')}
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
            {t('common.cancel')}
          </button>
          <button
            type="button"
            className="btn"
            disabled={runningAlloc}
            aria-busy={runningAlloc}
            onClick={handleRunAllocation}
          >
            {runningAlloc && <span className="spinner" aria-hidden="true" />}
            <span>{runningAlloc ? t('allocation.runningAllocation') : t('allocation.confirmAllocBtn')}</span>
          </button>
        </div>
      </ModalDialog>

      <ModalDialog
        open={confirmAction === 'nudges'}
        title={t('allocation.confirmNudgesTitle')}
        description={t('allocation.confirmNudgesDesc')}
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
            {t('common.cancel')}
          </button>
          <button
            type="button"
            className="btn"
            disabled={runningNudges}
            aria-busy={runningNudges}
            onClick={handleRunNudges}
          >
            {runningNudges && <span className="spinner" aria-hidden="true" />}
            <span>{runningNudges ? t('allocation.sendingNudges') : t('allocation.confirmNudgesBtn')}</span>
          </button>
        </div>
      </ModalDialog>

      <ReassignDialog
        caseItem={reassignTarget}
        agents={agents}
        onClose={() => setReassignTarget(null)}
        onReassigned={async (res, chosenAgent) => {
          setActionMessage(
            t('allocation.reassignedMsg', {
              ref: formatCaseReference(res?.case_id),
              name: chosenAgent.full_name,
            }),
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
