import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { agentApi } from '../api/client';
import { AlertIcon, ClockIcon, MapPinIcon, RefreshIcon } from '../components/Icons';
import { OfflineBanner } from '../components/OfflineBanner';
import { RiskBadge } from '../components/RiskBadge';
import { EscalationChip, StatusChip } from '../components/StatusChip';
import { useAuth } from '../context/AuthContext';
import { useOffline } from '../context/OfflineContext';
import { useShiftLocation } from '../hooks/useShiftLocation';
import { getWorklistCache, saveWorklistCache } from '../offline/idb';
import { formatDateTime, formatInr, pluralize } from '../utils/format';

const STATUS_OPTIONS = [
  { value: '', label: 'All statuses' },
  { value: 'ASSIGNED', label: 'Assigned' },
  { value: 'IN_PROGRESS', label: 'In progress' },
  { value: 'PROMISE_MADE', label: 'Promise made' },
  { value: 'DISPUTED', label: 'Disputed' },
];

const BAND_OPTIONS = [
  { value: '', label: 'All risk bands' },
  { value: 'HIGH', label: 'HIGH (60+)' },
  { value: 'MEDIUM', label: 'MEDIUM (35–59)' },
  { value: 'LOW', label: 'LOW (under 35)' },
];

export function AgentHomePage() {
  const { token, user } = useAuth();
  const { isOnline, pendingItems, syncVersion } = useOffline();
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
        // Save the full unfiltered worklist snapshot so offline filters keep all cases.
        if (!statusFilter) {
          saveWorklistCache(user.id, { summary: summaryData, items }).catch(() => {});
        }
      } catch (err) {
        if (err?.status === 0) {
          const hit = await applyCachedWorklist(user.id);
          if (!hit) {
            setError('You are offline and no saved worklist is available yet.');
          }
        } else {
          setError(err.message || 'Could not load your worklist.');
        }
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [token, user?.id, statusFilter, isOnline, applyCachedWorklist],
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
      <section className="home-head" aria-label="Agent header">
        <div>
          <h1 className="home-title">{user?.full_name || user?.username}</h1>
          <p className="home-subtitle">Ranked field worklist</p>
        </div>
        <button
          type="button"
          className="btn btn--quiet"
          onClick={() => loadWorklist({ silent: true })}
          disabled={!isOnline || loading || refreshing}
          aria-busy={refreshing}
        >
          <RefreshIcon size={16} />
          <span>{refreshing ? 'Refreshing…' : 'Refresh'}</span>
        </button>
      </section>

      {(!isOnline || usingCache) && <OfflineBanner savedAt={cacheSavedAt} />}

      <section className="shift-bar" aria-label="Shift and location sharing">
        <div className="shift-bar__head">
          <div>
            <p className="shift-bar__title">
              {isShiftActive ? 'Shift active' : 'Shift off'}
            </p>
            {!isOnline && !isShiftActive ? (
              <p className="shift-bar__sub">Needs a connection to start live location sharing.</p>
            ) : isShiftActive ? (
              <p className="shift-bar__sub">
                Location sharing is ON while your shift is active.
                {!isOnline ? ' Paused while offline.' : ''}
                {lastPingAt ? ` Last update: ${formatDateTime(lastPingAt)}.` : ''}
              </p>
            ) : (
              <p className="shift-bar__sub">
                Location is never tracked when your shift is off.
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
            <span>{isShiftActive ? 'End shift' : 'Start shift'}</span>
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
                Retry
              </button>
            </div>
          </div>
        )}
      </section>

      <section className="summary-strip" aria-label="Today summary">
        <div className="summary-stat">
          <span className="summary-stat__value num">{summary ? summary.open_cases : '—'}</span>
          <span className="summary-stat__label">Open cases</span>
        </div>
        <div className="summary-stat">
          <span className="summary-stat__value num">{summary ? summary.high_risk_count : '—'}</span>
          <span className="summary-stat__label">High risk</span>
        </div>
        <div className="summary-stat">
          <span className="summary-stat__value num">{summary ? summary.visits_today : '—'}</span>
          <span className="summary-stat__label">Visits today</span>
        </div>
      </section>

      <section className="filters-row" aria-label="Filter worklist">
        <div className="field">
          <label className="sr-only" htmlFor="filter-status">Filter by status</label>
          <select
            id="filter-status"
            className="filter-control"
            value={statusFilter}
            onChange={(e) => updateFilter('status', e.target.value)}
          >
            {STATUS_OPTIONS.map((opt) => (
              <option key={opt.value || 'all'} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>

        <div className="field">
          <label className="sr-only" htmlFor="filter-risk">Filter by risk band</label>
          <select
            id="filter-risk"
            className="filter-control"
            value={bandFilter}
            onChange={(e) => updateFilter('risk_band', e.target.value)}
          >
            {BAND_OPTIONS.map((opt) => (
              <option key={opt.value || 'all'} value={opt.value}>
                {opt.label}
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
              Try again
            </button>
          </div>
        </div>
      )}

      {loading && (
        <div className="skeleton-stack" role="status" aria-label="Loading worklist">
          <div className="skeleton-card" />
          <div className="skeleton-card" />
          <div className="skeleton-card" />
        </div>
      )}

      {!loading && !error && filteredCases.length === 0 && (
        <section className="empty-state">
          <h2 className="empty-state__title">No matching cases</h2>
          <p className="empty-state__body">
            {statusFilter || bandFilter
              ? 'No assigned cases match the current filters.'
              : 'You have no assigned cases in your queue right now.'}
          </p>
          {statusFilter || bandFilter ? (
            <button type="button" className="btn btn--secondary" onClick={clearFilters}>
              Clear filters
            </button>
          ) : (
            <button
              type="button"
              className="btn btn--secondary"
              onClick={() => loadWorklist({ silent: true })}
            >
              Refresh worklist
            </button>
          )}
        </section>
      )}

      {!loading && !error && filteredCases.length > 0 && (
        <ul className="case-list" aria-label="Assigned cases">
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
                    {formatInr(item.overdue_amount)}
                  </span>
                  <span className="case-card__dpd num">
                    {pluralize(item.dpd, 'day')} past due
                  </span>
                </div>

                <div className="case-card__chips">
                  <StatusChip status={item.status} />
                  <EscalationChip nextAction={item.next_action} />
                  {pendingCountByCase.get(Number(item.id)) > 0 && (
                    <span className="status-chip status-chip--warning">
                      <ClockIcon size={12} />
                      <span className="num">
                        Waiting to sync ({pendingCountByCase.get(Number(item.id))})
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
