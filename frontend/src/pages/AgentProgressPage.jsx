import { useCallback, useEffect, useState } from 'react';
import { agentApi } from '../api/client';
import { AlertIcon, AwardIcon, RefreshIcon } from '../components/Icons';
import { OfflineBanner } from '../components/OfflineBanner';
import { useAuth } from '../context/AuthContext';
import { useOffline } from '../context/OfflineContext';
import { formatDate, formatInr } from '../utils/format';

export function AgentProgressPage() {
  const { token } = useAuth();
  const { isOnline } = useOffline();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const loadProgress = useCallback(async () => {
    if (!token) return;
    if (!isOnline) {
      setLoading(false);
      setError('');
      return;
    }
    setLoading(true);
    setError('');
    try {
      const res = await agentApi.getProgress(token);
      setData(res);
    } catch (err) {
      setError(err.message || 'Could not load your progress.');
    } finally {
      setLoading(false);
    }
  }, [token, isOnline]);

  useEffect(() => {
    loadProgress();
  }, [loadProgress]);

  return (
    <>
      <section className="home-head" aria-label="Progress header">
        <div>
          <h1 className="home-title">My progress</h1>
          <p className="home-subtitle">
            Your own activity and confirmed collections only.
          </p>
        </div>
        <button
          type="button"
          className="btn btn--quiet"
          onClick={loadProgress}
          disabled={loading || !isOnline}
        >
          <RefreshIcon size={16} />
          <span>Refresh</span>
        </button>
      </section>

      {!isOnline && (
        <OfflineBanner message="Needs a connection to view live progress and leaderboard rank." />
      )}

      {loading && (
        <div className="skeleton-stack" role="status" aria-label="Loading progress">
          <div className="skeleton-card" />
          <div className="skeleton-card" />
        </div>
      )}

      {!loading && error && (
        <div className="notice notice--error" role="alert">
          <span className="notice__icon"><AlertIcon size={16} /></span>
          <div className="form-stack">
            <span>{error}</span>
            <button type="button" className="btn btn--quiet" onClick={loadProgress}>
              Retry
            </button>
          </div>
        </div>
      )}

      {!loading && !error && data && (
        <>
          <section className="action-panel" aria-labelledby="rank-heading">
            <div className="timeline-item__top">
              <h2 id="rank-heading" className="section-heading">Leaderboard rank</h2>
              <AwardIcon size={20} />
            </div>
            <p className="pay-amount">{data.rank_label}</p>
            <p className="home-subtitle">
              Ranked by confirmed collections. Other agents&apos; names and amounts are private.
            </p>
          </section>

          <section className="summary-strip" aria-label="Today activity">
            <div className="summary-stat">
              <span className="summary-stat__value num">{data.open_cases}</span>
              <span className="summary-stat__label">Open cases</span>
            </div>
            <div className="summary-stat">
              <span className="summary-stat__value num">{data.visits_today}</span>
              <span className="summary-stat__label">Visits today</span>
            </div>
            <div className="summary-stat">
              <span className="summary-stat__value num">{data.calls_today}</span>
              <span className="summary-stat__label">Calls today</span>
            </div>
          </section>

          <section className="detail-section" aria-labelledby="week-heading">
            <h2 id="week-heading" className="section-heading">
              This week (from {formatDate(data.week_start_date)})
            </h2>
            <dl className="kv-list">
              <div className="kv-item">
                <dt>Visits this week</dt>
                <dd className="num">{data.visits_this_week}</dd>
              </div>
              <div className="kv-item">
                <dt>Calls this week</dt>
                <dd className="num">{data.calls_this_week}</dd>
              </div>
              <div className="kv-item">
                <dt>Confirmed collected (week)</dt>
                <dd className="num">{formatInr(data.confirmed_collected_this_week)}</dd>
              </div>
              <div className="kv-item">
                <dt>Confirmed collected (total)</dt>
                <dd className="num">{formatInr(data.confirmed_collected_total)}</dd>
              </div>
              <div className="kv-item">
                <dt>Promises kept</dt>
                <dd className="num">{data.promises_kept}</dd>
              </div>
              <div className="kv-item">
                <dt>Promises broken</dt>
                <dd className="num">{data.promises_broken}</dd>
              </div>
            </dl>
          </section>
        </>
      )}
    </>
  );
}
