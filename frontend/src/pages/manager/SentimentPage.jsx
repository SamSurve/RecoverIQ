import { useCallback, useEffect, useState } from 'react';
import { managerApi } from '../../api/client';
import { ApiErrorState } from '../../components/ApiErrorState';
import {
  AlertIcon,
  CheckCircleIcon,
  DiamondIcon,
  KeyboardIcon,
  MicIcon,
  RefreshIcon,
} from '../../components/Icons';
import { SentimentMap } from '../../components/SentimentMap';
import { SentimentChip } from '../../components/StatusChip';
import { useAuth } from '../../context/AuthContext';
import { useT } from '../../i18n';
import { translateApiError } from '../../i18n/errorMap';
import { formatDateTime, formatLanguage, formatRatioPercent } from '../../utils/format';

const LEVEL_KEYS = [
  { value: 'state', labelKey: 'sentiment.levelState' },
  { value: 'city', labelKey: 'sentiment.levelCity' },
  { value: 'case', labelKey: 'sentiment.levelCase' },
];

export function SentimentPage() {
  const { token } = useAuth();
  const { t, lang } = useT();
  const [level, setLevel] = useState('state');
  const [fromDate, setFromDate] = useState('');
  const [toDate, setToDate] = useState('');
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const loadSentiment = useCallback(async () => {
    if (!token) return;
    if (fromDate && toDate && fromDate > toDate) {
      setError(t('sentiment.dateRangeError'));
      return;
    }
    setLoading(true);
    setError('');
    try {
      const res = await managerApi.getSentiment(token, {
        level,
        from: fromDate || undefined,
        to: toDate || undefined,
      });
      setData(res);
    } catch (err) {
      setError(translateApiError(err, t, 'sentiment.loadError'));
      setData(null);
    } finally {
      setLoading(false);
    }
  }, [token, level, fromDate, toDate, t]);

  useEffect(() => {
    loadSentiment();
  }, [loadSentiment]);

  const groups = data?.groups || [];
  const cases = data?.cases || [];
  const visibleGroups = groups.filter((g) => !g.suppressed);
  const isEmpty =
    !loading && !error && (level === 'case' ? cases.length === 0 : groups.length === 0);

  return (
    <>
      <header className="mgr-page-head">
        <div className="mgr-page-head__text">
          <h1 className="mgr-page-title">{t('sentiment.title')}</h1>
          <p className="mgr-page-subtitle">
            {t('sentiment.subtitle')}
          </p>
        </div>
        <div className="mgr-page-actions">
          <button
            type="button"
            className="btn btn--secondary"
            onClick={loadSentiment}
            disabled={loading}
          >
            <RefreshIcon size={16} />
            <span>{t('common.refresh')}</span>
          </button>
        </div>
      </header>

      <div className="notice notice--warning" role="note">
        <span className="notice__icon"><AlertIcon size={16} /></span>
        <span>
          {t('sentiment.disclaimer')}
          {data?.min_notes ? ` (${data.min_notes})` : ''}
          {data?.mood_rule ? ` ${data.mood_rule}` : ''}
        </span>
      </div>

      <section className="mgr-panel" aria-label={t('sentiment.filtersAria')}>
        <div className="sentiment-controls">
          <div className="sentiment-tabs" role="group" aria-label={t('sentiment.levelAria')}>
            {LEVEL_KEYS.map((opt) => (
              <button
                key={opt.value}
                type="button"
                className="sentiment-tab"
                aria-pressed={level === opt.value}
                onClick={() => setLevel(opt.value)}
              >
                {t(opt.labelKey)}
              </button>
            ))}
          </div>

          <div className="sentiment-dates">
            <div className="field">
              <label className="field__label" htmlFor="sentiment-from">{t('sentiment.from')}</label>
              <input
                id="sentiment-from"
                type="date"
                className="field__control num"
                value={fromDate}
                onChange={(e) => setFromDate(e.target.value)}
              />
            </div>
            <div className="field">
              <label className="field__label" htmlFor="sentiment-to">{t('sentiment.to')}</label>
              <input
                id="sentiment-to"
                type="date"
                className="field__control num"
                value={toDate}
                onChange={(e) => setToDate(e.target.value)}
              />
            </div>
            {(fromDate || toDate) && (
              <button
                type="button"
                className="btn btn--quiet"
                onClick={() => {
                  setFromDate('');
                  setToDate('');
                }}
              >
                {t('sentiment.clearDates')}
              </button>
            )}
          </div>
        </div>
      </section>

      {loading && (
        <div className="skeleton-stack" role="status" aria-label={t('sentiment.loading')}>
          <div className="skeleton-card" />
          <div className="skeleton-row" />
          <div className="skeleton-row" />
        </div>
      )}

      {!loading && error && (
        <ApiErrorState
          title={t('sentiment.loadErrorTitle')}
          message={error}
          onRetry={loadSentiment}
        />
      )}

      {isEmpty && (
        <section className="mgr-panel">
          <p className="home-subtitle">
            {t('sentiment.emptyBody')}
          </p>
        </section>
      )}

      {!loading && !error && !isEmpty && level !== 'case' && (
        <>
          <section className="mgr-panel" aria-labelledby="sentiment-map-heading">
            <div className="mgr-panel__head">
              <h2 id="sentiment-map-heading" className="section-heading">
                {t('sentiment.moodByLevel', { level: t(`sentiment.level${level.charAt(0).toUpperCase() + level.slice(1)}`) })}
              </h2>
              <div className="sentiment-legend" aria-label={t('map.legendAria')}>
                <span className="sentiment-legend__item">
                  <CheckCircleIcon size={14} />
                  <span>{t('sentiment.legendPositive')}</span>
                </span>
                <span className="sentiment-legend__item">
                  <DiamondIcon size={12} />
                  <span>{t('sentiment.legendMixed')}</span>
                </span>
                <span className="sentiment-legend__item">
                  <AlertIcon size={14} />
                  <span>{t('sentiment.legendNegative')}</span>
                </span>
              </div>
            </div>
            {visibleGroups.length > 0 ? (
              <SentimentMap groups={groups} level={level} />
            ) : (
              <p className="home-subtitle">
                {t('sentiment.noneMeetMin', { level, min: data?.min_notes ?? 3 })}
              </p>
            )}
            <p className="detail-sub">
              {data?.coord_source_note}
              {data?.unmapped_count > 0
                ? ` ${data.unmapped_count} note(s) had unmapped pin codes and are excluded from map bubbles.`
                : ''}
            </p>
          </section>

          <section className="mgr-panel" aria-labelledby="sentiment-table-heading">
            <h2 id="sentiment-table-heading" className="section-heading">
              {level === 'state' ? t('sentiment.statesSummary') : t('sentiment.citiesSummary')}
            </h2>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th scope="col">{level === 'state' ? t('sentiment.levelState') : t('sentiment.levelCity')}</th>
                    <th scope="col">{t('sentiment.colNotes')}</th>
                    <th scope="col">{t('sentiment.colPositive')}</th>
                    <th scope="col">{t('sentiment.colNeutral')}</th>
                    <th scope="col">{t('sentiment.colNegative')}</th>
                    <th scope="col">{t('sentiment.colAvgScore')}</th>
                    <th scope="col">{t('sentiment.colMood')}</th>
                  </tr>
                </thead>
                <tbody>
                  {groups.map((group) => (
                    <tr key={group.label}>
                      <td>{group.label}</td>
                      {group.suppressed ? (
                        <td colSpan={6} className="sentiment-suppressed">
                          {group.privacy_message || t('sentiment.suppressedDefault')}
                        </td>
                      ) : (
                        <>
                          <td className="num">{group.note_count}</td>
                          <td className="num">{formatRatioPercent(group.share_positive, lang)}</td>
                          <td className="num">{formatRatioPercent(group.share_neutral, lang)}</td>
                          <td className="num">{formatRatioPercent(group.share_negative, lang)}</td>
                          <td className="num">{Number(group.average_score ?? 0).toFixed(2)}</td>
                          <td><SentimentChip sentiment={group.mood} /></td>
                        </>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}

      {!loading && !error && !isEmpty && level === 'case' && (
        <section className="mgr-panel" aria-labelledby="sentiment-cases-heading">
          <h2 id="sentiment-cases-heading" className="section-heading">
            {t('sentiment.latestByCase')}
          </h2>
          <p className="detail-sub">
            {t('sentiment.latestByCaseSub')}
          </p>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">{t('escalations.colCase')}</th>
                  <th scope="col">{t('sentiment.colFirstName')}</th>
                  <th scope="col">{t('sentiment.colLocation')}</th>
                  <th scope="col">{t('sentiment.colLatestLabel')}</th>
                  <th scope="col">{t('sentiment.colLanguage')}</th>
                  <th scope="col">{t('sentiment.colSource')}</th>
                  <th scope="col">{t('sentiment.colCaptured')}</th>
                </tr>
              </thead>
              <tbody>
                {cases.map((item) => (
                  <tr key={item.case_id}>
                    <td className="num">{item.case_reference}</td>
                    <td>{item.borrower_first_name}</td>
                    <td>{[item.city, item.state].filter(Boolean).join(', ') || t('common.unknown')}</td>
                    <td><SentimentChip sentiment={item.latest_sentiment} /></td>
                    <td>{formatLanguage(item.latest_language)}</td>
                    <td>
                      <span className="note-source-chip">
                        {item.latest_source === 'VOICE' ? <MicIcon size={12} /> : <KeyboardIcon size={12} />}
                        <span>{item.latest_source === 'VOICE' ? t('notes.voiceLabel') : t('notes.typed')}</span>
                      </span>
                    </td>
                    <td className="num">{formatDateTime(item.latest_note_at, lang)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </>
  );
}
