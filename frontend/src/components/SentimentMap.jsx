import { useEffect, useRef, useState } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import { useT } from '../i18n';
import { AlertIcon } from './Icons';

const DEFAULT_CENTER = [20.2, 75.5];
const DEFAULT_ZOOM = 5;

function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function moodGlyphAndText(mood, t) {
  const key = String(mood || '').toUpperCase();
  if (key === 'POSITIVE') {
    return { cls: 'sentiment-bubble--positive', symbol: '+', text: t('sentiment.moodPositive') };
  }
  if (key === 'NEGATIVE') {
    return { cls: 'sentiment-bubble--negative', symbol: '−', text: t('sentiment.moodNegative') };
  }
  return { cls: 'sentiment-bubble--mixed', symbol: '~', text: t('sentiment.moodMixed') };
}

function createMoodBubbleIcon(group, t) {
  const { cls, symbol, text } = moodGlyphAndText(group.mood, t);
  const count = Number(group.note_count || 0);
  const diameter = Math.min(72, Math.max(42, 34 + count * 4));
  const label = escapeHtml(group.city || group.state || group.label);
  return L.divIcon({
    className: 'map-div-icon',
    html:
      `<div class="sentiment-marker-wrap">` +
      `<span class="sentiment-bubble ${cls}" style="width:${diameter}px;height:${diameter}px;" ` +
      `aria-label="${escapeHtml(group.label)}: ${text}, ${count} notes">` +
      `<span>${symbol}</span><span class="num">${count}</span></span>` +
      `<span class="sentiment-bubble__label">${label}: ${text}</span>` +
      `</div>`,
    iconSize: [Math.max(diameter, 110), diameter + 24],
    iconAnchor: [Math.max(diameter, 110) / 2, diameter / 2],
  });
}

export function SentimentMap({ groups = [], level = 'state' }) {
  const { t } = useT();
  const containerRef = useRef(null);
  const mapRef = useRef(null);
  const layerGroupRef = useRef(null);
  const [tileError, setTileError] = useState(false);

  const visibleGroups = groups.filter(
    (g) => !g.suppressed && typeof g.lat === 'number' && typeof g.lng === 'number',
  );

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
        attribution:
          '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a> contributors',
        maxZoom: 18,
      });
      tileLayer.on('tileerror', () => {
        setTileError(true);
      });
      tileLayer.addTo(map);

      const layer = L.layerGroup().addTo(map);
      mapRef.current = map;
      layerGroupRef.current = layer;

      return () => {
        map.remove();
        mapRef.current = null;
        layerGroupRef.current = null;
      };
    } catch {
      setTileError(true);
      return undefined;
    }
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    const layer = layerGroupRef.current;
    if (!map || !layer) return;

    layer.clearLayers();
    const bounds = [];

    visibleGroups.forEach((group) => {
      const { text } = moodGlyphAndText(group.mood, t);
      const marker = L.marker([group.lat, group.lng], {
        icon: createMoodBubbleIcon(group, t),
        title: `${group.label}: ${text}`,
      });
      const posPct = `${((group.share_positive ?? 0) * 100).toFixed(0)}%`;
      const neuPct = `${((group.share_neutral ?? 0) * 100).toFixed(0)}%`;
      const negPct = `${((group.share_negative ?? 0) * 100).toFixed(0)}%`;
      marker.bindPopup(
        `<div><strong>${escapeHtml(group.label)}</strong><br/>` +
          `${escapeHtml(t('sentiment.moodLine', { mood: text }))}<br/>` +
          `${escapeHtml(t('sentiment.notesLine', { count: group.note_count }))}<br/>` +
          `${escapeHtml(t('sentiment.breakdownLine', { pos: posPct, neu: neuPct, neg: negPct }))}<br/>` +
          `${escapeHtml(t('sentiment.avgScoreLine', { score: group.average_score }))}<br/>` +
          `<em>${escapeHtml(t('sentiment.meanPinCentres'))}</em></div>`,
      );
      marker.addTo(layer);
      bounds.push([group.lat, group.lng]);
    });

    if (bounds.length > 0) {
      try {
        map.fitBounds(bounds, { padding: [48, 48], maxZoom: level === 'city' ? 8 : 6 });
      } catch {
        // Ignore fitBounds failures inside minimal test viewports.
      }
    }
  }, [visibleGroups, level, t]);

  return (
    <div className="map-wrapper">
      {tileError && (
        <div className="notice notice--warning" role="status">
          <span className="notice__icon"><AlertIcon size={16} /></span>
          <span>{t('sentiment.tileLoadError')}</span>
        </div>
      )}
      <div
        ref={containerRef}
        className="sentiment-map-canvas"
        role="region"
        aria-label={t('sentiment.mapAria', { level })}
      />
    </div>
  );
}
