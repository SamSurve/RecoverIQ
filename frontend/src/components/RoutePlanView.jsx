import { Link } from 'react-router-dom';
import { useT } from '../i18n';
import { formatDateTime } from '../utils/format';
import { AlertIcon, ClockIcon, MapPinIcon, RouteIcon } from './Icons';
import { LeafletMap } from './LeafletMap';
import { RiskBadge } from './RiskBadge';
import { StatusChip } from './StatusChip';

function formatKm(value) {
  const num = Number(value ?? 0);
  if (!Number.isFinite(num)) return '0.00';
  return num.toFixed(2);
}

function formatSignedKm(value) {
  const num = Number(value ?? 0);
  if (!Number.isFinite(num)) return '0.00';
  const sign = num > 0 ? '+' : num < 0 ? '-' : '';
  return `${sign}${Math.abs(num).toFixed(2)}`;
}

function getStartSourceLabel(source, t) {
  if (source === 'ACTIVE_SHIFT_PING') return t('routePlan.startSourcePing');
  if (source === 'ASSIGNED_PIN_CODE') return t('routePlan.startSourcePin');
  return t('routePlan.startSourceNone');
}

function getStopNumClass(riskBand) {
  const band = String(riskBand || '').toUpperCase();
  if (band === 'HIGH') return 'route-stop-row__num route-stop-row__num--high';
  if (band === 'MEDIUM') return 'route-stop-row__num route-stop-row__num--medium';
  return 'route-stop-row__num route-stop-row__num--low';
}

