import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { agentApi } from '../api/client';
import { AlertIcon, ClockIcon, MapPinIcon, RefreshIcon, RouteIcon } from '../components/Icons';
import { OfflineBanner } from '../components/OfflineBanner';
import { RiskBadge } from '../components/RiskBadge';
import { EscalationChip, StatusChip } from '../components/StatusChip';
import { useAuth } from '../context/AuthContext';
import { useOffline } from '../context/OfflineContext';
import { useShiftLocation } from '../hooks/useShiftLocation';
import { useT } from '../i18n';
import { translateApiError } from '../i18n/errorMap';
import { getWorklistCache, saveWorklistCache } from '../offline/idb';
import { formatDateTime, formatInr } from '../utils/format';

const STATUS_OPTION_KEYS = [
  { value: '', labelKey: 'agent.allStatuses' },
  { value: 'ASSIGNED', labelKey: 'status.case.ASSIGNED' },
  { value: 'IN_PROGRESS', labelKey: 'status.case.IN_PROGRESS' },
  { value: 'PROMISE_MADE', labelKey: 'status.case.PROMISE_MADE' },
  { value: 'DISPUTED', labelKey: 'status.case.DISPUTED' },
];

const BAND_OPTION_KEYS = [
  { value: '', labelKey: 'agent.allRiskBands' },
  { value: 'HIGH', labelKey: 'agent.bandHigh' },
  { value: 'MEDIUM', labelKey: 'agent.bandMedium' },
  { value: 'LOW', labelKey: 'agent.bandLow' },
];

