import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { managerApi } from '../../api/client';
import { ApiErrorState } from '../../components/ApiErrorState';
import {
  AlertIcon,
  CheckCircleIcon,
  ClockIcon,
  HistoryIcon,
  PauseIcon,
  PlayIcon,
  RefreshIcon,
} from '../../components/Icons';
import { LeafletMap } from '../../components/LeafletMap';
import { useAuth } from '../../context/AuthContext';
import { pluralize } from '../../utils/format';

const AUTO_REFRESH_MS = 15 * 1000;

export function LiveMapPage() {
  const { token } = useAuth();
  const [liveAgents, setLiveAgents] = useState([]);
  const [mapCases, setMapCases] = useState([]);
  const [unmappedCount, setUnmappedCount] = useState(0);
  const [coordNote, setCoordNote] = useState('');
  const [showAgents, setShowAgents] = useState(true);
  const [showCases, setShowCases] = useState(true);
  const [paused, setPaused] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [focusTarget, setFocusTarget] = useState(null);
  const [lastUpdatedAt, setLastUpdatedAt] = useState(null);
  const [secondsAgo, setSecondsAgo] = useState(0);

  const fetchingRef = useRef(false);

  const loadMap = useCallback(
    async ({ silent = false } = {}) => {
      if (!token || fetchingRef.current) return;
      fetchingRef.current = true;
      if (!silent) setLoading(true);
      setError('');
      try {
        const [locRes, casesRes] = await Promise.all([
          managerApi.getLiveLocations(token),
          managerApi.getMapCases(token),
        ]);
        setLiveAgents(locRes?.items || []);
        setMapCases(casesRes?.items || []);
        setUnmappedCount(casesRes?.unmapped_count || 0);
        setCoordNote(casesRes?.coord_source_note || '');
        setLastUpdatedAt(Date.now());
        setSecondsAgo(0);
      } catch (err) {
        setError(err.message || 'Unable to load live map data.');
      } finally {
        fetchingRef.current = false;
        setLoading(false);
      }
    },
    [token],
  );

  useEffect(() => {
    loadMap();
  }, [loadMap]);

  useEffect(() => {
    if (paused) return undefined;
    const poll = window.setInterval(() => {
      loadMap({ silent: true });
    }, AUTO_REFRESH_MS);
    return () => window.clearInterval(poll);
  }, [paused, loadMap]);

  useEffect(() => {
    if (!lastUpdatedAt) return undefined;
    const tick = window.setInterval(() => {
      setSecondsAgo(Math.max(0, Math.floor((Date.now() - lastUpdatedAt) / 1000)));
    }, 1000);
    return () => window.clearInterval(tick);
  }, [lastUpdatedAt]);

  return (
    <>
      <header className="mgr-page-head">
        <div className="mgr-page-head__text">
          <h1 className="mgr-page-title">Live map</h1>
          <p className="mgr-page-subtitle">
            Active-shift agents inside your team only. No location history is shown on this screen.
          </p>
        </div>
        <div className="mgr-page-actions">
          <span className="mgr-panel__meta num" role="status">
            {lastUpdatedAt ? `Updated ${pluralize(secondsAgo, 'second')} ago` : 'Loading…'}
          </span>
          <button
            type="button"
            className="btn btn--secondary"
            onClick={() => setPaused((prev) => !prev)}
          >
            {paused ? <PlayIcon size={16} /> : <PauseIcon size={16} />}
            <span>{paused ? 'Resume auto-refresh' : 'Pause auto-refresh'}</span>
          </button>
          <button
            type="button"
            className="btn btn--secondary"
            onClick={() => loadMap({ silent: true })}
            disabled={loading}
          >
            <RefreshIcon size={16} />
            <span>Refresh</span>
          </button>
          <Link to="/map/trail" className="btn">
            <HistoryIcon size={16} />
            <span>Agent trail</span>
          </Link>
        </div>
      </header>

      <div className="map-controls-bar">
        <label className="toggle-row" htmlFor="toggle-layer-agents">
          <input
            id="toggle-layer-agents"
            type="checkbox"
            checked={showAgents}
            onChange={(e) => setShowAgents(e.target.checked)}
          />
          <span>Agents ({liveAgents.length})</span>
        </label>
        <label className="toggle-row" htmlFor="toggle-layer-cases">
          <input
            id="toggle-layer-cases"
            type="checkbox"
            checked={showCases}
            onChange={(e) => setShowCases(e.target.checked)}
          />
          <span>Cases ({mapCases.length})</span>
        </label>
        <div className="map-legend" aria-label="Map legend">
          <span className="map-legend__item">
            <span className="legend-shape legend-shape--high" aria-hidden="true">H</span>
            <span>High risk</span>
          </span>
          <span className="map-legend__item">
            <span className="legend-shape legend-shape--med" aria-hidden="true">M</span>
            <span>Medium risk</span>
          </span>
          <span className="map-legend__item">
            <span className="legend-shape legend-shape--low" aria-hidden="true">L</span>
            <span>Low risk</span>
          </span>
        </div>
      </div>

      {loading && (
        <section className="mgr-panel mgr-panel--padded" role="status" aria-label="Loading live map">
          <div className="skeleton-card" />
        </section>
      )}

      {!loading && error && (
        <ApiErrorState
          title="Could not load live map"
          message={error}
          onRetry={() => loadMap()}
        />
      )}

      {!loading && !error && (
        <div className="map-layout">
          <section className="mgr-panel map-sidebar" aria-labelledby="active-agents-heading">
            <div className="mgr-panel__head">
              <h2 id="active-agents-heading" className="mgr-panel__title">Agents on shift</h2>
              <span className="mgr-panel__meta num">{liveAgents.length}</span>
            </div>

            {liveAgents.length === 0 ? (
              <div className="empty-state">
                <p className="empty-state__title">No agents on shift right now</p>
                <p className="empty-state__body">
                  Location sharing is only active when a field agent starts a shift from their mobile app.
                </p>
              </div>
            ) : (
              <ul className="agent-map-list">
                {liveAgents.map((agent) => {
                  const isLive = agent.state === 'LIVE';
                  return (
                    <li key={agent.agent_id}>
                      <button
                        type="button"
                        className="agent-map-btn"
                        disabled={!agent.has_position}
                        onClick={() => {
                          if (agent.has_position) {
                            setFocusTarget({
                              lat: agent.latitude,
                              lng: agent.longitude,
                              zoom: 14,
                              ts: Date.now(),
                            });
                          }
                        }}
                      >
                        <div className="timeline-item__top">
                          <span className="data-table__primary">{agent.agent_name}</span>
                          <span
                            className={`status-chip ${
                              isLive ? 'status-chip--success' : 'status-chip--warning'
                            }`}
                          >
                            {isLive ? <CheckCircleIcon size={12} /> : <ClockIcon size={12} />}
                            <span>{isLive ? 'Live' : `Stale (${agent.minutes_since_ping} min)`}</span>
                          </span>
                        </div>
                        <span className="data-table__secondary num">
                          {agent.last_seen_label}, {pluralize(agent.open_cases, 'open case')}
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}

            <div className="mgr-sidebar__footer">
              <p className="mgr-sidebar__note">
                {coordNote || 'Case pins use approximate pin-code centres.'}
                {unmappedCount > 0 ? ` ${unmappedCount} case(s) had no matching pin-code centre.` : ''}
              </p>
            </div>
          </section>

          <section className="mgr-panel map-stage" aria-label="Interactive field map">
            <LeafletMap
              agents={liveAgents}
              cases={mapCases}
              showAgents={showAgents}
              showCases={showCases}
              focusTarget={focusTarget}
              ariaLabel="Live agent and case map"
            />
          </section>
        </div>
      )}

      <div className="notice" role="note">
        <span className="notice__icon"><AlertIcon size={16} /></span>
        <span>
          Privacy notice: pings are stored only during an active shift, viewed only by authorized team managers, and retained for 7 days by default.
        </span>
      </div>
    </>
  );
}
