import { useEffect, useRef, useState } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import { useT } from '../i18n';
import { AlertIcon } from './Icons';

const DEFAULT_CENTER = [19.4, 74.8];
const DEFAULT_ZOOM = 7;

function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function createAgentIcon(agent) {
  const isLive = agent.state === 'LIVE';
  const cls = isLive ? 'map-pin map-pin--agent-live' : 'map-pin map-pin--agent-stale';
  const badge = isLive ? 'LIVE' : 'STALE';
  return L.divIcon({
    className: 'map-div-icon',
    html: `<span class="${cls}"><strong>${escapeHtml(agent.agent_name)}</strong><em>${badge}</em></span>`,
    iconSize: [120, 32],
    iconAnchor: [60, 16],
  });
}

function createCaseIcon(riskBand) {
  const band = (riskBand || 'LOW').toUpperCase();
  const shape = band === 'HIGH' ? 'H' : band === 'MEDIUM' ? 'M' : 'L';
  const cls =
    band === 'HIGH'
      ? 'map-case-pin map-case-pin--high'
      : band === 'MEDIUM'
        ? 'map-case-pin map-case-pin--med'
        : 'map-case-pin map-case-pin--low';
  return L.divIcon({
    className: 'map-div-icon',
    html: `<span class="${cls}" aria-label="${escapeHtml(band)} risk">${shape}</span>`,
    iconSize: [24, 24],
    iconAnchor: [12, 12],
  });
}

function createTrailIcon(kind, label) {
  const cls = kind === 'VISIT' ? 'map-trail-pin map-trail-pin--visit' : 'map-trail-pin map-trail-pin--ping';
  return L.divIcon({
    className: 'map-div-icon',
    html: `<span class="${cls}">${escapeHtml(label)}</span>`,
    iconSize: [22, 22],
    iconAnchor: [11, 11],
  });
}

function createRouteStopIcon(stopNumber, riskBand) {
  const band = String(riskBand || '').toUpperCase();
  const bandCls =
    band === 'HIGH'
      ? 'map-route-pin--high'
      : band === 'MEDIUM'
        ? 'map-route-pin--med'
        : 'map-route-pin--low';
  return L.divIcon({
    className: 'map-div-icon',
    html: `<span class="map-route-pin ${bandCls}" aria-label="Stop ${escapeHtml(stopNumber)}">${escapeHtml(stopNumber)}</span>`,
    iconSize: [28, 28],
    iconAnchor: [14, 14],
  });
}

function createRouteStartIcon() {
  return L.divIcon({
    className: 'map-div-icon',
    html: '<span class="map-route-pin map-route-pin--start" aria-label="Start">S</span>',
    iconSize: [28, 28],
    iconAnchor: [14, 14],
  });
}

const RISK_PRIORITY = {
  LOW: 1,
  MEDIUM: 2,
  HIGH: 3,
};

function getRiskPriority(riskBand) {
  return RISK_PRIORITY[String(riskBand || '').toUpperCase()] || 0;
}

