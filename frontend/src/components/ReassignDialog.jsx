import { useEffect, useState } from 'react';
import { managerApi } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { useT } from '../i18n';
import { formatCaseReference } from '../utils/masking';
import { AlertIcon } from './Icons';
import { ModalDialog } from './ModalDialog';

export function ReassignDialog({ caseItem, agents, onClose, onReassigned }) {
  const { token } = useAuth();
  const { t } = useT();
  const [agentId, setAgentId] = useState('');
  const [reason, setReason] = useState('');
  const [error, setError] = useState('');
  const [confirming, setConfirming] = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (caseItem) {
      setAgentId('');
      setReason('');
      setError('');
      setConfirming(false);
      setSaving(false);
    }
  }, [caseItem]);

  if (!caseItem) return null;

  const caseId = caseItem.case_id ?? caseItem.id;
  const caseRef = formatCaseReference(caseId, caseItem.case_reference);
  const activeAgents = (agents || []).filter((agent) => agent.is_active);
  const chosenAgent = activeAgents.find((agent) => String(agent.id) === String(agentId)) || null;

  const handleReview = (event) => {
    event.preventDefault();
    setError('');
    if (!agentId) {
      setError(t('allocation.reassignDialog.selectAgentError'));
      return;
    }
    if (!reason.trim()) {
      setError(t('allocation.reassignDialog.reasonError'));
      return;
    }
    setConfirming(true);
  };

  const handleConfirm = async () => {
    if (saving || !chosenAgent) return;
    setSaving(true);
    setError('');
    try {
      const response = await managerApi.reassignCase(token, caseId, chosenAgent.id, reason.trim());
      if (typeof onReassigned === 'function') {
        onReassigned(response, chosenAgent);
      }
      onClose();
    } catch (err) {
      setConfirming(false);
      setError(err.message || t('allocation.reassignDialog.saveError'));
    } finally {
      setSaving(false);
    }
  };

  return (
    <ModalDialog
      open={Boolean(caseItem)}
      title={t('allocation.reassignDialog.title', { ref: caseRef })}
      description={t('allocation.reassignDialog.description', {
        pin: caseItem.pin_code || t('allocation.reassignDialog.unknownPin'),
      })}
      onClose={onClose}
      busy={saving}
    >
      {!confirming ? (
        <form className="form-stack" onSubmit={handleReview} noValidate>
          <div className="field">
            <label className="field__label" htmlFor="reassign-agent">
              {t('allocation.reassignDialog.targetAgent')}
            </label>
            <select
              id="reassign-agent"
              className="field__control"
              value={agentId}
              onChange={(e) => {
                setAgentId(e.target.value);
                setError('');
              }}
              aria-required="true"
              aria-invalid={Boolean(error) && !agentId}
            >
              <option value="">{t('allocation.reassignDialog.chooseAgent')}</option>
              {activeAgents.map((agent) => (
                <option key={agent.id} value={agent.id}>
                  {t('allocation.reassignDialog.openOption', {
                    name: agent.full_name,
                    open: agent.open_cases,
                    cap: agent.capacity,
                  })}
                </option>
              ))}
            </select>
            {chosenAgent && (
              <span className="field__helper num">
                {t('allocation.reassignDialog.coversPins', {
                  pins: chosenAgent.pin_codes?.length
                    ? chosenAgent.pin_codes.join(', ')
                    : t('allocation.reassignDialog.noneListed'),
                })}
              </span>
            )}
          </div>

          <div className="field">
            <label className="field__label" htmlFor="reassign-reason">
              {t('allocation.reassignDialog.reasonLabel')}
            </label>
            <textarea
              id="reassign-reason"
              className="field__control field__textarea"
              placeholder={t('allocation.reassignDialog.reasonPlaceholder')}
              value={reason}
              onChange={(e) => {
                setReason(e.target.value);
                setError('');
              }}
              maxLength={255}
              aria-required="true"
              aria-invalid={Boolean(error) && !reason.trim()}
            />
          </div>

          {error && (
            <div className="notice notice--error" role="alert">
              <span className="notice__icon"><AlertIcon size={16} /></span>
              <span>{error}</span>
            </div>
          )}

          <div className="modal-actions">
            <button type="button" className="btn btn--secondary" onClick={onClose}>
              {t('common.cancel')}
            </button>
            <button type="submit" className="btn">
              {t('allocation.reassignDialog.reviewBtn')}
            </button>
          </div>
        </form>
      ) : (
        <div className="form-stack">
          <div className="notice notice--warning" role="status">
            <span className="notice__icon"><AlertIcon size={16} /></span>
            <span>
              {t('allocation.reassignDialog.confirmText', {
                ref: caseRef,
                name: chosenAgent?.full_name || '',
                open: chosenAgent?.open_cases ?? 0,
                cap: chosenAgent?.capacity ?? 0,
                reason: reason.trim(),
              })}
            </span>
          </div>

          {error && (
            <div className="notice notice--error" role="alert">
              <span className="notice__icon"><AlertIcon size={16} /></span>
              <span>{error}</span>
            </div>
          )}

          <div className="modal-actions">
            <button
              type="button"
              className="btn btn--secondary"
              disabled={saving}
              onClick={() => setConfirming(false)}
            >
              {t('allocation.reassignDialog.backBtn')}
            </button>
            <button
              type="button"
              className="btn"
              disabled={saving}
              aria-busy={saving}
              onClick={handleConfirm}
            >
              {saving && <span className="spinner" aria-hidden="true" />}
              <span>
                {saving
                  ? t('allocation.reassignDialog.savingBtn')
                  : t('allocation.reassignDialog.confirmBtn')}
              </span>
            </button>
          </div>
        </div>
      )}
    </ModalDialog>
  );
}
