import { useCallback, useEffect, useState } from 'react';
import { managerApi } from '../../api/client';
import { ApiErrorState } from '../../components/ApiErrorState';
import { AlertIcon, CheckCircleIcon, RefreshIcon } from '../../components/Icons';
import { ModalDialog } from '../../components/ModalDialog';
import { EscalationChip, StatusChip } from '../../components/StatusChip';
import { useAuth } from '../../context/AuthContext';
import {
  ESCALATION_ACTION_OPTIONS,
  formatDate,
  formatDateTime,
  formatNextAction,
  pluralize,
} from '../../utils/format';
import {
  formatAge,
  formatCaseReference,
  getFirstName,
  maskAccount,
} from '../../utils/masking';

export function EscalationsPage() {
  const { token, user } = useAuth();
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [feedback, setFeedback] = useState(null);

  const [activeTarget, setActiveTarget] = useState(null);
  const [nextAction, setNextAction] = useState('RE-VISIT');
  const [note, setNote] = useState('');
  const [formError, setFormError] = useState('');
  const [saving, setSaving] = useState(false);

  const loadEscalations = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError('');
    try {
      const response = await managerApi.listEscalations(token, { page: 1, pageSize: 50 });
      setItems(response?.items || []);
    } catch (err) {
      setError(err.message || 'Unable to load escalations.');
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    loadEscalations();
  }, [loadEscalations]);

  const openAcknowledge = (item) => {
    setActiveTarget(item);
    setNextAction(
      ESCALATION_ACTION_OPTIONS.some((opt) => opt.value === item.next_action)
        ? item.next_action
        : 'RE-VISIT',
    );
    setNote(item.next_action_note || '');
    setFormError('');
  };

  const handleAcknowledge = async (event) => {
    event.preventDefault();
    if (!activeTarget || saving) return;
    const trimmed = note.trim();
    if (!trimmed) {
      setFormError('Enter an acknowledgement note explaining the next action.');
      return;
    }
    setSaving(true);
    setFormError('');
    setFeedback(null);
    try {
      const res = await managerApi.acknowledgeEscalation(
        token,
        activeTarget.case_id,
        nextAction,
        trimmed,
      );
      setItems((prev) =>
        prev.map((row) =>
          row.case_id === activeTarget.case_id
            ? {
                ...row,
                next_action: res.next_action,
                next_action_note: res.note,
                acknowledged_by: res.acknowledged_by,
                acknowledged_by_name: user?.full_name || res.acknowledged_by,
                acknowledged_at: res.acknowledged_at,
                case_status: res.case_status,
              }
            : row,
        ),
      );
      const caseRef = formatCaseReference(activeTarget.case_id, activeTarget.case_reference);
      setFeedback({
        type: 'success',
        text: `Escalation for ${caseRef} acknowledged by ${res.acknowledged_by} on ${formatDateTime(res.acknowledged_at)}. Payment status is unchanged.`,
      });
      setActiveTarget(null);
      setNote('');
    } catch (err) {
      setFormError(err.message || 'Could not acknowledge this escalation.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <header className="mgr-page-head">
        <div className="mgr-page-head__text">
          <h1 className="mgr-page-title">Escalations</h1>
          <p className="mgr-page-subtitle">
            Broken-promise cases escalated to managers. Acknowledging records a next action without settling the case.
          </p>
        </div>
        <div className="mgr-page-actions">
          <button
            type="button"
            className="btn btn--secondary"
            onClick={loadEscalations}
            disabled={loading}
          >
            <RefreshIcon size={16} />
            <span>Refresh</span>
          </button>
        </div>
      </header>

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

      {loading && (
        <section className="mgr-panel mgr-panel--padded" role="status" aria-label="Loading escalations">
          <div className="skeleton-stack">
            <div className="skeleton-row" />
            <div className="skeleton-row" />
            <div className="skeleton-row" />
          </div>
        </section>
      )}

      {!loading && error && (
        <ApiErrorState
          title="Could not load escalations"
          message={error}
          onRetry={loadEscalations}
        />
      )}

      {!loading && !error && items.length === 0 && (
        <section className="empty-state">
          <h2 className="empty-state__title">No broken-promise escalations</h2>
          <p className="empty-state__body">
            When a borrower misses a promise past the grace period, it appears here for manager review.
          </p>
        </section>
      )}

      {!loading && !error && items.length > 0 && (
        <section className="mgr-panel" aria-label="Broken-promise escalations table">
          <div className="mgr-panel__head">
            <h2 className="mgr-panel__title">Escalated cases</h2>
            <span className="mgr-panel__meta num">{pluralize(items.length, 'case')}</span>
          </div>
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">Case</th>
                  <th scope="col">Borrower</th>
                  <th scope="col">Reason</th>
                  <th scope="col">Broken promise date</th>
                  <th scope="col" className="data-table__num">Score change</th>
                  <th scope="col">Escalated to</th>
                  <th scope="col">Age</th>
                  <th scope="col">Status and acknowledgement</th>
                  <th scope="col">Action</th>
                </tr>
              </thead>
              <tbody>
                {items.map((item) => {
                  const caseRef = formatCaseReference(item.case_id, item.case_reference);
                  const maskedAcc = maskAccount(item.masked_account || item.account_number);
                  const scoreText =
                    typeof item.score_before === 'number' && typeof item.score_after === 'number'
                      ? `${item.score_before} to ${item.score_after}`
                      : item.risk_score ?? '-';
                  return (
                    <tr key={`${item.case_id}-${item.promise_id}`}>
                      <td>
                        <span className="data-table__primary num">{caseRef}</span>
                        <span className="data-table__secondary num">{maskedAcc}</span>
                      </td>
                      <td>{getFirstName(item.borrower_name)}</td>
                      <td>{item.reason}</td>
                      <td className="num">{formatDate(item.promised_date)}</td>
                      <td className="data-table__num">{scoreText}</td>
                      <td>{item.escalated_to_username || 'Unassigned'}</td>
                      <td className="num">{formatAge(item.escalated_at)}</td>
                      <td>
                        <div className="case-card__chips">
                          <StatusChip status={item.case_status} />
                          <EscalationChip nextAction={item.next_action} />
                        </div>
                        {item.acknowledged_by ? (
                          <span className="data-table__secondary">
                            {formatNextAction(item.next_action)} by {item.acknowledged_by}
                            {item.acknowledged_at ? `, ${formatDateTime(item.acknowledged_at)}` : ''}
                          </span>
                        ) : (
                          <span className="data-table__secondary">
                            {formatNextAction(item.next_action) || 'Pending review'}
                          </span>
                        )}
                      </td>
                      <td>
                        <button
                          type="button"
                          className="btn btn--secondary"
                          onClick={() => openAcknowledge(item)}
                        >
                          {item.acknowledged_by ? 'Update action' : 'Acknowledge'}
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      )}

      <ModalDialog
        open={Boolean(activeTarget)}
        title={`Acknowledge ${formatCaseReference(activeTarget?.case_id, activeTarget?.case_reference)}`}
        description="Choose the next action and add a manager note. This never marks the case Paid or Closed."
        onClose={() => setActiveTarget(null)}
        busy={saving}
      >
        <form className="form-stack" onSubmit={handleAcknowledge} noValidate>
          <div className="field">
            <label className="field__label" htmlFor="ack-next-action">Next action</label>
            <select
              id="ack-next-action"
              className="field__control"
              value={nextAction}
              onChange={(e) => setNextAction(e.target.value)}
              disabled={saving}
            >
              {ESCALATION_ACTION_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>{opt.label}</option>
              ))}
            </select>
          </div>

          <div className="field">
            <label className="field__label" htmlFor="ack-note">Note (required)</label>
            <textarea
              id="ack-note"
              className="field__control field__textarea"
              placeholder="Assign senior field agent within 48 hours"
              value={note}
              onChange={(e) => {
                setNote(e.target.value);
                setFormError('');
              }}
              disabled={saving}
              maxLength={1000}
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

          <div className="modal-actions">
            <button
              type="button"
              className="btn btn--secondary"
              disabled={saving}
              onClick={() => setActiveTarget(null)}
            >
              Cancel
            </button>
            <button
              type="submit"
              className="btn"
              disabled={saving}
              aria-busy={saving}
            >
              {saving && <span className="spinner" aria-hidden="true" />}
              <span>{saving ? 'Saving…' : 'Confirm acknowledgement'}</span>
            </button>
          </div>
        </form>
      </ModalDialog>
    </>
  );
}