export function RoutePlanView({
  plan,
  isAgent = false,
  splitLayout = false,
  isOfflineCache = false,
  savedAt = null,
  autoFitKey = 'route-default',
}) {
  const { t, lang } = useT();
  if (!plan) return null;

  const stops = Array.isArray(plan.stops) ? plan.stops : [];
  const unknown = Array.isArray(plan.location_unknown) ? plan.location_unknown : [];
  const totals = plan.totals || {};
  const weights = plan.weights || {};
  const startPoint = plan.start_point || {};
  const hasAny = stops.length > 0 || unknown.length > 0;
  const shownTotal = Number(totals.stop_count ?? stops.length) + Number(totals.truncated_count ?? 0);

  return (
    <div className="route-plan">
      {isOfflineCache && (
        <div className="notice notice--warning" role="status">
          <span className="notice__icon"><ClockIcon size={16} /></span>
          <span>
            {savedAt
              ? t('routePlan.savedRouteBanner', { savedAt: formatDateTime(savedAt, lang) })
              : t('routePlan.savedRouteBannerNoTime')}
          </span>
        </div>
      )}

      <div className="notice" role="note">
        <span className="notice__icon"><RouteIcon size={16} /></span>
        <span>{t('routePlan.disclaimer')}</span>
      </div>

      {plan.outside_visit_window && (
        <div className="notice notice--warning" role="status">
          <span className="notice__icon"><ClockIcon size={16} /></span>
          <span>
            {t('routePlan.visitWindowWarning', {
              start: plan.visit_window_start,
              end: plan.visit_window_end,
              tz: plan.timezone,
            })}
          </span>
        </div>
      )}

      {!hasAny && (
        <section className="empty-state">
          <h2 className="empty-state__title">{t('routePlan.emptyTitle')}</h2>
          <p className="empty-state__body">{t('routePlan.emptyBody')}</p>
        </section>
      )}

      {hasAny && (
        <>
          <section className="route-stats" aria-label={t('routePlan.straightLineTag')}>
            <div className="route-stat">
              <span className="route-stat__label">{t('routePlan.oldOrderLabel')}</span>
              <span className="route-stat__value num">
                {t('routePlan.kmValue', { km: formatKm(totals.current_order_total_km) })}
              </span>
              <span className="route-stat__tag">{t('routePlan.straightLineTag')}</span>
            </div>
            <div className="route-stat">
              <span className="route-stat__label">{t('routePlan.suggestedOrderLabel')}</span>
              <span className="route-stat__value num">
                {t('routePlan.kmValue', { km: formatKm(totals.suggested_total_km) })}
              </span>
              <span className="route-stat__tag">{t('routePlan.straightLineTag')}</span>
            </div>
            <div className="route-stat">
              <span className="route-stat__label">{t('routePlan.differenceLabel')}</span>
              <span className="route-stat__value num">
                {t('routePlan.kmValue', { km: formatSignedKm(totals.difference_km) })}
              </span>
              <span className="route-stat__tag">{t('routePlan.straightLineTag')}</span>
            </div>
          </section>

          <div className="route-meta-row">
            <span className="route-meta-item">
              <MapPinIcon size={14} />
              <span>
                {t('routePlan.startLabel')}: {getStartSourceLabel(startPoint.source, t)}
                {startPoint.label ? ` (${startPoint.label})` : ''}
              </span>
            </span>
            <span>
              {t('routePlan.weightsNote', {
                risk: weights.risk_weight ?? 1,
                distance: weights.distance_weight ?? 1,
                cap: weights.max_stops ?? 25,
              })}
            </span>
            <span>
              {t('routePlan.excludedNote', {
                disputed: totals.excluded_disputed ?? 0,
                promises: totals.excluded_future_promises ?? 0,
              })}
            </span>
          </div>

          {Number(totals.truncated_count ?? 0) > 0 && (
            <div className="notice notice--warning" role="note">
              <span className="notice__icon"><AlertIcon size={16} /></span>
              <span>
                {t('routePlan.truncatedNotice', {
                  shown: stops.length,
                  total: shownTotal,
                  cap: weights.max_stops ?? stops.length,
                })}
              </span>
            </div>
          )}

          {plan.time_capped && (
            <div className="notice notice--warning" role="note">
              <span className="notice__icon"><ClockIcon size={16} /></span>
              <span>{t('routePlan.timeCapNotice')}</span>
            </div>
          )}

          {stops.length > 0 && (
            <div className={`route-layout${splitLayout ? ' route-layout--split' : ''}`}>
              <section aria-labelledby="route-stops-heading">
                <h2 id="route-stops-heading" className="section-heading">
                  {t('routePlan.routeHeading')}
                </h2>
                <ol className="route-stop-list">
                  {stops.map((stop) => (
                    <li key={stop.case_id} className="route-stop-row">
                      <span
                        className={getStopNumClass(stop.risk_band)}
                        aria-label={t('routePlan.stopNumberLabel', { num: stop.stop_number })}
                      >
                        {stop.stop_number}
                      </span>
                      <div className="route-stop-row__body">
                        <div className="route-stop-row__head">
                          <span className="route-stop-row__title">
                            {stop.case_reference} · {stop.first_name}
                          </span>
                          <RiskBadge band={stop.risk_band} score={stop.risk_score} />
                        </div>
                        <p className="route-stop-row__meta">
                          {stop.city} {stop.pin_code}
                        </p>
                        <div className="route-stop-row__foot">
                          <span className="route-stop-row__dist">
                            {t('routePlan.legDistance', { km: formatKm(stop.distance_from_prev_km) })}
                            {' · '}
                            {t('routePlan.cumulativeDistance', { km: formatKm(stop.cumulative_km) })}
                          </span>
                          <StatusChip status={stop.status} />
                        </div>
                        {isAgent && (
                          <div>
                            <Link to={`/agent/cases/${stop.case_id}`} className="row-link-btn">
                              {t('routePlan.openCase')}
                            </Link>
                          </div>
                        )}
                      </div>
                    </li>
                  ))}
                </ol>
              </section>

              <section className="route-map-panel" aria-labelledby="route-map-heading">
                <h2 id="route-map-heading" className="section-heading">
                  {t('routePlan.mapHeading')}
                </h2>
                <div className="route-legend">
                  <span>{t('routePlan.legendStart')}</span>
                  <span>{t('routePlan.legendStops')}</span>
                </div>
                <LeafletMap
                  showAgents={false}
                  showCases={false}
                  routeStart={startPoint}
                  routeStops={stops}
                  autoFitKey={autoFitKey}
                  ariaLabel={t('routePlan.routeAria')}
                />
              </section>
            </div>
          )}

          {unknown.length > 0 && (
            <section aria-labelledby="route-unknown-heading">
              <h2 id="route-unknown-heading" className="section-heading">
                {t('routePlan.unknownHeading', { count: unknown.length })}
              </h2>
              <p className="home-subtitle">{t('routePlan.unknownSub')}</p>
              <ul className="route-stop-list">
                {unknown.map((item) => (
                  <li key={item.case_id} className="route-stop-row">
                    <span className="route-stop-row__num" aria-hidden="true">?</span>
                    <div className="route-stop-row__body">
                      <div className="route-stop-row__head">
                        <span className="route-stop-row__title">
                          {item.case_reference} · {item.first_name}
                        </span>
                        <RiskBadge band={item.risk_band} score={item.risk_score} />
                      </div>
                      <p className="route-stop-row__meta">
                        {item.city} {item.pin_code} · {t('routePlan.unknownReason')}
                      </p>
                      <div className="route-stop-row__foot">
                        <StatusChip status={item.status} />
                        {isAgent && (
                          <Link to={`/agent/cases/${item.case_id}`} className="row-link-btn">
                            {t('routePlan.openCase')}
                          </Link>
                        )}
                      </div>
                    </div>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </>
      )}
    </div>
  );
}
