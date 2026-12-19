import { useCallback, useEffect, useState } from 'react';
import { managerApi } from '../../api/client';
import { ApiErrorState } from '../../components/ApiErrorState';
import { AgeingBarChart, BreakdownBarList } from '../../components/Charts';
import { AlertIcon, RefreshIcon } from '../../components/Icons';
import { useAuth } from '../../context/AuthContext';
import {
  formatCaseChannel,
  formatDateTime,
  formatInr,
  formatPercent,
  formatStatus,
  pluralize,
} from '../../utils/format';

const ACTIVITY_LABELS = {
  VISIT: 'Visit check-in',
  PAYMENT_CONFIRMED: 'Payment confirmed',
  PROMISE_BROKEN: 'Promise broken',
  ESCALATION: 'Escalation',
  DISPUTE_RAISED: 'Dispute raised',
};

export function OverviewPage() {
  const { token, user } = useAuth();
  const canViewPortfolio = user?.role === 'L1_MANAGER' || user?.role === 'EXECUTIVE';
  const isExecutive = user?.role === 'EXECUTIVE';

  const [fromInput, setFromInput] = useState('');
  const [toInput, setToInput] = useState('');
  const [appliedRange, setAppliedRange] = useState({ from: '', to: '' });

  const [summary, setSummary] = useState(null);
  const [ageing, setAgeing] = useState(null);
  const [costData, setCostData] = useState(null);
  const [activity, setActivity] = useState([]);
  const [portfolio, setPortfolio] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [showFormula, setShowFormula] = useState(false);

  const loadOverview = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError('');
    try {
      const calls = [
        managerApi.getDashboardSummary(token, appliedRange),
        managerApi.getDashboardAgeing(token),
        managerApi.getCostPerRecovery(token),
        managerApi.getDashboardActivity(token, 20),
      ];
      if (canViewPortfolio) {
        calls.push(managerApi.getPortfolio(token));
      }
      const results = await Promise.all(calls);
      setSummary(results[0]);
      setAgeing(results[1]);
      setCostData(results[2]);
      setActivity(results[3]?.items || []);
      setPortfolio(canViewPortfolio ? results[4] : null);
    } catch (err) {
      setError(err.message || 'Unable to load dashboard overview.');
    } finally {
      setLoading(false);
    }
  }, [token, appliedRange, canViewPortfolio]);

  useEffect(() => {
    loadOverview();
  }, [loadOverview]);

  const handleApplyRange = (event) => {
    event.preventDefault();
    setAppliedRange({ from: fromInput, to: toInput });
  };

  const handleClearRange = () => {
    setFromInput('');
    setToInput('');
    setAppliedRange({ from: '', to: '' });
  };

  const statusItems = summary
    ? Object.entries(summary.cases_by_status || {})
        .filter(([, count]) => count > 0 || summary.total_cases === 0)
        .map(([key, count]) => ({
          key,
          label: formatStatus(key),
          count,
          tone:
            key === 'PAID' || key === 'CLOSED'
              ? 'success'
              : key === 'DISPUTED'
                ? 'warning'
                : 'accent',
        }))
    : [];

  const channelItems = summary
    ? Object.entries(summary.cases_by_channel || {}).map(([key, count]) => ({
        key,
        label: key === 'UNROUTED' ? 'Unrouted' : formatCaseChannel(key),
        count,
        tone: key === 'FIELD' ? 'accent' : key === 'DIGITAL' ? 'success' : 'muted',
      }))
    : [];

  return (
    <>
      <header className="mgr-page-head">
        <div className="mgr-page-head__text">
          <h1 className="mgr-page-title">Overview</h1>
          <p className="mgr-page-subtitle">
            Real portfolio metrics for your visible team. Only confirmed payments count as collected.
          </p>
        </div>
        <div className="mgr-page-actions">
          <button
            type="button"
            className="btn btn--secondary"
            onClick={loadOverview}
            disabled={loading}
          >
            <RefreshIcon size={16} />
            <span>Refresh</span>
          </button>
        </div>
      </header>

      <form className="mgr-filters" onSubmit={handleApplyRange} aria-label="Date range filter">
        <div className="mgr-filter-field">
          <label className="field__label" htmlFor="overview-from">Intake date from</label>
          <input
            id="overview-from"
            type="date"
            className="field__control num"
            value={fromInput}
            onChange={(e) => setFromInput(e.target.value)}
          />
        </div>
        <div className="mgr-filter-field">
          <label className="field__label" htmlFor="overview-to">Intake date to</label>
          <input
            id="overview-to"
            type="date"
            className="field__control num"
            value={toInput}
            onChange={(e) => setToInput(e.target.value)}
          />
        </div>
        <button type="submit" className="btn mgr-filter-clear">Apply range</button>
        {(appliedRange.from || appliedRange.to) && (
          <button type="button" className="btn btn--quiet mgr-filter-clear" onClick={handleClearRange}>
            Clear
          </button>
        )}
      </form>

      {loading && (
        <section className="mgr-panel mgr-panel--padded" role="status" aria-label="Loading overview">
          <div className="skeleton-stack">
            <div className="skeleton-row" />
            <div className="skeleton-card" />
            <div className="skeleton-row" />
          </div>
        </section>
      )}

      {!loading && error && (
        <ApiErrorState
          title="Could not load overview"
          message={error}
          onRetry={loadOverview}
        />
      )}

      {!loading && !error && summary && (
        <>
          <section className="mgr-stat-strip mgr-stat-strip--five" aria-label="Key performance metrics">
            <div className="mgr-stat">
              <span className="mgr-stat__value">
                {summary.collection_rate !== null
                  ? formatPercent(summary.collection_rate)
                  : 'No data'}
              </span>
              <span className="mgr-stat__label">Collection rate</span>
              <span className="mgr-stat__note">
                {summary.collection_rate_note || 'Confirmed vs intake overdue'}
              </span>
            </div>
            <div className="mgr-stat">
              <span className="mgr-stat__value">{formatInr(summary.total_overdue_amount)}</span>
              <span className="mgr-stat__label">Total overdue</span>
              <span className="mgr-stat__note num">{pluralize(summary.total_cases, 'total case')}</span>
            </div>
            <div className="mgr-stat">
              <span className="mgr-stat__value">{formatInr(summary.confirmed_collected_amount)}</span>
              <span className="mgr-stat__label">Confirmed collected</span>
              <span className="mgr-stat__note">CONFIRMED payments only</span>
            </div>
            <div className="mgr-stat">
              <span className="mgr-stat__value">{summary.open_cases}</span>
              <span className="mgr-stat__label">Open cases</span>
              <span className="mgr-stat__note num">
                {pluralize(summary.open_promises, 'open promise')}, {summary.broken_promises} broken, {pluralize(summary.open_disputes, 'dispute')}
              </span>
            </div>
            <div className="mgr-stat">
              <span className="mgr-stat__value">
                {costData?.cost_per_recovery !== null && costData?.cost_per_recovery !== undefined
                  ? formatInr(costData.cost_per_recovery)
                  : 'No data'}
              </span>
              <span className="mgr-stat__label">Cost per recovery</span>
              <button
                type="button"
                className="inline-link-btn"
                aria-expanded={showFormula}
                onClick={() => setShowFormula((prev) => !prev)}
              >
                {showFormula ? 'Hide formula' : 'Illustrative assumptions: view formula'}
              </button>
            </div>
          </section>

          {showFormula && costData && (
            <section className="mgr-panel mgr-panel--padded" aria-label="Cost per recovery formula">
              <div className="notice notice--warning" role="note">
                <span className="notice__icon"><AlertIcon size={16} /></span>
                <span>
                  {costData.assumptions_label}. Unit costs can be adjusted in Settings by L1 Managers and Executives.
                </span>
              </div>
              <p className="timeline-item__detail num">{costData.formula}</p>
              <dl className="kv-list">
                <div className="kv-item">
                  <dt>Visits</dt>
                  <dd className="num">
                    {costData.visits} x {formatInr(costData.cost_per_visit)} = {formatInr(costData.visit_cost_total)}
                  </dd>
                </div>
                <div className="kv-item">
                  <dt>Nudges sent</dt>
                  <dd className="num">
                    {costData.nudges_sent} x {formatInr(costData.cost_per_nudge)} = {formatInr(costData.nudge_cost_total)}
                  </dd>
                </div>
                <div className="kv-item">
                  <dt>Calls logged</dt>
                  <dd className="num">
                    {costData.calls} x {formatInr(costData.cost_per_call)} = {formatInr(costData.call_cost_total)}
                  </dd>
                </div>
                <div className="kv-item">
                  <dt>Total cost / Confirmed collected</dt>
                  <dd className="num">
                    {formatInr(costData.total_cost)} / {formatInr(costData.confirmed_collected)}
                  </dd>
                </div>
              </dl>
              {costData.reason && <p className="mgr-page-subtitle">{costData.reason}</p>}
            </section>
          )}

          <div className="overview-grid">
            <section className="mgr-panel mgr-panel--padded" aria-labelledby="ageing-heading">
              <div>
                <h2 id="ageing-heading" className="mgr-panel__title">DPD ageing breakdown</h2>
                <p className="mgr-page-subtitle">Overdue amount grouped by configured buckets ({ageing?.buckets_spec}).</p>
              </div>
              {ageing?.total_cases ? (
                <AgeingBarChart buckets={ageing.buckets} />
              ) : (
                <p className="empty-state__body">No cases in scope yet. Upload cases on Intake to populate ageing.</p>
              )}
            </section>

            <div className="form-stack">
              <section className="mgr-panel mgr-panel--padded" aria-labelledby="status-heading">
                <h2 id="status-heading" className="mgr-panel__title">Cases by status</h2>
                {summary.total_cases > 0 ? (
                  <BreakdownBarList
                    items={statusItems}
                    total={summary.total_cases}
                    label="Cases by status"
                  />
                ) : (
                  <p className="empty-state__body">No cases recorded yet.</p>
                )}
              </section>

              <section className="mgr-panel mgr-panel--padded" aria-labelledby="channel-heading">
                <h2 id="channel-heading" className="mgr-panel__title">Channel split</h2>
                {summary.total_cases > 0 ? (
                  <BreakdownBarList
                    items={channelItems}
                    total={summary.total_cases}
                    label="Cases by channel"
                  />
                ) : (
                  <p className="empty-state__body">No routed cases yet.</p>
                )}
              </section>
            </div>
          </div>

          {canViewPortfolio && portfolio && (
            <section className="mgr-panel" aria-labelledby="team-comp-heading">
              <div className="mgr-panel__head">
                <h2 id="team-comp-heading" className="mgr-panel__title">Team comparison</h2>
                <span className="mgr-panel__meta">Visible L2 manager teams</span>
              </div>
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th scope="col">Team</th>
                      <th scope="col" className="data-table__num">Agents</th>
                      <th scope="col" className="data-table__num">Cases</th>
                      <th scope="col" className="data-table__num">Open</th>
                      <th scope="col" className="data-table__num">Overdue</th>
                      <th scope="col" className="data-table__num">Collected</th>
                      <th scope="col" className="data-table__num">Rate</th>
                    </tr>
                  </thead>
                  <tbody>
                    {portfolio.by_team.map((row) => (
                      <tr key={row.label}>
                        <td className="data-table__primary">{row.label}</td>
                        <td className="data-table__num">{row.agent_count ?? 0}</td>
                        <td className="data-table__num">{row.case_count}</td>
                        <td className="data-table__num">{row.open_cases}</td>
                        <td className="data-table__num">{formatInr(row.overdue_amount)}</td>
                        <td className="data-table__num">{formatInr(row.confirmed_collected)}</td>
                        <td className="data-table__num">
                          {row.collection_rate !== null ? formatPercent(row.collection_rate) : 'No data'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          {isExecutive && portfolio && (
            <section className="mgr-panel" aria-labelledby="city-port-heading">
              <div className="mgr-panel__head">
                <h2 id="city-port-heading" className="mgr-panel__title">Portfolio by city</h2>
                <span className="mgr-panel__meta">Executive view</span>
              </div>
              {portfolio.by_city.length === 0 ? (
                <div className="empty-state">
                  <p className="empty-state__body">No city portfolio data yet.</p>
                </div>
              ) : (
                <div className="table-scroll">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th scope="col">City</th>
                        <th scope="col" className="data-table__num">Cases</th>
                        <th scope="col" className="data-table__num">Open</th>
                        <th scope="col" className="data-table__num">Overdue</th>
                        <th scope="col" className="data-table__num">Collected</th>
                        <th scope="col" className="data-table__num">Rate</th>
                      </tr>
                    </thead>
                    <tbody>
                      {portfolio.by_city.map((row) => (
                        <tr key={row.label}>
                          <td className="data-table__primary">{row.label}</td>
                          <td className="data-table__num">{row.case_count}</td>
                          <td className="data-table__num">{row.open_cases}</td>
                          <td className="data-table__num">{formatInr(row.overdue_amount)}</td>
                          <td className="data-table__num">{formatInr(row.confirmed_collected)}</td>
                          <td className="data-table__num">
                            {row.collection_rate !== null ? formatPercent(row.collection_rate) : 'No data'}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          )}

          <section className="mgr-panel" aria-labelledby="activity-heading">
            <div className="mgr-panel__head">
              <h2 id="activity-heading" className="mgr-panel__title">Recent activity</h2>
              <span className="mgr-panel__meta">First name and masked case reference only</span>
            </div>
            {activity.length === 0 ? (
              <div className="empty-state">
                <p className="empty-state__body">
                  No visits, confirmed payments, broken promises, or disputes recorded yet.
                </p>
              </div>
            ) : (
              <ul className="activity-feed">
                {activity.map((event) => (
                  <li key={event.id} className="activity-feed__item">
                    <div className="timeline-item__top">
                      <span className="timeline-item__title">
                        {ACTIVITY_LABELS[event.event_type] || event.event_type} ({event.case_reference})
                      </span>
                      <span className="timeline-item__time num">{formatDateTime(event.timestamp)}</span>
                    </div>
                    <p className="timeline-item__detail">
                      {event.borrower_first_name}: {event.summary}
                    </p>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}
    </>
  );
}
