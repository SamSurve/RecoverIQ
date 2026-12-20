import { useState } from 'react';
import { managerApi } from '../api/client';
import { formatDateTime } from '../utils/format';
import { AlertIcon, CheckCircleIcon } from './Icons';
import { OverrideChip } from './StatusChip';

const BAND_SCORE_MAP = {
  HIGH: 75,
  MEDIUM: 47,
  LOW: 20,
};

export function ScoreOverridePanel({
  token,
  userRole,
  caseId,
  caseStatus,
  originalScore,
  effectiveScore,
  activeOverride,
  onUpdated,
}) {
  const isClosed = caseStatus === 'PAID' || caseStatus === 'CLOSED';
  const isL2 = userRole === 'L2_MANAGER';
  const [formOpen, setFormOpen] = useState(false);
  const [mode, setMode] = useState('band');
  const [newBand, setNewBand] = useState('HIGH');
  const [newScore, setNewScore] = useState(String(effectiveScore ?? originalScore ?? 50));
  const [expiresInDays, setExpiresInDays] = useState('7');
  const [reason, setReason] = useState('');
  const [saving, setSaving] = useState(false);
  const [confirmRevoke, setConfirmRevoke] = useState(false);
  const [feedback, setFeedback] = useState(null);

  const handleSave = async (event) => {
    event.preventDefault();
    if (saving || isClosed) return;

    const cleanedReason = reason.trim();
    if (cleanedReason.length < 10) {
      setFeedback({ type: 'error', text: 'Reason must be at least 10 characters.' });
      return;
    }

    const daysNum = Number(expiresInDays);
    if (!Number.isInteger(daysNum) || daysNum < 1 || daysNum > 30) {
      setFeedback({ type: 'error', text: 'Expiry must be a whole number between 1 and 30 days.' });
      return;
    }

    let targetScore = BAND_SCORE_MAP[newBand];
    const payload = { reason: cleanedReason, expires_in_days: daysNum };
    if (mode === 'band') {
      payload.new_band = newBand;
    } else {
      const parsed = Number(newScore);
      if (!Number.isInteger(parsed) || parsed < 0 || parsed > 100 || String(newScore).trim() === '') {
        setFeedback({ type: 'error', text: 'Score must be a whole number between 0 and 100.' });
        return;
      }
      targetScore = parsed;
      payload.new_score = parsed;
    }

    if (isL2 && typeof originalScore === 'number' && Math.abs(targetScore - originalScore) > 30) {
      setFeedback({
        type: 'error',
        text: `L2 Managers can override a score by at most 30 points (computed: ${originalScore}, requested: ${targetScore}).`,
      });
      return;
    }

    setSaving(true);
    setFeedback(null);
    try {
      await managerApi.setScoreOverride(token, caseId, payload);
      setFormOpen(false);
      setReason('');
      setFeedback({
        type: 'success',
        text: 'Score override saved. Original computed score and history remain unchanged.',
      });
      if (typeof onUpdated === 'function') await onUpdated();
    } catch (err) {
      setFeedback({
        type: 'error',
        text: err?.message || 'Unable to save score override.',
      });
    } finally {
      setSaving(false);
    }
  };

  const handleRevoke = async () => {
    if (saving || isClosed) return;
    setSaving(true);
    setFeedback(null);
    try {
      await managerApi.revokeScoreOverride(token, caseId);
      setConfirmRevoke(false);
      setFeedback({
        type: 'success',
        text: 'Override revoked. Queue ordering and routing now use the computed score.',
      });
      if (typeof onUpdated === 'function') await onUpdated();
    } catch (err) {
      setFeedback({
        type: 'error',
        text: err?.message || 'Unable to revoke score override.',
      });
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className="detail-section" aria-labelledby="drawer-override-heading">
      <div className="note-item__head">
        <h3 id="drawer-override-heading" className="section-heading">
          Score override
        </h3>
        <OverrideChip activeOverride={activeOverride} />
      </div>

      <dl className="kv-list">
        <div className="kv-item">
          <dt>Computed score</dt>
          <dd className="num">{originalScore ?? 'Unscored'}</dd>
        </div>
        <div className="kv-item">
          <dt>Effective score</dt>
          <dd className="num">{effectiveScore ?? originalScore ?? 'Unscored'}</dd>
        </div>
      </dl>

      {activeOverride?.active && (
        <div className="notice notice--warning" role="status">
          <span className="notice__icon"><AlertIcon size={16} /></span>
          <div className="form-stack">
            <span>
              Overridden from <strong className="num">{activeOverride.original_score}</strong> ({activeOverride.original_band})
              to <strong className="num">{activeOverride.override_score}</strong> ({activeOverride.override_band})
              by {activeOverride.created_by_name || 'Manager'} until{' '}
              <span className="num">{formatDateTime(activeOverride.expires_at)}</span>.
            </span>
            <span>Reason: {activeOverride.reason}</span>
          </div>
        </div>
      )}

      {feedback && (
        <div
          className={`notice ${feedback.type === 'success' ? 'notice--success' : 'notice--error'}`}
          role={feedback.type === 'success' ? 'status' : 'alert'}
        >
          <span className="notice__icon">
            {feedback.type === 'success' ? <CheckCircleIcon size={16} /> : <AlertIcon size={16} />}
          </span>
          <span>{feedback.text}</span>
        </div>
      )}

      {isClosed ? (
        <p className="detail-sub">Score overrides are disabled on paid or closed cases.</p>
      ) : (
        <>
          <p className="detail-sub">
            {isL2
              ? 'L2 Manager limit: own team only, up to +/-30 points from computed score.'
              : 'L1 Manager / Executive limit: full range 0 to 100.'}{' '}
            Computed score history is never overwritten.
          </p>

          {!formOpen && (
            <div className="drawer-pref-actions">
              <button
                type="button"
                className="btn btn--secondary"
                disabled={saving}
                onClick={() => {
                  setFeedback(null);
                  setConfirmRevoke(false);
                  setNewScore(String(effectiveScore ?? originalScore ?? 50));
                  setFormOpen(true);
                }}
              >
                {activeOverride?.active ? 'Replace override' : 'Set score override'}
              </button>
              {activeOverride?.active && !confirmRevoke && (
                <button
                  type="button"
                  className="btn btn--quiet"
                  disabled={saving}
                  onClick={() => {
                    setFeedback(null);
                    setConfirmRevoke(true);
                  }}
                >
                  Revoke override
                </button>
              )}
            </div>
          )}

          {confirmRevoke && activeOverride?.active && (
            <div className="notice" role="region" aria-label="Confirm revoke override">
              <div className="form-stack">
                <span>Revoke this override and return to computed score {originalScore}?</span>
                <div className="drawer-pref-actions">
                  <button type="button" className="btn" disabled={saving} onClick={handleRevoke}>
                    {saving ? 'Revoking…' : 'Confirm revoke'}
                  </button>
                  <button
                    type="button"
                    className="btn btn--secondary"
                    disabled={saving}
                    onClick={() => setConfirmRevoke(false)}
                  >
                    Cancel
                  </button>
                </div>
              </div>
            </div>
          )}

          {formOpen && (
            <form className="drawer-pref-form" onSubmit={handleSave} noValidate>
              <div className="field">
                <label className="field__label" htmlFor="override-mode-select">Override type</label>
                <select
                  id="override-mode-select"
                  className="field__control"
                  value={mode}
                  onChange={(e) => setMode(e.target.value)}
                  disabled={saving}
                >
                  <option value="band">Risk band (HIGH 75, MEDIUM 47, LOW 20)</option>
                  <option value="score">Exact score (0 to 100)</option>
                </select>
              </div>

              {mode === 'band' ? (
                <div className="field">
                  <label className="field__label" htmlFor="override-band-select">New risk band</label>
                  <select
                    id="override-band-select"
                    className="field__control"
                    value={newBand}
                    onChange={(e) => setNewBand(e.target.value)}
                    disabled={saving}
                  >
                    <option value="HIGH">High risk (maps to 75)</option>
                    <option value="MEDIUM">Medium risk (maps to 47)</option>
                    <option value="LOW">Low risk (maps to 20)</option>
                  </select>
                </div>
              ) : (
                <div className="field">
                  <label className="field__label" htmlFor="override-score-input">New score (0 to 100)</label>
                  <input
                    id="override-score-input"
                    type="number"
                    inputMode="numeric"
                    min="0"
                    max="100"
                    className="field__control num"
                    value={newScore}
                    onChange={(e) => setNewScore(e.target.value)}
                    disabled={saving}
                  />
                </div>
              )}

              <div className="field">
                <label className="field__label" htmlFor="override-expiry-input">Expires in days (1 to 30)</label>
                <input
                  id="override-expiry-input"
                  type="number"
                  inputMode="numeric"
                  min="1"
                  max="30"
                  className="field__control num"
                  value={expiresInDays}
                  onChange={(e) => setExpiresInDays(e.target.value)}
                  disabled={saving}
                />
              </div>

              <div className="field">
                <label className="field__label" htmlFor="override-reason-input">
                  Reason (required, at least 10 characters)
                </label>
                <textarea
                  id="override-reason-input"
                  className="field__control field__textarea"
                  placeholder="Explain why the queue priority is temporarily adjusted"
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  disabled={saving}
                  maxLength={500}
                />
              </div>

              <div className="drawer-pref-actions">
                <button type="submit" className="btn" disabled={saving}>
                  {saving ? 'Saving…' : 'Save override'}
                </button>
                <button
                  type="button"
                  className="btn btn--secondary"
                  disabled={saving}
                  onClick={() => {
                    setFormOpen(false);
                    setReason('');
                    setFeedback(null);
                  }}
                >
                  Cancel
                </button>
              </div>
            </form>
          )}
        </>
      )}
    </section>
  );
}
