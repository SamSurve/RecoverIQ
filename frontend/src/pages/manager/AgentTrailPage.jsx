import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { managerApi } from '../../api/client';
import { ApiErrorState } from '../../components/ApiErrorState';
import { ArrowLeftIcon, RefreshIcon } from '../../components/Icons';
import { LeafletMap } from '../../components/LeafletMap';
import { useAuth } from '../../context/AuthContext';
import { formatDateTime, getTodayDateInputValue } from '../../utils/format';

export function AgentTrailPage() {
  const { token } = useAuth();
  const [agents, setAgents] = useState([]);
  const [selectedAgentId, setSelectedAgentId] = useState('');
  const [selectedDate, setSelectedDate] = useState(getTodayDateInputValue());
  const [trail, setTrail] = useState(null);
  const [loadingAgents, setLoadingAgents] = useState(true);
  const [loadingTrail, setLoadingTrail] = useState(false);
  const [error, setError] = useState('');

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
        setError(err.message || 'Unable to load agents.');
      })
      .finally(() => setLoadingAgents(false));
  }, [token]);

  const loadTrail = useCallback(async () => {
    if (!token || !selectedAgentId || !selectedDate) return;
    setLoadingTrail(true);
    setError('');
    try {
      const res = await managerApi.getAgentTrail(token, selectedAgentId, selectedDate);
      setTrail(res);
    } catch (err) {
      setError(err.message || 'Unable to load agent trail.');
      setTrail(null);
    } finally {
      setLoadingTrail(false);
    }
  }, [token, selectedAgentId, selectedDate]);

  useEffect(() => {
    if (selectedAgentId) {
      loadTrail();
    }
  }, [selectedAgentId, selectedDate, loadTrail]);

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

  return (
    <>
      <header className="mgr-page-head">
        <div className="mgr-page-head__text">
          <Link to="/map" className="back-link">
            <ArrowLeftIcon size={16} />
            <span>Back to Live map</span>
          </Link>
          <h1 className="mgr-page-title">Agent trail</h1>
          <p className="mgr-page-subtitle">
            Only agents inside your visible team appear here. Viewing a trail writes a LOCATION_VIEWED audit entry (without coordinates).
          </p>
        </div>
        <div className="mgr-page-actions">
          <button
            type="button"
            className="btn btn--secondary"
            onClick={loadTrail}
            disabled={loadingTrail || !selectedAgentId}
          >
            <RefreshIcon size={16} />
            <span>Refresh</span>
          </button>
        </div>
      </header>

      <div className="mgr-filters">
        <div className="mgr-filter-field">
          <label className="field__label" htmlFor="trail-agent">Agent</label>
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
        <div className="mgr-filter-field">
          <label className="field__label" htmlFor="trail-date">Date</label>
          <input
            id="trail-date"
            type="date"
            className="field__control num"
            value={selectedDate}
            onChange={(e) => setSelectedDate(e.target.value)}
          />
        </div>
      </div>

      {error && (
        <ApiErrorState title="Could not load trail" message={error} onRetry={loadTrail} />
      )}

      {!error && (loadingAgents || loadingTrail) && (
        <section className="mgr-panel mgr-panel--padded" role="status" aria-label="Loading trail">
          <div className="skeleton-card" />
        </section>
      )}

      {!error && !loadingAgents && !loadingTrail && trail && (
        <div className="map-layout">
          <section className="mgr-panel map-sidebar" aria-labelledby="trail-timeline-heading">
            <div className="mgr-panel__head">
              <h2 id="trail-timeline-heading" className="mgr-panel__title">
                Visits and pings ({timelineEvents.length})
              </h2>
            </div>
            {timelineEvents.length === 0 ? (
              <div className="empty-state">
                <p className="empty-state__title">No activity on this date</p>
                <p className="empty-state__body">
                  Choose another date or start a shift from the agent app.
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
                    <span className="timeline-item__time num">{formatDateTime(ev.ts)}</span>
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
  );
}
