import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { managerApi } from '../../api/client';
import { ApiErrorState } from '../../components/ApiErrorState';
import { ArrowLeftIcon, RefreshIcon } from '../../components/Icons';
import { LeafletMap } from '../../components/LeafletMap';
import { RoutePlanView } from '../../components/RoutePlanView';
import { useAuth } from '../../context/AuthContext';
import { useT } from '../../i18n';
import { translateApiError } from '../../i18n/errorMap';
import { formatDateTime, getTodayDateInputValue } from '../../utils/format';

export function AgentTrailPage() {
  const { token } = useAuth();
  const { t, lang } = useT();
  const [searchParams, setSearchParams] = useSearchParams();
  const activeTab = searchParams.get('tab') === 'route' ? 'route' : 'trail';

  const [agents, setAgents] = useState([]);
  const [selectedAgentId, setSelectedAgentId] = useState('');
  const [selectedDate, setSelectedDate] = useState(getTodayDateInputValue());
  const [trail, setTrail] = useState(null);
  const [routePlan, setRoutePlan] = useState(null);
  const [loadingAgents, setLoadingAgents] = useState(true);
  const [loadingTrail, setLoadingTrail] = useState(false);
  const [loadingRoute, setLoadingRoute] = useState(false);
  const [error, setError] = useState('');
  const [routeError, setRouteError] = useState('');

  useEffect(() => {
    if (!token) return;
    setLoadingAgents(true);
    managerApi
      .listAgents(token)
      .then((res) => {
        const list = res?.items || [];
        setAgents(list);
        if (list.length > 0) setSelectedAgentId(String(list[0].id));
      })
      .catch((err) => {
        setError(translateApiError(err, t, 'agents.loadError'));
      })
      .finally(() => setLoadingAgents(false));
  }, [token, t]);

  const loadTrail = useCallback(async () => {
    if (!token || !selectedAgentId || !selectedDate) return;
    setLoadingTrail(true);
    setError('');
    try {
      const res = await managerApi.getAgentTrail(token, selectedAgentId, selectedDate);
      setTrail(res);
    } catch (err) {
      setError(translateApiError(err, t, 'map.trailLoadError'));
      setTrail(null);
    } finally {
      setLoadingTrail(false);
    }
  }, [token, selectedAgentId, selectedDate, t]);

  const loadRoutePlan = useCallback(async () => {
    if (!token || !selectedAgentId) return;
    setLoadingRoute(true);
    setRouteError('');
    try {
      const res = await managerApi.getAgentRoutePlan(token, selectedAgentId);
      setRoutePlan(res);
    } catch (err) {
      setRouteError(translateApiError(err, t, 'routePlan.loadError'));
      setRoutePlan(null);
    } finally {
      setLoadingRoute(false);
    }
  }, [token, selectedAgentId, t]);

  useEffect(() => {
    if (!selectedAgentId) return;
    if (activeTab === 'route') {
      loadRoutePlan();
    } else {
      loadTrail();
    }
  }, [activeTab, selectedAgentId, selectedDate, loadTrail, loadRoutePlan]);

  const selectTab = (nextTab) => {
    const next = new URLSearchParams(searchParams);
    if (nextTab === 'route') {
      next.set('tab', 'route');
    } else {
      next.delete('tab');
    }
    setSearchParams(next, { replace: true });
  };

  const timelineEvents = useMemo(() => {
    if (!trail) return [];
    const items = [];
    (trail.visits || []).forEach((v) => {
      items.push({
        id: `visit-${v.id}`,
        kind: 'Visit',
        ts: v.checkin_time,
        title: `${v.case_reference}: ${v.outcome}`,
        detail: 'Field check-in recorded',
      });
    });
    (trail.pings || []).forEach((p, idx) => {
      items.push({
        id: `ping-${p.id}`,
        kind: 'Shift ping',
        ts: p.recorded_at,
        title: `Ping #${idx + 1}`,
        detail: p.accuracy_m ? `Accuracy ${Math.round(p.accuracy_m)} m` : 'GPS ping recorded',
      });
    });
    items.sort((a, b) => new Date(a.ts).getTime() - new Date(b.ts).getTime());
    return items;
  }, [trail]);

  const isBusy = activeTab === 'route' ? loadingRoute : loadingTrail;

  return (
    <>
      <header className="mgr-page-head">
        <div className="mgr-page-head__text">
          <Link to="/map" className="back-link">
            <ArrowLeftIcon size={16} />
            <span>{t('map.backToMap')}</span>
          </Link>
          <h1 className="mgr-page-title">{t('map.trailTitle')}</h1>
          <p className="mgr-page-subtitle">
            {activeTab === 'route' ? t('routePlan.subtitle') : t('map.trailSubtitle')}
          </p>
        </div>
        <div className="mgr-page-actions">
          <div className="route-tabs" role="tablist" aria-label={t('map.trailTitle')}>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'trail'}
              className="route-tab"
              onClick={() => selectTab('trail')}
            >
              {t('routePlan.tabTrail')}
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'route'}
              className="route-tab"
              onClick={() => selectTab('route')}
            >
              {t('routePlan.tabRoute')}
            </button>
          </div>
          <button
            type="button"
            className="btn btn--secondary"
            onClick={activeTab === 'route' ? loadRoutePlan : loadTrail}
            disabled={isBusy || !selectedAgentId}
          >
            <RefreshIcon size={16} />
            <span>{t('common.refresh')}</span>
          </button>
        </div>
      </header>

      <div className="mgr-filters">
        <div className="mgr-filter-field">
          <label className="field__label" htmlFor="trail-agent">{t('allocation.colAgent')}</label>
          <select
            id="trail-agent"
            className="field__control"
            value={selectedAgentId}
            disabled={loadingAgents || agents.length === 0}
            onChange={(e) => setSelectedAgentId(e.target.value)}
          >
            {agents.map((a) => (
              <option key={a.id} value={a.id}>
                {a.full_name} ({a.username})
              </option>
            ))}
          </select>
        </div>
        {activeTab === 'trail' && (
          <div className="mgr-filter-field">
            <label className="field__label" htmlFor="trail-date">{t('map.trailDate')}</label>
            <input
              id="trail-date"
              type="date"
              className="field__control num"
              value={selectedDate}
              onChange={(e) => setSelectedDate(e.target.value)}
            />
          </div>
        )}
      </div>

      {activeTab === 'trail' && (
        <>
          {error && (
            <ApiErrorState title={t('map.trailLoadErrorTitle')} message={error} onRetry={loadTrail} />
          )}

          {!error && (loadingAgents || loadingTrail) && (
            <section className="mgr-panel mgr-panel--padded" role="status" aria-label={t('map.trailLoading')}>
              <div className="skeleton-card" />
            </section>
          )}

          {!error && !loadingAgents && !loadingTrail && trail && (
            <div className="map-layout">
              <section className="mgr-panel map-sidebar" aria-labelledby="trail-timeline-heading">
                <div className="mgr-panel__head">
                  <h2 id="trail-timeline-heading" className="mgr-panel__title">
                    {t('map.visitsAndPings', { count: timelineEvents.length })}
                  </h2>
                </div>
                {timelineEvents.length === 0 ? (
                  <div className="empty-state">
                    <p className="empty-state__title">{t('map.noActivityTitle')}</p>
                    <p className="empty-state__body">
                      {t('map.noActivityBody')}
                    </p>
                  </div>
                ) : (
                  <ul className="activity-feed">
                    {timelineEvents.map((ev) => (
                      <li key={ev.id} className="activity-feed__item">
                        <div className="timeline-item__top">
                          <span className="timeline-item__title">{ev.kind}: {ev.title}</span>
                        </div>
                        <p className="timeline-item__detail">{ev.detail}</p>
                        <span className="timeline-item__time num">{formatDateTime(ev.ts, lang)}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </section>

              <section className="mgr-panel map-stage" aria-label="Trail map">
                <LeafletMap
                  showAgents={false}
                  showCases={false}
                  trailPings={trail.pings || []}
                  trailVisits={trail.visits || []}
                  autoFitKey={`${selectedAgentId}-${selectedDate}`}
                  ariaLabel={`Trail map for ${trail.agent_name}`}
                />
              </section>
            </div>
          )}
        </>
      )}

      {activeTab === 'route' && (
        <>
          {routeError && (
            <ApiErrorState
              title={t('routePlan.loadErrorTitle')}
              message={routeError}
              onRetry={loadRoutePlan}
            />
          )}

          {!routeError && (loadingAgents || loadingRoute) && (
            <section className="mgr-panel mgr-panel--padded" role="status" aria-label={t('routePlan.loading')}>
              <div className="skeleton-card" />
            </section>
          )}

          {!routeError && !loadingAgents && !loadingRoute && routePlan && (
            <section className="mgr-panel mgr-panel--padded">
              <RoutePlanView
                plan={routePlan}
                splitLayout
                autoFitKey={`mgr-route-${selectedAgentId}-${routePlan.generated_at || ''}`}
              />
            </section>
          )}
        </>
      )}
    </>
  );
}
