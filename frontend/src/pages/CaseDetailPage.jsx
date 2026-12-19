import { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { agentApi } from '../api/client';
import {
  AlertIcon,
  ArrowLeftIcon,
  CheckCircleIcon,
  MapPinIcon,
  PhoneIcon,
} from '../components/Icons';
import { RiskBadge } from '../components/RiskBadge';
import { StatusChip } from '../components/StatusChip';
import { useAuth } from '../context/AuthContext';
import { formatCoords, formatDateTime, formatInr } from '../utils/format';

const VISIT_OUTCOMES = [
  'Borrower met',
  'Promise discussed',
  'Family member met',
  'Premises locked',
  'Address not found',
];

const CALL_OUTCOMES = [
  'Spoke with borrower',
  'No answer',
  'Switched off',
  'Callback requested',
  'Number busy',
];

function geoErrorMessage(error) {
  if (!error) return 'Could not capture your location. Try again.';
  if (error.code === 1) {
    return 'Location permission was denied. Allow location access in your browser settings and tap Retry.';
  }
  if (error.code === 2) {
    return 'Location is unavailable right now. Move to an open area and tap Retry.';
  }
  if (error.code === 3) {
    return 'Location request timed out. Tap Retry to try again.';
  }
  return 'Could not capture your location. Tap Retry to try again.';
}

const EVENT_LABELS = {
  SCORE: 'Risk score',
  ALLOCATION: 'Allocation',
  VISIT: 'Visit',
  CALL: 'Call',
};

export function CaseDetailPage() {
  const { id } = useParams();
  const { token } = useAuth();

  const [detail, setDetail] = useState(null);
  const [timeline, setTimeline] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  // Visit check-in state
  const [locating, setLocating] = useState(false);
  const [geoError, setGeoError] = useState('');
  const [coords, setCoords] = useState(null);
  const [visitOutcome, setVisitOutcome] = useState(VISIT_OUTCOMES[0]);
  const [visitNotes, setVisitNotes] = useState('');
  const [savingVisit, setSavingVisit] = useState(false);
  const [visitFeedback, setVisitFeedback] = useState(null);

  // Call log state
  const [callOutcome, setCallOutcome] = useState(CALL_OUTCOMES[0]);
  const [callNotes, setCallNotes] = useState('');
  const [savingCall, setSavingCall] = useState(false);
  const [callFeedback, setCallFeedback] = useState(null);

  const loadCase = useCallback(async () => {
    if (!token || !id) return;
    setLoading(true);
    setError('');
    try {
      const [detailData, timelineData] = await Promise.all([
        agentApi.getCaseDetail(token, id),
        agentApi.getCaseTimeline(token, id),
      ]);
      setDetail(detailData);
      setTimeline(timelineData?.items || []);
    } catch (err) {
      setError(err.message || 'Could not load this case.');
    } finally {
      setLoading(false);
    }
  }, [token, id]);

  useEffect(() => {
    loadCase();
  }, [loadCase]);

  const captureLocation = () => {
    setGeoError('');
    setVisitFeedback(null);
    if (!navigator.geolocation) {
      setGeoError('This browser does not support GPS check-in.');
      return;
    }

    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      (position) => {
        setCoords({
          latitude: position.coords.latitude,
          longitude: position.coords.longitude,
          capturedAt: new Date().toISOString(),
        });
        setLocating(false);
      },
      (geoErr) => {
        setGeoError(geoErrorMessage(geoErr));
        setLocating(false);
      },
      { enableHighAccuracy: true, timeout: 12000, maximumAge: 0 },
    );
  };

  const handleVisitSubmit = async (event) => {
    event.preventDefault();
    if (!coords) {
      setGeoError('Capture your GPS location before saving the check-in.');
      return;
    }
    setSavingVisit(true);
    setVisitFeedback(null);
    try {
      const saved = await agentApi.createVisit(token, id, {
        latitude: coords.latitude,
        longitude: coords.longitude,
        outcome: visitOutcome,
        notes: visitNotes.trim() || null,
      });
      setVisitNotes('');
      setCoords(null);
      setVisitFeedback({
        type: 'success',
        text: `Check-in saved at ${formatDateTime(saved.checkin_time)}. Case status is now ${saved.case_status === 'IN_PROGRESS' ? 'In progress' : saved.case_status}.`,
      });
      await loadCase();
    } catch (err) {
      setVisitFeedback({
        type: 'error',
        text: err.message || 'Could not save the visit check-in.',
      });
    } finally {
      setSavingVisit(false);
    }
  };

  const handleCallSubmit = async (event) => {
    event.preventDefault();
    setSavingCall(true);
    setCallFeedback(null);
    try {
      const saved = await agentApi.createCall(token, id, {
        outcome: callOutcome,
        notes: callNotes.trim() || null,
      });
      setCallNotes('');
      setCallFeedback({
        type: 'success',
        text: `Call logged at ${formatDateTime(saved.sent_at)}.`,
      });
      const timelineData = await agentApi.getCaseTimeline(token, id);
      setTimeline(timelineData?.items || []);
    } catch (err) {
      setCallFeedback({
        type: 'error',
        text: err.message || 'Could not save the call log.',
      });
    } finally {
      setSavingCall(false);
    }
  };

  if (loading) {
    return (
      <>
        <Link to="/agent" className="back-link">
          <ArrowLeftIcon size={16} />
          <span>Back to worklist</span>
        </Link>
        <div className="skeleton-stack" role="status" aria-label="Loading case">
          <div className="skeleton-card" />
          <div className="skeleton-card" />
        </div>
      </>
    );
  }

  if (error || !detail) {
    return (
      <>
        <Link to="/agent" className="back-link">
          <ArrowLeftIcon size={16} />
          <span>Back to worklist</span>
        </Link>
        <div className="notice notice--error" role="alert">
          <span className="notice__icon"><AlertIcon size={16} /></span>
          <div className="form-stack">
            <span>{error || 'Case not found.'}</span>
            <button type="button" className="btn btn--quiet" onClick={loadCase}>
              Try again
            </button>
          </div>
        </div>
      </>
    );
  }

  const { borrower, account } = detail;

  return (
    <>
      <Link to="/agent" className="back-link">
        <ArrowLeftIcon size={16} />
        <span>Back to worklist</span>
      </Link>

      <header className="detail-header">
        <h1 className="detail-title">{borrower.full_name}</h1>
        <p className="detail-sub">
          {borrower.city}, {borrower.state} {borrower.pin_code}
        </p>
        <div className="case-card__chips">
          <RiskBadge band={detail.score_band} score={detail.risk_score} />
          <StatusChip status={detail.status} />
        </div>
      </header>

      <section className="detail-section" aria-labelledby="borrower-heading">
        <h2 id="borrower-heading" className="section-heading">Borrower</h2>
        <dl className="kv-list">
          <div className="kv-item">
            <dt>Phone</dt>
            <dd className="num">{borrower.phone}</dd>
          </div>
          <div className="kv-item">
            <dt>Language</dt>
            <dd>{borrower.preferred_language}</dd>
          </div>
          {borrower.email && (
            <div className="kv-item kv-item--wide">
              <dt>Email (masked)</dt>
              <dd>{borrower.email}</dd>
            </div>
          )}
          {borrower.address && (
            <div className="kv-item kv-item--wide">
              <dt>Area (city and pin)</dt>
              <dd>{borrower.address}</dd>
            </div>
          )}
        </dl>
        <p className="detail-sub">Phone, email, and street address are masked for your role.</p>
      </section>

      <section className="detail-section" aria-labelledby="account-heading">
        <h2 id="account-heading" className="section-heading">Loan account</h2>
        <dl className="kv-list">
          <div className="kv-item kv-item--wide">
            <dt>Account number</dt>
            <dd className="num">{account.account_number}</dd>
          </div>
          <div className="kv-item">
            <dt>Overdue amount</dt>
            <dd className="num">{formatInr(account.overdue_amount)}</dd>
          </div>
          <div className="kv-item">
            <dt>Days past due</dt>
            <dd className="num">{account.dpd}</dd>
          </div>
          <div className="kv-item">
            <dt>EMI amount</dt>
            <dd className="num">{formatInr(account.emi_amount)}</dd>
          </div>
          <div className="kv-item">
            <dt>Missed EMIs</dt>
            <dd className="num">{account.missed_emis}</dd>
          </div>
          <div className="kv-item">
            <dt>Loan amount</dt>
            <dd className="num">{formatInr(account.loan_amount)}</dd>
          </div>
          <div className="kv-item">
            <dt>Last payment</dt>
            <dd className="num">{account.last_payment_date || 'None recorded'}</dd>
          </div>
        </dl>
      </section>

      <section className="detail-section" aria-labelledby="score-heading">
        <h2 id="score-heading" className="section-heading">
          Risk score reasons
        </h2>
        <ul className="reason-list">
          {detail.reasons.map((reason) => (
            <li key={reason}>{reason}</li>
          ))}
        </ul>
      </section>

      <section className="action-panel" aria-labelledby="visit-heading">
        <h2 id="visit-heading" className="section-heading">Check in at location</h2>
        <button
          type="button"
          className="btn btn--secondary btn--full"
          onClick={captureLocation}
          disabled={locating || savingVisit}
          aria-busy={locating}
        >
          {locating ? <span className="spinner" aria-hidden="true" /> : <MapPinIcon size={18} />}
          <span>{locating ? 'Capturing GPS…' : coords ? 'Refresh GPS location' : 'Check in at location'}</span>
        </button>

        {geoError && (
          <div className="notice notice--error" role="alert">
            <span className="notice__icon"><AlertIcon size={16} /></span>
            <div className="form-stack">
              <span>{geoError}</span>
              <button type="button" className="btn btn--quiet" onClick={captureLocation}>
                Retry
              </button>
            </div>
          </div>
        )}

        {coords && (
          <div className="coords-box" role="status">
            <span className="num">Coordinates: {formatCoords(coords.latitude, coords.longitude)}</span>
            <span className="num">Captured: {formatDateTime(coords.capturedAt)}</span>
          </div>
        )}

        <form className="form-stack" onSubmit={handleVisitSubmit}>
          <div className="field">
            <label className="field__label" htmlFor="visit-outcome">Visit outcome</label>
            <select
              id="visit-outcome"
              className="field__control"
              value={visitOutcome}
              onChange={(e) => setVisitOutcome(e.target.value)}
              disabled={savingVisit}
            >
              {VISIT_OUTCOMES.map((opt) => (
                <option key={opt} value={opt}>{opt}</option>
              ))}
            </select>
          </div>

          <div className="field">
            <label className="field__label" htmlFor="visit-notes">Visit notes (optional)</label>
            <textarea
              id="visit-notes"
              className="field__control field__textarea"
              placeholder="Summary of the doorstep visit"
              value={visitNotes}
              onChange={(e) => setVisitNotes(e.target.value)}
              disabled={savingVisit}
              maxLength={2000}
            />
          </div>

          {visitFeedback && (
            <div
              className={`notice ${visitFeedback.type === 'success' ? 'notice--success' : 'notice--error'}`}
              role={visitFeedback.type === 'success' ? 'status' : 'alert'}
            >
              <span className="notice__icon">
                {visitFeedback.type === 'success' ? <CheckCircleIcon size={16} /> : <AlertIcon size={16} />}
              </span>
              <span>{visitFeedback.text}</span>
            </div>
          )}

          <button
            type="submit"
            className="btn btn--full"
            disabled={savingVisit || locating || !coords}
            aria-busy={savingVisit}
          >
            {savingVisit && <span className="spinner" aria-hidden="true" />}
            <span>{savingVisit ? 'Saving check-in…' : 'Save check-in'}</span>
          </button>
        </form>
      </section>

      <section className="action-panel" aria-labelledby="call-heading">
        <h2 id="call-heading" className="section-heading">Log a call</h2>
        <form className="form-stack" onSubmit={handleCallSubmit}>
          <div className="field">
            <label className="field__label" htmlFor="call-outcome">Call outcome</label>
            <select
              id="call-outcome"
              className="field__control"
              value={callOutcome}
              onChange={(e) => setCallOutcome(e.target.value)}
              disabled={savingCall}
            >
              {CALL_OUTCOMES.map((opt) => (
                <option key={opt} value={opt}>{opt}</option>
              ))}
            </select>
          </div>

          <div className="field">
            <label className="field__label" htmlFor="call-notes">Call notes (optional)</label>
            <textarea
              id="call-notes"
              className="field__control field__textarea"
              placeholder="Borrower response or next step"
              value={callNotes}
              onChange={(e) => setCallNotes(e.target.value)}
              disabled={savingCall}
              maxLength={2000}
            />
          </div>

          {callFeedback && (
            <div
              className={`notice ${callFeedback.type === 'success' ? 'notice--success' : 'notice--error'}`}
              role={callFeedback.type === 'success' ? 'status' : 'alert'}
            >
              <span className="notice__icon">
                {callFeedback.type === 'success' ? <CheckCircleIcon size={16} /> : <AlertIcon size={16} />}
              </span>
              <span>{callFeedback.text}</span>
            </div>
          )}

          <button
            type="submit"
            className="btn btn--secondary btn--full"
            disabled={savingCall}
            aria-busy={savingCall}
          >
            {savingCall ? <span className="spinner" aria-hidden="true" /> : <PhoneIcon size={18} />}
            <span>{savingCall ? 'Saving call…' : 'Save call log'}</span>
          </button>
        </form>
      </section>

      <section className="detail-section" aria-labelledby="history-heading">
        <h2 id="history-heading" className="section-heading">Score history</h2>
        <ul className="history-list">
          {detail.score_history.map((entry) => (
            <li key={entry.id} className="history-item">
              <div className="timeline-item__top">
                <span className="timeline-item__title num">
                  Score {entry.score} ({entry.band})
                </span>
                <span className="timeline-item__time num">
                  {formatDateTime(entry.created_at)}
                </span>
              </div>
              <p className="timeline-item__detail">{entry.reasons.join('; ')}</p>
            </li>
          ))}
        </ul>
      </section>

      <section className="detail-section" aria-labelledby="timeline-heading">
        <h2 id="timeline-heading" className="section-heading">Case timeline</h2>
        {timeline.length === 0 ? (
          <p className="home-subtitle">No activity recorded yet.</p>
        ) : (
          <ol className="timeline-list">
            {timeline.map((event) => (
              <li key={event.id} className="timeline-item">
                <div className="timeline-item__top">
                  <span className="timeline-item__title">
                    {EVENT_LABELS[event.event_type] || event.event_type}: {event.title}
                  </span>
                  <span className="timeline-item__time num">
                    {formatDateTime(event.timestamp)}
                  </span>
                </div>
                <p className="timeline-item__detail">{event.detail}</p>
                {typeof event.latitude === 'number' && typeof event.longitude === 'number' && (
                  <p className="timeline-item__time num">
                    GPS: {formatCoords(event.latitude, event.longitude)}
                  </p>
                )}
              </li>
            ))}
          </ol>
        )}
      </section>
    </>
  );
}