export function LeafletMap({
  agents = [],
  cases = [],
  showAgents = true,
  showCases = true,
  trailPings = [],
  trailVisits = [],
  routeStart = null,
  routeStops = [],
  focusTarget = null,
  autoFitKey = 'default',
  ariaLabel,
}) {
  const { t } = useT();
  const effectiveAriaLabel = ariaLabel || t('map.ariaLabel');
  const containerRef = useRef(null);
  const mapRef = useRef(null);
  const layerGroupRef = useRef(null);
  const fittedKeyRef = useRef('');
  const [tileError, setTileError] = useState(false);

  useEffect(() => {
    const el = containerRef.current;
    if (!el || mapRef.current) return undefined;

    try {
      const map = L.map(el, {
        center: DEFAULT_CENTER,
        zoom: DEFAULT_ZOOM,
        scrollWheelZoom: true,
      });

      const tileLayer = L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a> contributors',
        maxZoom: 18,
      });
      tileLayer.on('tileerror', () => {
        setTileError(true);
      });
      tileLayer.addTo(map);

      const group = L.layerGroup().addTo(map);
      mapRef.current = map;
      layerGroupRef.current = group;

      return () => {
        map.remove();
        mapRef.current = null;
        layerGroupRef.current = null;
        fittedKeyRef.current = '';
      };
    } catch {
      setTileError(true);
      return undefined;
    }
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    const group = layerGroupRef.current;
    if (!map || !group) return;

    group.clearLayers();
    const bounds = [];

    if (showCases && cases.length > 0) {
      const sortedCases = [...cases].sort(
        (a, b) => getRiskPriority(a.risk_band) - getRiskPriority(b.risk_band),
      );
      sortedCases.forEach((item) => {
        if (typeof item.lat !== 'number' || typeof item.lng !== 'number') return;
        const priority = getRiskPriority(item.risk_band);
        const marker = L.marker([item.lat, item.lng], {
          icon: createCaseIcon(item.risk_band),
          title: `${item.case_reference} (${item.risk_band || 'UNSCORED'})`,
          zIndexOffset: priority * 100,
        });
        marker.bindPopup(
          `<div><strong>${escapeHtml(item.case_reference)}</strong><br/>` +
            `${escapeHtml(item.borrower_first_name)} (${escapeHtml(item.city)} ${escapeHtml(item.pin_code)})<br/>` +
            `${escapeHtml(t('map.riskLine', { band: item.risk_band || t('override.unscored'), score: item.risk_score ?? '' }))}<br/>` +
            `${escapeHtml(t('map.statusLine', { status: item.status }))}<br/>` +
            `<em>${escapeHtml(t('map.approxPinCentre'))}</em></div>`,
        );
        marker.addTo(group);
        bounds.push([item.lat, item.lng]);
      });
    }

    if (showAgents && agents.length > 0) {
      agents.forEach((agent) => {
        if (typeof agent.latitude !== 'number' || typeof agent.longitude !== 'number') return;
        const marker = L.marker([agent.latitude, agent.longitude], {
          icon: createAgentIcon(agent),
          title: `${agent.agent_name} - ${agent.state}`,
        });
        const statusText =
          agent.state === 'LIVE'
            ? `${t('map.live')} (${agent.last_seen_label})`
            : `${t('map.stale')} (${agent.last_seen_label})`;
        marker.bindPopup(
          `<div><strong>${escapeHtml(agent.agent_name)}</strong><br/>` +
            `${escapeHtml(statusText)}<br/>` +
            `${escapeHtml(t('map.openCasesLine', { count: agent.open_cases }))}</div>`,
        );
        marker.addTo(group);
        bounds.push([agent.latitude, agent.longitude]);
      });
    }

    if (trailPings.length > 0) {
      const coords = trailPings
        .filter((p) => typeof p.latitude === 'number' && typeof p.longitude === 'number')
        .map((p) => [p.latitude, p.longitude]);
      if (coords.length > 1) {
        L.polyline(coords, { weight: 3, opacity: 0.75 }).addTo(group);
      }
      trailPings.forEach((p, idx) => {
        const marker = L.marker([p.latitude, p.longitude], {
          icon: createTrailIcon('PING', String(idx + 1)),
          title: `Ping ${idx + 1}`,
        });
        marker.bindPopup(
          `<div><strong>${escapeHtml(t('map.pingTitle', { num: idx + 1 }))}</strong><br/>${escapeHtml(p.recorded_at)}</div>`,
        );
        marker.addTo(group);
        bounds.push([p.latitude, p.longitude]);
      });
    }

    if (trailVisits.length > 0) {
      trailVisits.forEach((v) => {
        const marker = L.marker([v.latitude, v.longitude], {
          icon: createTrailIcon('VISIT', 'V'),
          title: `Visit ${v.case_reference}`,
        });
        marker.bindPopup(
          `<div><strong>${escapeHtml(t('map.visitTitle', { ref: v.case_reference }))}</strong><br/>` +
            `${escapeHtml(t('map.outcomeLine', { outcome: v.outcome }))}<br/>${escapeHtml(v.checkin_time)}</div>`,
        );
        marker.addTo(group);
        bounds.push([v.latitude, v.longitude]);
      });
    }

    if (routeStops.length > 0) {
      const lineCoords = [];
      if (routeStart && typeof routeStart.lat === 'number' && typeof routeStart.lng === 'number') {
        lineCoords.push([routeStart.lat, routeStart.lng]);
        const startMarker = L.marker([routeStart.lat, routeStart.lng], {
          icon: createRouteStartIcon(),
          title: t('routePlan.startLabel'),
          zIndexOffset: 200,
        });
        startMarker.bindPopup(
          `<div><strong>${escapeHtml(t('routePlan.startLabel'))}</strong><br/>${escapeHtml(routeStart.label || '')}</div>`,
        );
        startMarker.addTo(group);
        bounds.push([routeStart.lat, routeStart.lng]);
      }

      routeStops.forEach((stop) => {
        if (typeof stop.lat !== 'number' || typeof stop.lng !== 'number') return;
        lineCoords.push([stop.lat, stop.lng]);
        const marker = L.marker([stop.lat, stop.lng], {
          icon: createRouteStopIcon(stop.stop_number, stop.risk_band),
          title: `#${stop.stop_number} ${stop.case_reference}`,
          zIndexOffset: 300 + (routeStops.length - stop.stop_number),
        });
        marker.bindPopup(
          `<div><strong>#${escapeHtml(stop.stop_number)} · ${escapeHtml(stop.case_reference)}</strong><br/>` +
            `${escapeHtml(stop.first_name)} (${escapeHtml(stop.city)} ${escapeHtml(stop.pin_code)})<br/>` +
            `${escapeHtml(t('map.riskLine', { band: stop.risk_band || t('override.unscored'), score: stop.risk_score ?? '' }))}<br/>` +
            `${escapeHtml(t('routePlan.legDistancePopup', { km: stop.distance_from_prev_km }))}<br/>` +
            `<em>${escapeHtml(t('map.approxPinCentre'))}</em></div>`,
        );
        marker.addTo(group);
        bounds.push([stop.lat, stop.lng]);
      });

      if (lineCoords.length > 1) {
        L.polyline(lineCoords, { weight: 3, opacity: 0.8, dashArray: '6 4' }).addTo(group);
      }
    }

    if (bounds.length > 0 && fittedKeyRef.current !== autoFitKey) {
      try {
        map.fitBounds(bounds, { padding: [36, 36], maxZoom: 13 });
        fittedKeyRef.current = autoFitKey;
      } catch {
        // Ignore fitBounds errors in minimal test viewports.
      }
    }
  }, [agents, cases, showAgents, showCases, trailPings, trailVisits, routeStart, routeStops, autoFitKey, t]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !focusTarget) return;
    if (typeof focusTarget.lat === 'number' && typeof focusTarget.lng === 'number') {
      try {
        map.setView([focusTarget.lat, focusTarget.lng], focusTarget.zoom || 13, { animate: true });
      } catch {
        // Ignore in headless environments.
      }
    }
  }, [focusTarget]);

  return (
    <div className="map-wrapper">
      {tileError && (
        <div className="notice notice--warning" role="status">
          <span className="notice__icon"><AlertIcon size={16} /></span>
          <span>{t('map.tileLoadError')}</span>
        </div>
      )}
      <div
        ref={containerRef}
        className="leaflet-canvas"
        role="region"
        aria-label={effectiveAriaLabel}
      />
    </div>
  );
}
