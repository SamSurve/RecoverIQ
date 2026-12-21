import { useCallback, useEffect, useState } from 'react';
import { managerApi } from '../../api/client';
import { ApiErrorState } from '../../components/ApiErrorState';
import { AgeingBarChart, BreakdownBarList } from '../../components/Charts';
import { AlertIcon, RefreshIcon } from '../../components/Icons';
import { useAuth } from '../../context/AuthContext';
import { useT } from '../../i18n';
import { translateApiError } from '../../i18n/errorMap';
import {
  formatCaseChannel,
  formatDateTime,
  formatInr,
  formatPercent,
  formatStatus,
  pluralize,
} from '../../utils/format';

const ACTIVITY_LABEL_KEYS = {
  VISIT: 'overview.activityLabels.VISIT',
  PAYMENT_CONFIRMED: 'overview.activityLabels.PAYMENT_CONFIRMED',
  PROMISE_BROKEN: 'overview.activityLabels.PROMISE_BROKEN',
  ESCALATION: 'overview.activityLabels.ESCALATION',
  DISPUTE_RAISED: 'overview.activityLabels.DISPUTE_RAISED',
};

export function OverviewPage() {
  const { token, user } = useAuth();
  const { t, lang } = useT();
  const canViewPortfolio = user?.role === 'L1_MANAGER' || user?.role === 'EXECUTIVE';
  const isExecutive = user?.role === 'EXECUTIVE';

  const [fromInput, setFromInput] = useState('');
  const [toInput, setToInput] = useState('');
  const [branchInput, setBranchInput] = useState('');
  const [regionInput, setRegionInput] = useState('');
  const [portfolioInput, setPortfolioInput] = useState('');
  const [appliedRange, setAppliedRange] = useState({
    from: '',
    to: '',
    branch: '',
    region: '',
    portfolioCode: '',
  });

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
        managerApi.getDashboardAgeing(token, {
          branch: appliedRange.branch,
          region: appliedRange.region,
          portfolioCode: appliedRange.portfolioCode,
        }),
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
      setError(translateApiError(err, t, 'overview.loadError'));
    } finally {
      setLoading(false);
    }
  }, [token, appliedRange, canViewPortfolio, t]);

  useEffect(() => {
    loadOverview();
  }, [loadOverview]);

  const handleApplyRange = (event) => {
    event.preventDefault();
    setAppliedRange({
      from: fromInput,
      to: toInput,
      branch: branchInput.trim(),
      region: regionInput.trim(),
      portfolioCode: portfolioInput.trim(),
    });
  };

  const handleClearRange = () => {
    setFromInput('');
    setToInput('');
    setBranchInput('');
    setRegionInput('');
    setPortfolioInput('');
    setAppliedRange({ from: '', to: '', branch: '', region: '', portfolioCode: '' });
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
        label: key === 'UNROUTED' ? t('status.caseChannel.UNROUTED') : formatCaseChannel(key),
        count,
        tone: key === 'FIELD' ? 'accent' : key === 'DIGITAL' ? 'success' : 'muted',
      }))
    : [];

  return (
    <>
      <header className="mgr-page-head">
        <div className="mgr-page-head__text">
          <h1 className="mgr-page-title">{t('overview.title')}</h1>
          <p className="mgr-page-subtitle">
            {t('overview.subtitle')}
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
            <span>{t('common.refresh')}</span>
          </button>
        </div>
      </header>

      <form className="mgr-filters" onSubmit={handleApplyRange} aria-label={t('overview.dateRangeAria')}>
        <div className="mgr-filter-field">
          <label className="field__label" htmlFor="overview-from">{t('overview.intakeFrom')}</label>
          <input
            id="overview-from"
            type="date"
            className="field__control num"
            value={fromInput}
            onChange={(e) => setFromInput(e.target.value)}
          />
        </div>
        <div className="mgr-filter-field">
          <label className="field__label" htmlFor="overview-to">{t('overview.intakeTo')}</label>
          <input
            id="overview-to"
            type="date"
            className="field__control num"
            value={toInput}
            onChange={(e) => setToInput(e.target.value)}
          />
        </div>
        <div className="mgr-filter-field">
          <label className="field__label" htmlFor="overview-branch">{t('cases.branch')}</label>
          <input
            id="overview-branch"
            type="text"
            className="field__control"
            placeholder={t('cases.branchPlaceholder')}
            maxLength={80}
            value={branchInput}
            onChange={(e) => setBranchInput(e.target.value)}
          />
        </div>
        <div className="mgr-filter-field">
          <label className="field__label" htmlFor="overview-region">{t('cases.region')}</label>
          <input
            id="overview-region"
            type="text"
            className="field__control"
            placeholder={t('cases.regionPlaceholder')}
            maxLength={80}
            value={regionInput}
            onChange={(e) => setRegionInput(e.target.value)}
          />
        </div>
        <div className="mgr-filter-field">
          <label className="field__label" htmlFor="overview-portfolio">{t('cases.portfolioCode')}</label>
          <input
            id="overview-portfolio"
            type="text"
            className="field__control"
            placeholder={t('cases.portfolioPlaceholder')}
            maxLength={64}
            value={portfolioInput}
            onChange={(e) => setPortfolioInput(e.target.value)}
          />
        </div>
        <button type="submit" className="btn mgr-filter-clear">{t('overview.applyRange')}</button>
        {(appliedRange.from || appliedRange.to || appliedRange.branch || appliedRange.region || appliedRange.portfolioCode) && (
          <button type="button" className="btn btn--quiet mgr-filter-clear" onClick={handleClearRange}>
            {t('common.clear')}
          </button>
        )}
      </form>

      {loading && (
        <section className="mgr-panel mgr-panel--padded" role="status" aria-label={t('overview.loading')}>
          <div className="skeleton-stack">
            <div className="skeleton-row" />
            <div className="skeleton-card" />
            <div className="skeleton-row" />
          </div>
        </section>
      )}

      {!loading && error && (
        <ApiErrorState
          title={t('overview.loadErrorTitle')}
          message={error}
          onRetry={loadOverview}
        />
      )}

      {!loading && !error && summary && (
        <>
          <section className="mgr-stat-strip mgr-stat-strip--five" aria-label={t('overview.kpisAria')}>
            <div className="mgr-stat">
              <span className="mgr-stat__value">
                {summary.collection_rate !== null
                  ? formatPercent(summary.collection_rate, lang)
                  : t('common.noData')}
              </span>
              <span className="mgr-stat__label">{t('overview.collectionRate')}</span>
              <span className="mgr-stat__note">
                {summary.collection_rate_note || t('overview.collectionRateNote')}
              </span>
            </div>
            <div className="mgr-stat">
              <span className="mgr-stat__value">{formatInr(summary.total_overdue_amount, lang)}</span>
              <span className="mgr-stat__label">{t('overview.totalOverdue')}</span>
              <span className="mgr-stat__note num">{pluralize(summary.total_cases, 'total case')}</span>
            </div>
            <div className="mgr-stat">
              <span className="mgr-stat__value">{formatInr(summary.confirmed_collected_amount, lang)}</span>
              <span className="mgr-stat__label">{t('overview.confirmedCollected')}</span>
              <span className="mgr-stat__note">{t('overview.confirmedOnly')}</span>
            </div>
            <div className="mgr-stat">
              <span className="mgr-stat__value">{summary.open_cases}</span>
              <span className="mgr-stat__label">{t('overview.openCases')}</span>
              <span className="mgr-stat__note num">
                {pluralize(summary.open_promises, 'open promise')}, {summary.broken_promises} broken, {pluralize(summary.open_disputes, 'dispute')}
              </span>
            </div>
            <div className="mgr-stat">
              <span className="mgr-stat__value">
                {costData?.cost_per_recovery !== null && costData?.cost_per_recovery !== undefined
                  ? formatInr(costData.cost_per_recovery, lang)
                  : t('common.noData')}
              </span>
              <span className="mgr-stat__label">{t('overview.costPerRecovery')}</span>
              <button
                type="button"
                className="inline-link-btn"
                aria-expanded={showFormula}
                onClick={() => setShowFormula((prev) => !prev)}
              >
                {showFormula ? t('overview.hideFormula') : t('overview.viewFormula')}
              </button>
            </div>
          </section>

          {showFormula && costData && (
            <section className="mgr-panel mgr-panel--padded" aria-label={t('overview.formulaAria')}>
              <div className="notice notice--warning" role="note">
                <span className="notice__icon"><AlertIcon size={16} /></span>
                <span>
                  {costData.assumptions_label}. {t('overview.formulaUnitHelp')}
                </span>
              </div>
              <p className="timeline-item__detail num">{costData.formula}</p>
              <dl className="kv-list">
                <div className="kv-item">
                  <dt>{t('overview.visits')}</dt>
                  <dd className="num">
                    {costData.visits} x {formatInr(costData.cost_per_visit, lang)} = {formatInr(costData.visit_cost_total, lang)}
                  </dd>
                </div>
                <div className="kv-item">
                  <dt>{t('overview.nudgesSent')}</dt>
                  <dd className="num">
                    {costData.nudges_sent} x {formatInr(costData.cost_per_nudge, lang)} = {formatInr(costData.nudge_cost_total, lang)}
                  </dd>
                </div>
                <div className="kv-item">
                  <dt>{t('overview.callsLogged')}</dt>
                  <dd className="num">
                    {costData.calls} x {formatInr(costData.cost_per_call, lang)} = {formatInr(costData.call_cost_total, lang)}
                  </dd>
                </div>
                <div className="kv-item">
                  <dt>{t('overview.totalCostCollected')}</dt>
                  <dd className="num">
                    {formatInr(costData.total_cost, lang)} / {formatInr(costData.confirmed_collected, lang)}
                  </dd>
                </div>
              </dl>
              {costData.reason && <p className="mgr-page-subtitle">{costData.reason}</p>}
            </section>
          )}

          <div className="overview-grid">
            <section className="mgr-panel mgr-panel--padded" aria-labelledby="ageing-heading">
              <div>
                <h2 id="ageing-heading" className="mgr-panel__title">{t('overview.ageingHeading')}</h2>
                <p className="mgr-page-subtitle">{t('overview.ageingSub', { spec: ageing?.buckets_spec || '' })}</p>
              </div>
              {ageing?.total_cases ? (
                <AgeingBarChart buckets={ageing.buckets} />
              ) : (
                <p className="empty-state__body">{t('overview.ageingEmpty')}</p>
              )}
            </section>

            <div className="form-stack">
              <section className="mgr-panel mgr-panel--padded" aria-labelledby="status-heading">
                <h2 id="status-heading" className="mgr-panel__title">{t('overview.statusHeading')}</h2>
                {summary.total_cases > 0 ? (
                  <BreakdownBarList
                    items={statusItems}
                    total={summary.total_cases}
                    label={t('overview.statusHeading')}
                  />
                ) : (
                  <p className="empty-state__body">{t('overview.statusEmpty')}</p>
                )}
              </section>

              <section className="mgr-panel mgr-panel--padded" aria-labelledby="channel-heading">
                <h2 id="channel-heading" className="mgr-panel__title">{t('overview.channelHeading')}</h2>
                {summary.total_cases > 0 ? (
                  <BreakdownBarList
                    items={channelItems}
                    total={summary.total_cases}
                    label={t('overview.channelHeading')}
                  />
                ) : (
                  <p className="empty-state__body">{t('overview.channelEmpty')}</p>
                )}
              </section>
            </div>
          </div>

          {canViewPortfolio && portfolio && (
            <section className="mgr-panel" aria-labelledby="team-comp-heading">
              <div className="mgr-panel__head">
                <h2 id="team-comp-heading" className="mgr-panel__title">{t('overview.teamHeading')}</h2>
                <span className="mgr-panel__meta">{t('overview.teamMeta')}</span>
              </div>
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th scope="col">{t('overview.colTeam')}</th>
                      <th scope="col" className="data-table__num">{t('overview.colAgents')}</th>
                      <th scope="col" className="data-table__num">{t('overview.colCases')}</th>
                      <th scope="col" className="data-table__num">{t('overview.colOpen')}</th>
                      <th scope="col" className="data-table__num">{t('overview.colOverdue')}</th>
                      <th scope="col" className="data-table__num">{t('overview.colCollected')}</th>
                      <th scope="col" className="data-table__num">{t('overview.colRate')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {portfolio.by_team.map((row) => (
                      <tr key={row.label}>
                        <td className="data-table__primary">{row.label}</td>
                        <td className="data-table__num">{row.agent_count ?? 0}</td>
                        <td className="data-table__num">{row.case_count}</td>
                        <td className="data-table__num">{row.open_cases}</td>
                        <td className="data-table__num">{formatInr(row.overdue_amount, lang)}</td>
                        <td className="data-table__num">{formatInr(row.confirmed_collected, lang)}</td>
                        <td className="data-table__num">
                          {row.collection_rate !== null ? formatPercent(row.collection_rate, lang) : t('common.noData')}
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
                <h2 id="city-port-heading" className="mgr-panel__title">{t('overview.cityHeading')}</h2>
                <span className="mgr-panel__meta">{t('overview.cityMeta')}</span>
              </div>
              {portfolio.by_city.length === 0 ? (
                <div className="empty-state">
                  <p className="empty-state__body">{t('overview.cityEmpty')}</p>
                </div>
              ) : (
                <div className="table-scroll">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th scope="col">{t('overview.colCity')}</th>
                        <th scope="col" className="data-table__num">{t('overview.colCases')}</th>
                        <th scope="col" className="data-table__num">{t('overview.colOpen')}</th>
                        <th scope="col" className="data-table__num">{t('overview.colOverdue')}</th>
                        <th scope="col" className="data-table__num">{t('overview.colCollected')}</th>
                        <th scope="col" className="data-table__num">{t('overview.colRate')}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {portfolio.by_city.map((row) => (
                        <tr key={row.label}>
                          <td className="data-table__primary">{row.label}</td>
                          <td className="data-table__num">{row.case_count}</td>
                          <td className="data-table__num">{row.open_cases}</td>
                          <td className="data-table__num">{formatInr(row.overdue_amount, lang)}</td>
                          <td className="data-table__num">{formatInr(row.confirmed_collected, lang)}</td>
                          <td className="data-table__num">
                            {row.collection_rate !== null ? formatPercent(row.collection_rate, lang) : t('common.noData')}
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
              <h2 id="activity-heading" className="mgr-panel__title">{t('overview.activityHeading')}</h2>
              <span className="mgr-panel__meta">{t('overview.activityMeta')}</span>
            </div>
            {activity.length === 0 ? (
              <div className="empty-state">
                <p className="empty-state__body">
                  {t('overview.activityEmpty')}
                </p>
              </div>
            ) : (
              <ul className="activity-feed">
                {activity.map((event) => (
                  <li key={event.id} className="activity-feed__item">
                    <div className="timeline-item__top">
                      <span className="timeline-item__title">
                        {ACTIVITY_LABEL_KEYS[event.event_type] ? t(ACTIVITY_LABEL_KEYS[event.event_type]) : event.event_type} ({event.case_reference})
                      </span>
                      <span className="timeline-item__time num">{formatDateTime(event.timestamp, lang)}</span>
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
