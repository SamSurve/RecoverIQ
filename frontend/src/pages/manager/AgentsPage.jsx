import { useCallback, useEffect, useState } from 'react';
import { managerApi } from '../../api/client';
import { ApiErrorState } from '../../components/ApiErrorState';
import { ArrowUpDownIcon, RefreshIcon } from '../../components/Icons';
import { useAuth } from '../../context/AuthContext';
import { useT } from '../../i18n';
import { translateApiError } from '../../i18n/errorMap';
import { formatInr, formatRatioPercent } from '../../utils/format';

export function AgentsPage() {
  const { token } = useAuth();
  const { t, lang } = useT();
  const [sortBy, setSortBy] = useState('confirmed_collected');
  const [sortDir, setSortDir] = useState('desc');
  const [items, setItems] = useState([]);
  const [note, setNote] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const loadLeaderboard = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError('');
    try {
      const res = await managerApi.getDashboardAgents(token, { sortBy, sortDir });
      setItems(res?.items || []);
      setNote(res?.note || '');
    } catch (err) {
      setError(translateApiError(err, t, 'agents.loadError'));
    } finally {
      setLoading(false);
    }
  }, [token, sortBy, sortDir, t]);

  useEffect(() => {
    loadLeaderboard();
  }, [loadLeaderboard]);

  const handleSort = (column) => {
    if (sortBy === column) {
      setSortDir((prev) => (prev === 'desc' ? 'asc' : 'desc'));
    } else {
      setSortBy(column);
      setSortDir('desc');
    }
  };

  const ariaSort = (column) => {
    if (sortBy !== column) return 'none';
    return sortDir === 'asc' ? 'ascending' : 'descending';
  };

  const renderSortHeader = (column, label, numeric = false) => (
    <th
      scope="col"
      className={numeric ? 'data-table__num' : undefined}
      aria-sort={ariaSort(column)}
    >
      <button
        type="button"
        className={`sort-btn ${sortBy === column ? 'sort-btn--active' : ''}`}
        onClick={() => handleSort(column)}
        aria-label={`Sort by ${label}, currently ${ariaSort(column)}`}
      >
        <span>{label}</span>
        <ArrowUpDownIcon size={14} />
      </button>
    </th>
  );

  return (
    <>
      <header className="mgr-page-head">
        <div className="mgr-page-head__text">
          <h1 className="mgr-page-title">{t('agents.title')}</h1>
          <p className="mgr-page-subtitle">{note || t('agents.defaultNote')}</p>
        </div>
        <div className="mgr-page-actions">
          <button
            type="button"
            className="btn btn--secondary"
            onClick={loadLeaderboard}
            disabled={loading}
          >
            <RefreshIcon size={16} />
            <span>{t('common.refresh')}</span>
          </button>
        </div>
      </header>

      {loading && (
        <section className="mgr-panel mgr-panel--padded" role="status" aria-label={t('agents.loading')}>
          <div className="skeleton-stack">
            <div className="skeleton-row" />
            <div className="skeleton-row" />
            <div className="skeleton-row" />
          </div>
        </section>
      )}

      {!loading && error && (
        <ApiErrorState
          title={t('agents.loadErrorTitle')}
          message={error}
          onRetry={loadLeaderboard}
        />
      )}

      {!loading && !error && items.length === 0 && (
        <section className="empty-state">
          <h2 className="empty-state__title">{t('agents.emptyTitle')}</h2>
          <p className="empty-state__body">{t('agents.emptyBody')}</p>
        </section>
      )}

      {!loading && !error && items.length > 0 && (
        <section className="mgr-panel" aria-label={t('agents.tableAria')}>
          <div className="mgr-panel__head">
            <h2 className="mgr-panel__title">{t('agents.panelTitle')}</h2>
            <span className="mgr-panel__meta num">{t('common.agentCount', { count: items.length })}</span>
          </div>
          <div className="table-scroll">
            <table className="data-table data-table--compact">
              <thead>
                <tr>
                  <th scope="col" className="data-table__num">{t('agents.colRank')}</th>
                  {renderSortHeader('full_name', t('agents.colAgent'))}
                  {renderSortHeader('open_cases', t('agents.colOpen'), true)}
                  {renderSortHeader('visits', t('agents.colVisits'), true)}
                  {renderSortHeader('calls', t('agents.colCalls'), true)}
                  {renderSortHeader('confirmed_collected', t('agents.colCollected'), true)}
                  {renderSortHeader('promises_kept', t('agents.colKept'), true)}
                  {renderSortHeader('promises_broken', t('agents.colBroken'), true)}
                  {renderSortHeader('recovery_ratio', t('agents.colRatio'), true)}
                </tr>
              </thead>
              <tbody>
                {items.map((agent, index) => (
                  <tr key={agent.agent_id}>
                    <td className="data-table__num">{index + 1}</td>
                    <td className="data-table__agent">
                      <span className="data-table__primary">{agent.full_name}</span>
                      <span className="data-table__secondary">
                        {agent.username}
                        {agent.is_active ? '' : ` ${t('agents.inactive')}`}
                      </span>
                    </td>
                    <td className="data-table__num">{agent.open_cases}</td>
                    <td className="data-table__num">{agent.visits}</td>
                    <td className="data-table__num">{agent.calls}</td>
                    <td className="data-table__num">{formatInr(agent.confirmed_collected, lang)}</td>
                    <td className="data-table__num">{agent.promises_kept}</td>
                    <td className="data-table__num">{agent.promises_broken}</td>
                    <td className="data-table__num">{formatRatioPercent(agent.recovery_ratio, lang)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </>
  );
}
