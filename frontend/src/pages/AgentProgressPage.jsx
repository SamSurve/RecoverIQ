import { useCallback, useEffect, useState } from 'react';
import { agentApi } from '../api/client';
import { AlertIcon, AwardIcon, RefreshIcon } from '../components/Icons';
import { OfflineBanner } from '../components/OfflineBanner';
import { useAuth } from '../context/AuthContext';
import { useOffline } from '../context/OfflineContext';
import { useT } from '../i18n';
import { translateApiError } from '../i18n/errorMap';
import { formatDate, formatInr } from '../utils/format';

export function AgentProgressPage() {
  const { token } = useAuth();
  const { isOnline } = useOffline();
  const { t, lang } = useT();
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
      setError(translateApiError(err, t, 'progress.loadError'));
    } finally {
      setLoading(false);
    }
  }, [token, isOnline, t]);

  useEffect(() => {
    loadProgress();
  }, [loadProgress]);

  return (
    <>
      <section className="home-head" aria-label={t('progress.headerAria')}>
        <div>
          <h1 className="home-title">{t('progress.title')}</h1>
          <p className="home-subtitle">
            {t('progress.subtitle')}
          </p>
        </div>
        <button
          type="button"
          className="btn btn--quiet"
          onClick={loadProgress}
          disabled={loading || !isOnline}
        >
          <RefreshIcon size={16} />
          <span>{t('common.refresh')}</span>
        </button>
      </section>

      {!isOnline && (
        <OfflineBanner message={t('progress.offlineNotice')} />
      )}

      {loading && (
        <div className="skeleton-stack" role="status" aria-label={t('progress.loading')}>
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
              {t('common.retry')}
            </button>
          </div>
        </div>
      )}

      {!loading && !error && data && (
        <>
          <section className="action-panel" aria-labelledby="rank-heading">
            <div className="timeline-item__top">
              <h2 id="rank-heading" className="section-heading">{t('progress.leaderboardRank')}</h2>
              <AwardIcon size={20} />
            </div>
            <p className="pay-amount">{data.rank_label}</p>
            <p className="home-subtitle">
              {t('progress.rankNote')}
            </p>
          </section>

          <section className="summary-strip" aria-label={t('progress.todayActivityAria')}>
            <div className="summary-stat">
              <span className="summary-stat__value num">{data.open_cases}</span>
              <span className="summary-stat__label">{t('agent.openCases')}</span>
            </div>
            <div className="summary-stat">
              <span className="summary-stat__value num">{data.visits_today}</span>
              <span className="summary-stat__label">{t('agent.visitsToday')}</span>
            </div>
            <div className="summary-stat">
              <span className="summary-stat__value num">{data.calls_today}</span>
              <span className="summary-stat__label">{t('progress.callsToday')}</span>
            </div>
          </section>

          <section className="detail-section" aria-labelledby="week-heading">
            <h2 id="week-heading" className="section-heading">
              {t('progress.thisWeek', { date: formatDate(data.week_start_date, lang) })}
            </h2>
            <dl className="kv-list">
              <div className="kv-item">
                <dt>{t('progress.visitsThisWeek')}</dt>
                <dd className="num">{data.visits_this_week}</dd>
              </div>
              <div className="kv-item">
                <dt>{t('progress.callsThisWeek')}</dt>
                <dd className="num">{data.calls_this_week}</dd>
              </div>
              <div className="kv-item">
                <dt>{t('progress.collectedWeek')}</dt>
                <dd className="num">{formatInr(data.confirmed_collected_this_week, lang)}</dd>
              </div>
              <div className="kv-item">
                <dt>{t('progress.collectedTotal')}</dt>
                <dd className="num">{formatInr(data.confirmed_collected_total, lang)}</dd>
              </div>
              <div className="kv-item">
                <dt>{t('progress.promisesKept')}</dt>
                <dd className="num">{data.promises_kept}</dd>
              </div>
              <div className="kv-item">
                <dt>{t('progress.promisesBroken')}</dt>
                <dd className="num">{data.promises_broken}</dd>
              </div>
            </dl>
          </section>
        </>
      )}
    </>
  );
}
