import { useEffect, useState } from 'react';
import { agentApi } from '../api/client';
import { generateClientActionId } from '../offline/privacy';
import {
  formatDate,
  formatInr,
  formatNextAction,
  getTodayDateInputValue,
} from '../utils/format';
import { AlertIcon, CheckCircleIcon, ClockIcon } from './Icons';
import { PromiseStatusChip } from './StatusChip';

export function PromiseSection({
  token,
  caseId,
  caseLabel,
  caseStatus,
  nextAction,
  nextActionNote,
  amountDue,
  promises,
  pendingPromises = [],
  isOnline = true,
  onQueueOffline,
  onUpdated,
  prefill,
}) {
  const defaultDue = Number(amountDue ?? 0);
  const [promisedDate, setPromisedDate] = useState(getTodayDateInputValue());
  const [promisedAmount, setPromisedAmount] = useState(defaultDue > 0 ? String(defaultDue) : '');
  const [note, setNote] = useState('');
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState('');
  const [feedback, setFeedback] = useState(null);

  // Cancel confirmation step state (no window.confirm)
  const [confirmCancelId, setConfirmCancelId] = useState(null);
  const [cancelReason, setCancelReason] = useState('');
  const [cancelling, setCancelling] = useState(false);
  const [cancelError, setCancelError] = useState('');

  useEffect(() => {
    const numericDue = Number(amountDue ?? 0);
    setPromisedAmount(numericDue > 0 ? String(numericDue) : '');
  }, [amountDue]);

  useEffect(() => {
    if (!prefill || !prefill.date) return;
    setPromisedDate(prefill.date);
    if (prefill.note) {
      setNote(String(prefill.note).slice(0, 1000));
    }
    setFormError('');
    setFeedback({
      type: 'info',
      text: 'Prefilled from borrower note. Review and click Record promise to save.',
    });
  }, [prefill]);

  const openPromise = promises.find((p) => p.status === 'OPEN') || null;
  const latestPromise = openPromise || promises[0] || null;
  const isSettled = caseStatus === 'PAID' || caseStatus === 'CLOSED';
  const isDisputed = caseStatus === 'DISPUTED';

  const handleRecordPromise = async (event) => {
    event.preventDefault();
    setFormError('');
    setFeedback(null);

    if (!promisedDate) {
      setFormError('Choose a promised payment date.');
      return;
    }
    const numericAmt = Number(promisedAmount);
    if (!Number.isFinite(numericAmt) || numericAmt <= 0) {
      setFormError('Enter an amount greater than 0.');
      return;
    }

    setSaving(true);
    const clientActionId = generateClientActionId();
    const capturedAt = new Date().toISOString();
    const promisePayload = {
      promised_date: promisedDate,
      promised_amount: numericAmt.toFixed(2),
      note: note.trim() || null,
    };

    try {
      if (!isOnline) {
        if (typeof onQueueOffline !== 'function') {
          throw new Error('Needs a connection to record a promise.');
        }
        await onQueueOffline({
          type: 'PROMISE',
          caseId,
          caseLabel,
          payload: promisePayload,
          capturedAt,
          clientActionId,
        });
        setNote('');
        setFeedback({
          type: 'info',
          text: `Saved offline and waiting to sync: ${formatInr(promisePayload.promised_amount)} due ${formatDate(promisePayload.promised_date)}. Server will validate on sync.`,
        });
        return;
      }

      const created = await agentApi.createPromise(token, caseId, {
        ...promisePayload,
        client_action_id: clientActionId,
        captured_at: capturedAt,
      });
      setNote('');
      setFeedback({
        type: 'success',
        text: `Promise recorded for ${formatInr(created.promised_amount)} due ${formatDate(created.promised_date)}.`,
      });
      await onUpdated();
    } catch (err) {
      if (err?.status === 0 && typeof onQueueOffline === 'function') {
        try {
          await onQueueOffline({
            type: 'PROMISE',
            caseId,
            caseLabel,
            payload: promisePayload,
            capturedAt,
            clientActionId,
          });
          setNote('');
          setFeedback({
            type: 'info',
            text: `Connection dropped. Saved offline and waiting to sync: ${formatInr(promisePayload.promised_amount)} due ${formatDate(promisePayload.promised_date)}.`,
          });
          return;
        } catch (queueErr) {
          setFormError(queueErr.message || 'Could not save the promise offline.');
          return;
        }
      }
      setFormError(err.message || 'Could not record the promise.');
    } finally {
      setSaving(false);
    }
  };

  const handleConfirmCancel = async (promiseId) => {
    const trimmed = cancelReason.trim();
    if (!trimmed) {
      setCancelError('Enter a reason to cancel this promise.');
      return;
    }
    setCancelError('');
    setCancelling(true);
    setFeedback(null);
    try {
      await agentApi.cancelPromise(token, promiseId, trimmed);
      setConfirmCancelId(null);
      setCancelReason('');
      setFeedback({
        type: 'success',
        text: 'Promise cancelled. You can record a new promise now.',
      });
      await onUpdated();
    } catch (err) {
      setCancelError(err.message || 'Could not cancel this promise.');
    } finally {
      setCancelling(false);
    }
  };

  return (
    <section className="action-panel" aria-labelledby="promise-heading">
      <h2 id="promise-heading" className="section-heading">Promise to pay</h2>

      {latestPromise && (
        <div className="promise-summary">
          <div className="promise-summary__head">
            <PromiseStatusChip status={latestPromise.status} />
            <span className="promise-summary__amount">
              {formatInr(latestPromise.promised_amount)}
            </span>
          </div>
          <p className="promise-summary__meta num">
            Promised date: {formatDate(latestPromise.promised_date)}
          </p>
          {latestPromise.note && (
            <p className="promise-summary__meta">{latestPromise.note}</p>
          )}
          {latestPromise.status === 'CANCELLED' && latestPromise.cancel_reason && (
            <p className="promise-summary__meta">
              Cancellation reason: {latestPromise.cancel_reason}
            </p>
          )}
          {(nextAction || latestPromise.escalated_to_username) && (
            <p className="promise-summary__meta">
              {nextAction ? `Next action: ${formatNextAction(nextAction)}` : ''}
              {nextAction && latestPromise.escalated_to_username ? ' (' : ''}
              {latestPromise.escalated_to_username ? `Escalated to ${latestPromise.escalated_to_username}` : ''}
              {nextAction && latestPromise.escalated_to_username ? ')' : ''}
            </p>
          )}
          {nextActionNote && (
            <p className="detail-sub">Manager note: {nextActionNote}</p>
          )}
          {latestPromise.status === 'KEPT' && caseStatus !== 'PAID' && caseStatus !== 'CLOSED' && (
            <p className="detail-sub">
              Promise was kept. Case stays open until full payment is confirmed by the gateway.
            </p>
          )}

          {openPromise && confirmCancelId !== openPromise.id && (
            <>
              <button
                type="button"
                className="btn btn--quiet"
                disabled={!isOnline}
                onClick={() => {
                  setConfirmCancelId(openPromise.id);
                  setCancelReason('');
                  setCancelError('');
                }}
              >
                Cancel promise
              </button>
              {!isOnline && (
                <p className="detail-sub">Cancelling a promise needs a connection.</p>
              )}
            </>
          )}

          {openPromise && confirmCancelId === openPromise.id && (
            <div className="form-stack" role="region" aria-label="Confirm cancel promise">
              <div className="field">
                <label className="field__label" htmlFor={`cancel-reason-${openPromise.id}`}>
                  Reason for cancelling
                </label>
                <input
                  id={`cancel-reason-${openPromise.id}`}
                  type="text"
                  className="field__control"
                  placeholder="Borrower asked to reschedule"
                  value={cancelReason}
                  onChange={(e) => {
                    setCancelReason(e.target.value);
                    setCancelError('');
                  }}
                  disabled={cancelling}
                  maxLength={500}
                  aria-invalid={Boolean(cancelError)}
                  aria-describedby={`cancel-error-${openPromise.id}`}
                />
                <span
                  id={`cancel-error-${openPromise.id}`}
                  className={`field__helper ${cancelError ? 'field__helper--error' : ''}`}
                  role={cancelError ? 'alert' : undefined}
                >
                  {cancelError || 'This cancellation is recorded in the audit trail.'}
                </span>
              </div>
              <div className="confirm-actions">
                <button
                  type="button"
                  className="btn btn--danger"
                  onClick={() => handleConfirmCancel(openPromise.id)}
                  disabled={cancelling}
                  aria-busy={cancelling}
                >
                  {cancelling && <span className="spinner" aria-hidden="true" />}
                  <span>{cancelling ? 'Cancelling…' : 'Confirm cancel'}</span>
                </button>
                <button
                  type="button"
                  className="btn btn--secondary"
                  onClick={() => {
                    setConfirmCancelId(null);
                    setCancelReason('');
                    setCancelError('');
                  }}
                  disabled={cancelling}
                >
                  Keep promise
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {feedback && (
        <div
          className={`notice ${
            feedback.type === 'success'
              ? 'notice--success'
              : feedback.type === 'info'
                ? 'notice--warning'
                : 'notice--error'
          }`}
          role={feedback.type === 'error' ? 'alert' : 'status'}
        >
          <span className="notice__icon">
            {feedback.type === 'success' ? <CheckCircleIcon size={16} /> : <AlertIcon size={16} />}
          </span>
          <span>{feedback.text}</span>
        </div>
      )}

      {pendingPromises.map((item) => (
        <div key={item.client_action_id} className="promise-summary">
          <div className="promise-summary__head">
            <span className="status-chip status-chip--warning">
              <ClockIcon size={12} />
              <span>Waiting to sync</span>
            </span>
            <span className="promise-summary__amount">
              {formatInr(item.payload?.promised_amount)}
            </span>
          </div>
          <p className="promise-summary__meta num">
            Promised date: {formatDate(item.payload?.promised_date)}
          </p>
          {item.payload?.note && <p className="promise-summary__meta">{item.payload.note}</p>}
        </div>
      ))}

      {!isSettled && !isDisputed && !openPromise && pendingPromises.length === 0 && (
        <form className="form-stack" onSubmit={handleRecordPromise} noValidate>
          <div className="field">
            <label className="field__label" htmlFor="promise-date">Promised date</label>
            <input
              id="promise-date"
              type="date"
              className="field__control num"
              value={promisedDate}
              onChange={(e) => {
                setPromisedDate(e.target.value);
                setFormError('');
              }}
              disabled={saving}
              aria-required="true"
            />
          </div>

          <div className="field">
            <label className="field__label" htmlFor="promise-amount">Promised amount (INR)</label>
            <input
              id="promise-amount"
              type="number"
              inputMode="decimal"
              step="0.01"
              min="0.01"
              className="field__control num"
              value={promisedAmount}
              onChange={(e) => {
                setPromisedAmount(e.target.value);
                setFormError('');
              }}
              disabled={saving}
              aria-required="true"
            />
          </div>

          <div className="field">
            <label className="field__label" htmlFor="promise-note">Note (optional)</label>
            <textarea
              id="promise-note"
              className="field__control field__textarea"
              placeholder="Summary of the repayment commitment"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              disabled={saving}
              maxLength={1000}
            />
          </div>

          {formError && (
            <div className="notice notice--error" role="alert">
              <span className="notice__icon"><AlertIcon size={16} /></span>
              <span>{formError}</span>
            </div>
          )}

          <button
            type="submit"
            className="btn btn--secondary btn--full"
            disabled={saving}
            aria-busy={saving}
          >
            {saving && <span className="spinner" aria-hidden="true" />}
            <span>{saving ? 'Recording promise…' : 'Record promise'}</span>
          </button>
        </form>
      )}

      {isDisputed && !openPromise && (
        <p className="detail-sub">
          Resolve the active dispute before recording a new promise.
        </p>
      )}
    </section>
  );
}
