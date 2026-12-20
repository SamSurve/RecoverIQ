import { useState } from 'react';
import { managerApi } from '../api/client';
import { useT } from '../i18n';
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
  const { t } = useT();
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
      setFeedback({ type: 'error', text: t('override.reasonMinError') });
      return;
    }

    const daysNum = Number(expiresInDays);
    if (!Number.isInteger(daysNum) || daysNum < 1 || daysNum > 30) {
      setFeedback({ type: 'error', text: t('override.expiryError') });
      return;
    }

    let targetScore = BAND_SCORE_MAP[newBand];
    const payload = { reason: cleanedReason, expires_in_days: daysNum };
    if (mode === 'band') {
      payload.new_band = newBand;
    } else {
      const parsed = Number(newScore);
      if (!Number.isInteger(parsed) || parsed < 0 || parsed > 100 || String(newScore).trim() === '') {
        setFeedback({ type: 'error', text: t('override.scoreRangeError') });
        return;
      }
      targetScore = parsed;
      payload.new_score = parsed;
    }

    if (isL2 && typeof originalScore === 'number' && Math.abs(targetScore - originalScore) > 30) {
      setFeedback({
        type: 'error',
        text: t('override.l2DeltaError', { computed: originalScore, requested: targetScore }),
      });
      return;
    }

    setSaving(true);
    setFeedback(null);
    try {
      await managerApi.setScoreOverride(token, caseId, payload);
      setFormOpen(false);
      setReason('');
      setFeedback({ type: 'success', text: t('override.savedSuccess') });
      if (typeof onUpdated === 'function') await onUpdated();
    } catch (err) {
      setFeedback({
        type: 'error',
        text: err?.message || t('override.saveError'),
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
      setFeedback({ type: 'success', text: t('override.revokedSuccess') });
      if (typeof onUpdated === 'function') await onUpdated();
    } catch (err) {
      setFeedback({
        type: 'error',
        text: err?.message || t('override.revokeError'),
      });
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className="detail-section" aria-labelledby="drawer-override-heading">
      <div className="note-item__head">
        <h3 id="drawer-override-heading" className="section-heading">
          {t('override.heading')}
        </h3>
        <OverrideChip activeOverride={activeOverride} />
      </div>

      <dl className="kv-list">
        <div className="kv-item">
          <dt>{t('override.computedScore')}</dt>
          <dd className="num">{originalScore ?? t('override.unscored')}</dd>
        </div>
        <div className="kv-item">
          <dt>{t('override.effectiveScore')}</dt>
          <dd className="num">{effectiveScore ?? originalScore ?? t('override.unscored')}</dd>
        </div>
      </dl>

      {activeOverride?.active && (
        <div className="notice notice--warning" role="status">
          <span className="notice__icon"><AlertIcon size={16} /></span>
          <div className="form-stack">
            <span>
              {t('override.activeBanner', {
                orig: activeOverride.original_score,
                origBand: activeOverride.original_band,
                next: activeOverride.override_score,
                nextBand: activeOverride.override_band,
                by: activeOverride.created_by_name || t('override.managerFallback'),
                until: formatDateTime(activeOverride.expires_at),
              })}
            </span>
            <span>{t('override.reasonLine', { reason: activeOverride.reason })}</span>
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
        <p className="detail-sub">{t('override.closedDisabled')}</p>
      ) : (
        <>
          <p className="detail-sub">
            {isL2 ? t('override.l2LimitHint') : t('override.l1ExecHint')}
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
                {activeOverride?.active ? t('override.replaceBtn') : t('override.setBtn')}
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
                  {t('override.revokeBtn')}
                </button>
              )}
            </div>
          )}

          {confirmRevoke && activeOverride?.active && (
            <div className="notice" role="region" aria-label={t('override.confirmRevokeAria')}>
              <div className="form-stack">
                <span>{t('override.confirmRevokeText', { score: originalScore })}</span>
                <div className="drawer-pref-actions">
                  <button type="button" className="btn" disabled={saving} onClick={handleRevoke}>
                    {saving ? t('override.revokingBtn') : t('override.confirmRevokeBtn')}
                  </button>
                  <button
                    type="button"
                    className="btn btn--secondary"
                    disabled={saving}
                    onClick={() => setConfirmRevoke(false)}
                  >
                    {t('common.cancel')}
                  </button>
                </div>
              </div>
            </div>
          )}

          {formOpen && (
            <form className="drawer-pref-form" onSubmit={handleSave} noValidate>
              <div className="field">
                <label className="field__label" htmlFor="override-mode-select">
                  {t('override.modeLabel')}
                </label>
                <select
                  id="override-mode-select"
                  className="field__control"
                  value={mode}
                  onChange={(e) => setMode(e.target.value)}
                  disabled={saving}
                >
                  <option value="band">{t('override.modeBand')}</option>
                  <option value="score">{t('override.modeScore')}</option>
                </select>
              </div>

              {mode === 'band' ? (
                <div className="field">
                  <label className="field__label" htmlFor="override-band-select">
                    {t('override.newBandLabel')}
                  </label>
                  <select
                    id="override-band-select"
                    className="field__control"
                    value={newBand}
                    onChange={(e) => setNewBand(e.target.value)}
                    disabled={saving}
                  >
                    <option value="HIGH">{t('override.bandHigh')}</option>
                    <option value="MEDIUM">{t('override.bandMedium')}</option>
                    <option value="LOW">{t('override.bandLow')}</option>
                  </select>
                </div>
              ) : (
                <div className="field">
                  <label className="field__label" htmlFor="override-score-input">
                    {t('override.newScoreLabel')}
                  </label>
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
                <label className="field__label" htmlFor="override-expiry-input">
                  {t('override.expiryLabel')}
                </label>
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
                  {t('override.reasonLabel')}
                </label>
                <textarea
                  id="override-reason-input"
                  className="field__control field__textarea"
                  placeholder={t('override.reasonPlaceholder')}
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  disabled={saving}
                  maxLength={500}
                />
              </div>

              <div className="drawer-pref-actions">
                <button type="submit" className="btn" disabled={saving}>
                  {saving ? t('override.savingBtn') : t('override.saveBtn')}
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
                  {t('common.cancel')}
                </button>
              </div>
            </form>
          )}
        </>
      )}
    </section>
  );
}
