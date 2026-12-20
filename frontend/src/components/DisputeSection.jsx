import { useState } from 'react';
import { agentApi } from '../api/client';
import { useT } from '../i18n';
import { translateApiError } from '../i18n/errorMap';
import {
  DISPUTE_REASON_OPTIONS,
  formatDisputeOutcome,
  formatDisputeReason,
} from '../utils/format';
import { AlertIcon, CheckCircleIcon, FlagIcon } from './Icons';
import { DisputeStatusChip } from './StatusChip';

export function DisputeSection({
  token,
  caseId,
  caseStatus,
  disputes,
  isOnline = true,
  onUpdated,
}) {
  const { t } = useT();
  const [reasonCode, setReasonCode] = useState(DISPUTE_REASON_OPTIONS[0].value);
  const [description, setDescription] = useState('');
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState('');
  const [feedback, setFeedback] = useState(null);

  const openDispute =
    disputes.find((d) => d.status === 'OPEN' || d.status === 'IN_REVIEW') || null;
  const latestDispute = openDispute || disputes[0] || null;
  const isSettled = caseStatus === 'PAID' || caseStatus === 'CLOSED';

  const handleRaiseDispute = async (event) => {
    event.preventDefault();
    setFormError('');
    setFeedback(null);

    const trimmed = description.trim();
    if (!trimmed) {
      setFormError(t('dispute.descriptionRequired'));
      return;
    }

    setSaving(true);
    try {
      const created = await agentApi.createDispute(token, caseId, {
        reason_code: reasonCode,
        description: trimmed,
      });
      setDescription('');
      setFeedback({
        type: 'success',
        text: t('dispute.raisedSuccess', { reason: formatDisputeReason(created.reason_code) }),
      });
      await onUpdated();
    } catch (err) {
      setFormError(translateApiError(err, t, 'dispute.raiseError'));
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className="action-panel" aria-labelledby="dispute-heading">
      <h2 id="dispute-heading" className="section-heading">{t('dispute.heading')}</h2>

      {latestDispute && (
        <div className="dispute-status-line">
          <div className="promise-summary__head">
            <DisputeStatusChip status={latestDispute.status} />
            <span className="contact-item__channel">
              {formatDisputeReason(latestDispute.reason_code)}
            </span>
          </div>
          <p className="promise-summary__meta">{latestDispute.description}</p>
          {latestDispute.owner_username && (
            <p className="detail-sub">{t('dispute.ownerMeta', { name: latestDispute.owner_username })}</p>
          )}
          {latestDispute.resolution_outcome && (
            <p className="promise-summary__meta">
              {t('dispute.outcomeMeta', { outcome: formatDisputeOutcome(latestDispute.resolution_outcome) })}
              {latestDispute.resolution_note ? ` (${latestDispute.resolution_note})` : ''}
            </p>
          )}
        </div>
      )}

      {!latestDispute && (
        <p className="detail-sub">{t('dispute.noDisputes')}</p>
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

      {!isSettled && !openDispute && (
        <form className="form-stack" onSubmit={handleRaiseDispute} noValidate>
          {!isOnline && (
            <div className="notice notice--warning" role="status">
              <span className="notice__icon"><AlertIcon size={16} /></span>
              <span>{t('dispute.needsConnection')}</span>
            </div>
          )}
          <div className="field">
            <label className="field__label" htmlFor="dispute-reason">{t('dispute.reasonLabel')}</label>
            <select
              id="dispute-reason"
              className="field__control"
              value={reasonCode}
              onChange={(e) => {
                setReasonCode(e.target.value);
                setFormError('');
              }}
              disabled={saving || !isOnline}
            >
              {DISPUTE_REASON_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>{formatDisputeReason(opt.value)}</option>
              ))}
            </select>
          </div>

          <div className="field">
            <label className="field__label" htmlFor="dispute-description">{t('dispute.descriptionLabel')}</label>
            <textarea
              id="dispute-description"
              className="field__control field__textarea"
              placeholder={t('dispute.descriptionPlaceholder')}
              value={description}
              onChange={(e) => {
                setDescription(e.target.value);
                setFormError('');
              }}
              disabled={saving || !isOnline}
              maxLength={2000}
              aria-required="true"
              aria-invalid={Boolean(formError)}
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
            disabled={saving || !isOnline}
            aria-busy={saving}
          >
            {saving ? <span className="spinner" aria-hidden="true" /> : <FlagIcon size={16} />}
            <span>{saving ? t('dispute.raisingDispute') : t('dispute.raiseDispute')}</span>
          </button>
        </form>
      )}
    </section>
  );
}
