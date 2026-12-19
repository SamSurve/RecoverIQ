import { useCallback, useEffect, useState } from 'react';
import { managerApi } from '../../api/client';
import { ApiErrorState } from '../../components/ApiErrorState';
import { ArrowUpDownIcon, RefreshIcon } from '../../components/Icons';
import { useAuth } from '../../context/AuthContext';
import { formatInr, formatRatioPercent } from '../../utils/format';

export function AgentsPage() {
  const { token } = useAuth();
  const [sortBy, setSortBy] = useState('confirmed_collected');
  const [sortDir, setSortDir] = useState('desc');
  const [items, setItems] = useState([]);
  const [note, setNote] = useState('Ranked by confirmed collections. Idle agents show zero.');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const loadLeaderboard = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError('');
    try {
      const res = await managerApi.getDashboardAgents(token, { sortBy, sortDir });
      setItems(res?.items || []);
      if (res?.note) setNote(res.note);
    } catch (err) {
      setError(err.message || 'Unable to load agent leaderboard.');
    } finally {
      setLoading(false);
    }
  }, [token, sortBy, sortDir]);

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
          <h1 className="mgr-page-title">Agents leaderboard</h1>
          <p className="mgr-page-subtitle">{note}</p>
        </div>
        <div className="mgr-page-actions">
          <button
            type="button"
            className="btn btn--secondary"
            onClick={loadLeaderboard}
            disabled={loading}
          >
            <RefreshIcon size={16} />
            <span>Refresh</span>
          </button>
        </div>
      </header>

      {loading && (
        <section className="mgr-panel mgr-panel--padded" role="status" aria-label="Loading leaderboard">
          <div className="skeleton-stack">
            <div className="skeleton-row" />
            <div className="skeleton-row" />
            <div className="skeleton-row" />
          </div>
        </section>
      )}

      {!loading && error && (
        <ApiErrorState
          title="Could not load leaderboard"
          message={error}
          onRetry={loadLeaderboard}
        />
      )}

      {!loading && !error && items.length === 0 && (
        <section className="empty-state">
          <h2 className="empty-state__title">No agents in your team</h2>
          <p className="empty-state__body">Active and inactive agents in your visible hierarchy appear here.</p>
        </section>
      )}

      {!loading && !error && items.length > 0 && (
        <section className="mgr-panel" aria-label="Real agent leaderboard">
          <div className="mgr-panel__head">
            <h2 className="mgr-panel__title">Team performance (real data)</h2>
            <span className="mgr-panel__meta num">{items.length} agents</span>
          </div>
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col" className="data-table__num">Rank</th>
                  {renderSortHeader('full_name', 'Agent')}
                  {renderSortHeader('open_cases', 'Open cases', true)}
                  {renderSortHeader('visits', 'Visits', true)}
                  {renderSortHeader('calls', 'Calls', true)}
                  {renderSortHeader('confirmed_collected', 'Confirmed collected', true)}
                  {renderSortHeader('promises_kept', 'Promises kept', true)}
                  {renderSortHeader('promises_broken', 'Promises broken', true)}
                  {renderSortHeader('recovery_ratio', 'Recovery ratio', true)}
                </tr>
              </thead>
              <tbody>
                {items.map((agent, index) => (
                  <tr key={agent.agent_id}>
                    <td className="data-table__num">{index + 1}</td>
                    <td>
                      <span className="data-table__primary">{agent.full_name}</span>
                      <span className="data-table__secondary">
                        {agent.username}
                        {agent.is_active ? '' : ' (inactive)'}
                      </span>
                    </td>
                    <td className="data-table__num">{agent.open_cases}</td>
                    <td className="data-table__num">{agent.visits}</td>
                    <td className="data-table__num">{agent.calls}</td>
                    <td className="data-table__num">{formatInr(agent.confirmed_collected)}</td>
                    <td className="data-table__num">{agent.promises_kept}</td>
                    <td className="data-table__num">{agent.promises_broken}</td>
                    <td className="data-table__num">{formatRatioPercent(agent.recovery_ratio)}</td>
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
