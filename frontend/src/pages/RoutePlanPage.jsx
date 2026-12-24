import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { agentApi } from '../api/client';
import { AlertIcon, ArrowLeftIcon, RefreshIcon } from '../components/Icons';
import { RoutePlanView } from '../components/RoutePlanView';
import { useAuth } from '../context/AuthContext';
import { useOffline } from '../context/OfflineContext';
import { useT } from '../i18n';
import { translateApiError } from '../i18n/errorMap';
import { getRoutePlanCache, saveRoutePlanCache } from '../offline/idb';

export function RoutePlanPage() {
  const { token, user } = useAuth();
  const { isOnline, syncVersion } = useOffline();
  const { t } = useT();

  const [plan, setPlan] = useState(null);
  const [usingCache, setUsingCache] = useState(false);
  const [cacheSavedAt, setCacheSavedAt] = useState(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState('');

  const applyCachedPlan = useCallback(async (ownerId) => {
    try {
      const cached = await getRoutePlanCache(ownerId);
      if (cached?.plan) {
        setPlan(cached.plan);
        setCacheSavedAt(cached.saved_at || null);
        setUsingCache(true);
        return true;
      }
    } catch {
      // Ignore cache read error and show fallback message.
    }
    setPlan(null);
    setCacheSavedAt(null);
    setUsingCache(true);
    return false;
  }, []);

  const loadRoutePlan = useCallback(
    async ({ silent = false } = {}) => {
      if (!token || !user?.id) return;
      if (silent) {
        setRefreshing(true);
      } else {
        setLoading(true);
      }
      setError('');

      if (!isOnline) {
        const hit = await applyCachedPlan(user.id);
        if (!hit) {
          setError(t('routePlan.offlineNoCache'));
        }
        setLoading(false);
        setRefreshing(false);
        return;
      }

      try {
        const data = await agentApi.getRoutePlan(token);
        setPlan(data);
        setUsingCache(false);
        const nowIso = new Date().toISOString();
        setCacheSavedAt(nowIso);
        saveRoutePlanCache(user.id, data, nowIso).catch(() => {});
      } catch (err) {
        if (err?.status === 0) {
          const hit = await applyCachedPlan(user.id);
          if (!hit) {
            setError(t('routePlan.offlineNoCache'));
          }
        } else {
          setError(translateApiError(err, t, 'routePlan.loadError'));
          setPlan(null);
        }
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [token, user?.id, isOnline, applyCachedPlan, t],
  );

  useEffect(() => {
    loadRoutePlan();
  }, [loadRoutePlan, syncVersion]);

  return (
    <>
      <Link to="/agent" className="back-link">
        <ArrowLeftIcon size={16} />
        <span>{t('sync.backToWorklist')}</span>
      </Link>

      <section className="home-head" aria-label={t('routePlan.title')}>
        <div>
          <h1 className="home-title">{t('routePlan.title')}</h1>
          <p className="home-subtitle">{t('routePlan.subtitle')}</p>
        </div>
        <button
          type="button"
          className="btn btn--quiet"
          onClick={() => loadRoutePlan({ silent: true })}
          disabled={!isOnline || loading || refreshing}
          aria-busy={refreshing}
        >
          <RefreshIcon size={16} />
          <span>{refreshing ? t('agent.refreshing') : t('common.refresh')}</span>
        </button>
      </section>

      {loading && (
        <div className="skeleton-stack" role="status" aria-label={t('routePlan.loading')}>
          <div className="skeleton-card" />
          <div className="skeleton-card" />
        </div>
      )}

      {!loading && error && (
        <div className="notice notice--error" role="alert">
          <span className="notice__icon"><AlertIcon size={16} /></span>
          <div className="form-stack">
            <span>{error}</span>
            <button type="button" className="btn btn--quiet" onClick={() => loadRoutePlan()}>
              {t('common.retry')}
            </button>
          </div>
        </div>
      )}

      {!loading && !error && plan && (
        <RoutePlanView
          plan={plan}
          isAgent
          isOfflineCache={usingCache}
          savedAt={cacheSavedAt}
          autoFitKey={`agent-route-${plan.agent_id}-${plan.generated_at || ''}`}
        />
      )}
    </>
  );
}
