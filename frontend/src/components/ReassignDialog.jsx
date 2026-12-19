import { useEffect, useState } from 'react';
import { managerApi } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { formatCaseReference } from '../utils/masking';
import { AlertIcon } from './Icons';
import { ModalDialog } from './ModalDialog';

export function ReassignDialog({ caseItem, agents, onClose, onReassigned }) {
  const { token } = useAuth();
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
      setError('Select an active agent to assign this case.');
      return;
    }
    if (!reason.trim()) {
      setError('Enter a reason for the reassignment.');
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
      setError(err.message || 'Could not reassign this case.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <ModalDialog
      open={Boolean(caseItem)}
      title={`Reassign ${caseRef}`}
      description={`Pin code ${caseItem.pin_code || 'unknown'}. Reassignment appends to the case allocation history.`}
      onClose={onClose}
      busy={saving}
    >
      {!confirming ? (
        <form className="form-stack" onSubmit={handleReview} noValidate>
          <div className="field">
            <label className="field__label" htmlFor="reassign-agent">Target agent</label>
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
              <option value="">Choose an agent</option>
              {activeAgents.map((agent) => (
                <option key={agent.id} value={agent.id}>
                  {agent.full_name} ({agent.open_cases}/{agent.capacity} open)
                </option>
              ))}
            </select>
            {chosenAgent && (
              <span className="field__helper num">
                Covers pins: {chosenAgent.pin_codes?.length ? chosenAgent.pin_codes.join(', ') : 'none listed'}
              </span>
            )}
          </div>

          <div className="field">
            <label className="field__label" htmlFor="reassign-reason">Reason (required)</label>
            <textarea
              id="reassign-reason"
              className="field__control field__textarea"
              placeholder="Balancing workload or covering pin code"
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
              Cancel
            </button>
            <button type="submit" className="btn">
              Review reassignment
            </button>
          </div>
        </form>
      ) : (
        <div className="form-stack">
          <div className="notice notice--warning" role="status">
            <span className="notice__icon"><AlertIcon size={16} /></span>
            <span>
              Confirm reassigning <strong>{caseRef}</strong> to{' '}
              <strong>{chosenAgent?.full_name}</strong> ({chosenAgent?.open_cases}/
              {chosenAgent?.capacity} open). Reason: {reason.trim()}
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
              Back
            </button>
            <button
              type="button"
              className="btn"
              disabled={saving}
              aria-busy={saving}
              onClick={handleConfirm}
            >
              {saving && <span className="spinner" aria-hidden="true" />}
              <span>{saving ? 'Reassigning…' : 'Confirm reassignment'}</span>
            </button>
          </div>
        </div>
      )}
    </ModalDialog>
  );
}