export function AgentHomePage() {
  const { token, user } = useAuth();
  const { isOnline, pendingItems, syncVersion } = useOffline();
  const { t, lang } = useT();
  const [searchParams, setSearchParams] = useSearchParams();
  const {
    isShiftActive,
    loadingShift,
    toggling,
    gpsError,
    shiftError,
    lastPingAt,
    startShift,
    endShift,
    retryPing,
  } = useShiftLocation(token, { isOnline });

  const statusFilter = searchParams.get('status') || '';
  const bandFilter = searchParams.get('risk_band') || '';

  const [summary, setSummary] = useState(null);
  const [cases, setCases] = useState([]);
  const [cacheSavedAt, setCacheSavedAt] = useState(null);
  const [usingCache, setUsingCache] = useState(false);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState('');

  const pendingCountByCase = useMemo(() => {
    const map = new Map();
    for (const item of pendingItems) {
      const cid = Number(item.case_id);
      map.set(cid, (map.get(cid) || 0) + 1);
    }
    return map;
  }, [pendingItems]);

  const applyCachedWorklist = useCallback(async (ownerId) => {
    try {
      const cached = await getWorklistCache(ownerId);
      if (cached) {
        setSummary(cached.summary || null);
        setCases(Array.isArray(cached.items) ? cached.items : []);
        setCacheSavedAt(cached.saved_at || null);
        setUsingCache(true);
        return true;
      }
    } catch {
      // Ignore cache read error and surface message below.
    }
    setUsingCache(true);
    setCacheSavedAt(null);
    return false;
  }, []);

  const loadWorklist = useCallback(
    async ({ silent = false } = {}) => {
      if (!token || !user?.id) return;
      if (silent) {
        setRefreshing(true);
      } else {
        setLoading(true);
      }
      setError('');

      if (!isOnline) {
        const hit = await applyCachedWorklist(user.id);
        if (!hit) {
          setSummary(null);
          setCases([]);
        }
        setLoading(false);
        setRefreshing(false);
        return;
      }

      try {
        const [summaryData, casesData] = await Promise.all([
          agentApi.getSummary(token),
          agentApi.listCases(token, { status: statusFilter || undefined, pageSize: 100 }),
        ]);
        const items = casesData?.items || [];
        setSummary(summaryData);
        setCases(items);
        setUsingCache(false);
        setCacheSavedAt(new Date().toISOString());
        if (!statusFilter) {
          saveWorklistCache(user.id, { summary: summaryData, items }).catch(() => {});
        }
      } catch (err) {
        if (err?.status === 0) {
          const hit = await applyCachedWorklist(user.id);
          if (!hit) {
            setError(t('agent.offlineNoCache'));
          }
        } else {
          setError(translateApiError(err, t, 'agent.loadError'));
        }
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [token, user?.id, statusFilter, isOnline, applyCachedWorklist, t],
  );

  useEffect(() => {
    loadWorklist();
  }, [loadWorklist, syncVersion]);

  const filteredCases = useMemo(() => {
    return cases.filter((item) => {
      if (usingCache && statusFilter && item.status !== statusFilter) return false;
      if (bandFilter && item.score_band !== bandFilter) return false;
      return true;
    });
  }, [cases, usingCache, statusFilter, bandFilter]);

  const updateFilter = (key, value) => {
    const next = new URLSearchParams(searchParams);
    if (value) {
      next.set(key, value);
    } else {
      next.delete(key);
    }
    setSearchParams(next, { replace: true });
  };

  const clearFilters = () => setSearchParams({}, { replace: true });

  return (
    <>
      <section className="home-head" aria-label={t('agent.headerAria')}>
        <div>
          <h1 className="home-title">{user?.full_name || user?.username}</h1>
          <p className="home-subtitle">{t('agent.rankedWorklist')}</p>
        </div>
        <button
          type="button"
          className="btn btn--quiet"
          onClick={() => loadWorklist({ silent: true })}
          disabled={!isOnline || loading || refreshing}
          aria-busy={refreshing}
        >
          <RefreshIcon size={16} />
          <span>{refreshing ? t('agent.refreshing') : t('common.refresh')}</span>
        </button>
      </section>

      {(!isOnline || usingCache) && <OfflineBanner savedAt={cacheSavedAt} />}

      <section className="shift-bar" aria-label={t('agent.shiftAria')}>
        <div className="shift-bar__head">
          <div>
            <p className="shift-bar__title">
              {isShiftActive ? t('agent.shiftActive') : t('agent.shiftOff')}
            </p>
            {!isOnline && !isShiftActive ? (
              <p className="shift-bar__sub">{t('agent.shiftNeedsConnection')}</p>
            ) : isShiftActive ? (
              <p className="shift-bar__sub">
                {t('agent.shiftOnDesc')}
                {!isOnline ? ` ${t('agent.shiftPausedOffline')}` : ''}
                {lastPingAt ? ` ${t('agent.shiftLastUpdate', { time: formatDateTime(lastPingAt, lang) })}` : ''}
              </p>
            ) : (
              <p className="shift-bar__sub">
                {t('agent.shiftOffDesc')}
              </p>
            )}
          </div>
          <button
            type="button"
            className={`btn ${isShiftActive ? 'btn--danger' : ''}`}
            disabled={loadingShift || toggling || !isOnline}
            aria-busy={toggling}
            onClick={isShiftActive ? endShift : startShift}
          >
            <MapPinIcon size={16} />
            <span>{isShiftActive ? t('agent.endShift') : t('agent.startShift')}</span>
          </button>
        </div>

        {shiftError && (
          <div className="notice notice--error" role="alert">
            <span className="notice__icon"><AlertIcon size={16} /></span>
            <span>{shiftError}</span>
          </div>
        )}

        {isShiftActive && gpsError && (
          <div className="notice notice--warning" role="alert">
            <span className="notice__icon"><AlertIcon size={16} /></span>
            <div className="form-stack">
              <span>{gpsError}</span>
              <button type="button" className="btn btn--quiet" onClick={retryPing}>
                {t('common.retry')}
              </button>
            </div>
          </div>
        )}
      </section>

      <section className="summary-strip" aria-label={t('agent.todaySummaryAria')}>
        <div className="summary-stat">
          <span className="summary-stat__value num">{summary ? summary.open_cases : '—'}</span>
          <span className="summary-stat__label">{t('agent.openCases')}</span>
        </div>
        <div className="summary-stat">
          <span className="summary-stat__value num">{summary ? summary.high_risk_count : '—'}</span>
          <span className="summary-stat__label">{t('agent.highRisk')}</span>
        </div>
        <div className="summary-stat">
          <span className="summary-stat__value num">{summary ? summary.visits_today : '—'}</span>
          <span className="summary-stat__label">{t('agent.visitsToday')}</span>
        </div>
      </section>

      <Link to="/agent/route" className="route-worklist-link">
        <span className="route-worklist-link__left">
          <span className="route-worklist-link__icon"><RouteIcon size={20} /></span>
          <span className="route-worklist-link__text">
            <span className="route-worklist-link__title">{t('routePlan.worklistLinkTitle')}</span>
            <span className="route-worklist-link__sub">{t('routePlan.worklistLinkSub')}</span>
          </span>
        </span>
      </Link>

      <section className="filters-row" aria-label={t('agent.filterAria')}>
        <div className="field">
          <label className="sr-only" htmlFor="filter-status">{t('agent.filterStatusAria')}</label>
          <select
            id="filter-status"
            className="filter-control"
            value={statusFilter}
            onChange={(e) => updateFilter('status', e.target.value)}
          >
            {STATUS_OPTION_KEYS.map((opt) => (
              <option key={opt.value || 'all'} value={opt.value}>
                {t(opt.labelKey)}
              </option>
            ))}
          </select>
        </div>

        <div className="field">
          <label className="sr-only" htmlFor="filter-risk">{t('agent.filterRiskAria')}</label>
          <select
            id="filter-risk"
            className="filter-control"
            value={bandFilter}
            onChange={(e) => updateFilter('risk_band', e.target.value)}
          >
            {BAND_OPTION_KEYS.map((opt) => (
              <option key={opt.value || 'all'} value={opt.value}>
                {t(opt.labelKey)}
              </option>
            ))}
          </select>
        </div>
      </section>

      {error && (
        <div className="notice notice--error" role="alert">
          <span className="notice__icon"><AlertIcon size={16} /></span>
          <div className="form-stack">
            <span>{error}</span>
            <button
              type="button"
              className="btn btn--quiet"
              onClick={() => loadWorklist()}
            >
              {t('pay.tryAgain')}
            </button>
          </div>
        </div>
      )}

      {loading && (
        <div className="skeleton-stack" role="status" aria-label={t('agent.loadingWorklist')}>
          <div className="skeleton-card" />
          <div className="skeleton-card" />
          <div className="skeleton-card" />
        </div>
      )}

      {!loading && !error && filteredCases.length === 0 && (
        <section className="empty-state">
          <h2 className="empty-state__title">{t('agent.noMatchingCases')}</h2>
          <p className="empty-state__body">
            {statusFilter || bandFilter
              ? t('agent.noMatchingFiltered')
              : t('agent.noAssignedCases')}
          </p>
          {statusFilter || bandFilter ? (
            <button type="button" className="btn btn--secondary" onClick={clearFilters}>
              {t('agent.clearFilters')}
            </button>
          ) : (
            <button
              type="button"
              className="btn btn--secondary"
              onClick={() => loadWorklist({ silent: true })}
            >
              {t('agent.refreshWorklist')}
            </button>
          )}
        </section>
      )}

      {!loading && !error && filteredCases.length > 0 && (
        <ul className="case-list" aria-label={t('agent.assignedCasesAria')}>
          {filteredCases.map((item) => (
            <li key={item.id}>
              <Link to={`/agent/cases/${item.id}`} className="case-card">
                <div className="case-card__top">
                  <div>
                    <p className="case-card__name">{item.borrower_name}</p>
                    <p className="case-card__place">
                      {item.city} {item.pin_code}
                    </p>
                  </div>
                  <RiskBadge band={item.score_band} score={item.risk_score} />
                </div>

                <div className="case-card__metrics">
                  <span className="case-card__amount num">
                    {formatInr(item.overdue_amount, lang)}
                  </span>
                  <span className="case-card__dpd num">
                    {t('agent.daysPastDue', { count: item.dpd })}
                  </span>
                </div>

                <div className="case-card__chips">
                  <StatusChip status={item.status} />
                  <EscalationChip nextAction={item.next_action} />
                  {pendingCountByCase.get(Number(item.id)) > 0 && (
                    <span className="status-chip status-chip--warning">
                      <ClockIcon size={12} />
                      <span className="num">
                        {t('agent.waitingToSyncCount', { count: pendingCountByCase.get(Number(item.id)) })}
                      </span>
                    </span>
                  )}
                </div>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
