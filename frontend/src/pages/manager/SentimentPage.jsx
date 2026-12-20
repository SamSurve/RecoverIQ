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
import { formatDateTime, formatLanguage, formatRatioPercent } from '../../utils/format';

const LEVELS = [
  { value: 'state', label: 'State' },
  { value: 'city', label: 'City' },
  { value: 'case', label: 'Case' },
];

export function SentimentPage() {
  const { token } = useAuth();
  const [level, setLevel] = useState('state');
  const [fromDate, setFromDate] = useState('');
  const [toDate, setToDate] = useState('');
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const loadSentiment = useCallback(async () => {
    if (!token) return;
    if (fromDate && toDate && fromDate > toDate) {
      setError("The 'from' date cannot be after the 'to' date.");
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
      setError(err?.message || 'Unable to load sentiment summary.');
      setData(null);
    } finally {
      setLoading(false);
    }
  }, [token, level, fromDate, toDate]);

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
          <h1 className="mgr-page-title">Sentiment</h1>
          <p className="mgr-page-subtitle">
            Rule-based sentiment from agents&apos; notes. Starter lexicon. Groups under the privacy minimum are hidden.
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
            <span>Refresh</span>
          </button>
        </div>
      </header>

      <div className="notice notice--warning" role="note">
        <span className="notice__icon"><AlertIcon size={16} /></span>
        <span>
          Sentiment is a transparent rule-based label from a starter lexicon (drafted for demo,
          to be reviewed by native speakers before real use), not a verdict about a person.
          {data?.min_notes ? ` Privacy minimum: ${data.min_notes} notes per group.` : ''}
          {data?.mood_rule ? ` Mood rule: ${data.mood_rule}` : ''}
        </span>
      </div>

      <section className="mgr-panel" aria-label="Sentiment filters">
        <div className="sentiment-controls">
          <div className="sentiment-tabs" role="group" aria-label="Aggregation level">
            {LEVELS.map((opt) => (
              <button
                key={opt.value}
                type="button"
                className="sentiment-tab"
                aria-pressed={level === opt.value}
                onClick={() => setLevel(opt.value)}
              >
                {opt.label}
              </button>
            ))}
          </div>

          <div className="sentiment-dates">
            <div className="field">
              <label className="field__label" htmlFor="sentiment-from">From</label>
              <input
                id="sentiment-from"
                type="date"
                className="field__control num"
                value={fromDate}
                onChange={(e) => setFromDate(e.target.value)}
              />
            </div>
            <div className="field">
              <label className="field__label" htmlFor="sentiment-to">To</label>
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
                Clear dates
              </button>
            )}
          </div>
        </div>
      </section>

      {loading && (
        <div className="skeleton-stack" role="status" aria-label="Loading sentiment summary">
          <div className="skeleton-card" />
          <div className="skeleton-row" />
          <div className="skeleton-row" />
        </div>
      )}

      {!loading && error && (
        <ApiErrorState
          title="Could not load sentiment"
          message={error}
          onRetry={loadSentiment}
        />
      )}

      {isEmpty && (
        <section className="mgr-panel">
          <p className="home-subtitle">
            No borrower notes found in your scope for the selected filters. Capture notes on a case or widen the date range.
          </p>
        </section>
      )}

      {!loading && !error && !isEmpty && level !== 'case' && (
        <>
          <section className="mgr-panel" aria-labelledby="sentiment-map-heading">
            <div className="mgr-panel__head">
              <h2 id="sentiment-map-heading" className="section-heading">
                Repayment mood by {level}
              </h2>
              <div className="sentiment-legend" aria-label="Mood shape and text legend">
                <span className="sentiment-legend__item">
                  <CheckCircleIcon size={14} />
                  <span>Circle (+): Positive</span>
                </span>
                <span className="sentiment-legend__item">
                  <DiamondIcon size={12} />
                  <span>Rounded square (~): Mixed</span>
                </span>
                <span className="sentiment-legend__item">
                  <AlertIcon size={14} />
                  <span>Square (−): Negative</span>
                </span>
              </div>
            </div>
            {visibleGroups.length > 0 ? (
              <SentimentMap groups={groups} level={level} />
            ) : (
              <p className="home-subtitle">
                No {level} groups currently meet the privacy minimum ({data?.min_notes ?? 3} notes).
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
              {level === 'state' ? 'States' : 'Cities'} summary
            </h2>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th scope="col">{level === 'state' ? 'State' : 'City'}</th>
                    <th scope="col">Notes</th>
                    <th scope="col">Positive</th>
                    <th scope="col">Neutral</th>
                    <th scope="col">Negative</th>
                    <th scope="col">Avg score</th>
                    <th scope="col">Mood</th>
                  </tr>
                </thead>
                <tbody>
                  {groups.map((group) => (
                    <tr key={group.label}>
                      <td>{group.label}</td>
                      {group.suppressed ? (
                        <td colSpan={6} className="sentiment-suppressed">
                          {group.privacy_message || 'Not enough notes to show (privacy minimum)'}
                        </td>
                      ) : (
                        <>
                          <td className="num">{group.note_count}</td>
                          <td className="num">{formatRatioPercent(group.share_positive)}</td>
                          <td className="num">{formatRatioPercent(group.share_neutral)}</td>
                          <td className="num">{formatRatioPercent(group.share_negative)}</td>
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
            Latest sentiment by case
          </h2>
          <p className="detail-sub">
            Shows borrower first name and masked case reference only. Note text is hidden on this summary view.
          </p>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">Case</th>
                  <th scope="col">First name</th>
                  <th scope="col">Location</th>
                  <th scope="col">Latest label</th>
                  <th scope="col">Language</th>
                  <th scope="col">Source</th>
                  <th scope="col">Captured</th>
                </tr>
              </thead>
              <tbody>
                {cases.map((item) => (
                  <tr key={item.case_id}>
                    <td className="num">{item.case_reference}</td>
                    <td>{item.borrower_first_name}</td>
                    <td>{[item.city, item.state].filter(Boolean).join(', ') || 'Unknown pin'}</td>
                    <td><SentimentChip sentiment={item.latest_sentiment} /></td>
                    <td>{formatLanguage(item.latest_language)}</td>
                    <td>
                      <span className="note-source-chip">
                        {item.latest_source === 'VOICE' ? <MicIcon size={12} /> : <KeyboardIcon size={12} />}
                        <span>{item.latest_source === 'VOICE' ? 'Voice' : 'Typed'}</span>
                      </span>
                    </td>
                    <td className="num">{formatDateTime(item.latest_note_at)}</td>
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
