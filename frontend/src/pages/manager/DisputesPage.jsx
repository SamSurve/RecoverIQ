import { useCallback, useEffect, useState } from 'react';
import { managerApi } from '../../api/client';
import { ApiErrorState } from '../../components/ApiErrorState';
import { AlertIcon, CheckCircleIcon, RefreshIcon } from '../../components/Icons';
import { ModalDialog } from '../../components/ModalDialog';
import { DisputeStatusChip, StatusChip } from '../../components/StatusChip';
import { useAuth } from '../../context/AuthContext';
import {
  DISPUTE_OUTCOME_OPTIONS,
  formatDateTime,
  formatDisputeOutcome,
  formatDisputeReason,
  pluralize,
} from '../../utils/format';
import {
  formatCaseReference,
  getFirstName,
  maskAccount,
} from '../../utils/masking';

const STATUS_FILTERS = [
  { value: '', label: 'All statuses' },
  { value: 'OPEN', label: 'Open' },
  { value: 'IN_REVIEW', label: 'In review' },
  { value: 'RESOLVED', label: 'Resolved' },
  { value: 'REJECTED', label: 'Rejected' },
];

export function DisputesPage() {
  const { token } = useAuth();
  const [statusFilter, setStatusFilter] = useState('');
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [feedback, setFeedback] = useState(null);

  const [activeDispute, setActiveDispute] = useState(null);
  const [outcome, setOutcome] = useState('CONTINUE_COLLECTION');
  const [note, setNote] = useState('');
  const [formError, setFormError] = useState('');
  const [saving, setSaving] = useState(false);

  const loadDisputes = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError('');
    try {
      const response = await managerApi.listDisputes(token, {
        status: statusFilter,
        page: 1,
        pageSize: 50,
      });
      setItems(response?.items || []);
    } catch (err) {
      setError(err.message || 'Unable to load disputes.');
    } finally {
      setLoading(false);
    }
  }, [token, statusFilter]);

  useEffect(() => {
    loadDisputes();
  }, [loadDisputes]);

  const openResolve = (dispute) => {
    setActiveDispute(dispute);
    setOutcome('CONTINUE_COLLECTION');
    setNote('');
    setFormError('');
  };

  const handleResolve = async (event) => {
    event.preventDefault();
    if (!activeDispute || saving) return;
    const trimmed = note.trim();
    if (outcome === 'ADJUSTMENT_REQUIRED' && !trimmed) {
      setFormError('A note for the bank is required when outcome is Adjustment required.');
      return;
    }
    setSaving(true);
    setFormError('');
    setFeedback(null);
    try {
      const updated = await managerApi.resolveDispute(
        token,
        activeDispute.id,
        outcome,
        trimmed,
      );
      setItems((prev) =>
        prev.map((row) => (row.id === activeDispute.id ? updated : row)),
      );
      const caseRef = formatCaseReference(activeDispute.case_id, activeDispute.case_reference);
      setFeedback({
        type: 'success',
        text: `Dispute #${activeDispute.id} on ${caseRef} resolved as ${formatDisputeOutcome(updated.resolution_outcome)}. Case status is now ${updated.case_status} (never marked Paid or Closed).`,
      });
      setActiveDispute(null);
      setNote('');
    } catch (err) {
      setFormError(err.message || 'Could not resolve this dispute.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <header className="mgr-page-head">
        <div className="mgr-page-head__text">
          <h1 className="mgr-page-title">Disputes</h1>
          <p className="mgr-page-subtitle">
            Review borrower disputes raised by field agents and record resolution outcomes.
          </p>
        </div>
        <div className="mgr-page-actions">
          <label className="sr-only" htmlFor="disputes-status-filter">Filter by status</label>
          <select
            id="disputes-status-filter"
            className="filter-control"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            {STATUS_FILTERS.map((opt) => (
              <option key={opt.value} value={opt.value}>{opt.label}</option>
            ))}
          </select>
          <button
            type="button"
            className="btn btn--secondary"
            onClick={loadDisputes}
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
          Resolving a dispute never closes or marks a case Paid. Only a gateway-confirmed payment settles a case.
        </span>
      </div>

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
        <section className="mgr-panel mgr-panel--padded" role="status" aria-label="Loading disputes">
          <div className="skeleton-stack">
            <div className="skeleton-row" />
            <div className="skeleton-row" />
          </div>
        </section>
      )}

      {!loading && error && (
        <ApiErrorState
          title="Could not load disputes"
          message={error}
          onRetry={loadDisputes}
        />
      )}

      {!loading && !error && items.length === 0 && (
        <section className="empty-state">
          <h2 className="empty-state__title">No disputes found</h2>
          <p className="empty-state__body">
            {statusFilter
              ? 'No disputes match the selected status filter.'
              : 'Borrower disputes raised from the agent mobile app appear here.'}
          </p>
        </section>
      )}

      {!loading && !error && items.length > 0 && (
        <section className="mgr-panel" aria-label="Disputes queue table">
          <div className="mgr-panel__head">
            <h2 className="mgr-panel__title">Dispute queue</h2>
            <span className="mgr-panel__meta num">{pluralize(items.length, 'dispute')}</span>
          </div>
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">Case</th>
                  <th scope="col">Borrower</th>
                  <th scope="col">Reason code</th>
                  <th scope="col">Details</th>
                  <th scope="col">Dispute status</th>
                  <th scope="col">Owner</th>
                  <th scope="col">Case status</th>
                  <th scope="col">Action</th>
                </tr>
              </thead>
              <tbody>
                {items.map((dispute) => {
                  const caseRef = formatCaseReference(dispute.case_id, dispute.case_reference);
                  const maskedAcc = maskAccount(dispute.masked_account || dispute.account_number);
                  const canResolve = dispute.status === 'OPEN' || dispute.status === 'IN_REVIEW';
                  return (
                    <tr key={dispute.id}>
                      <td>
                        <span className="data-table__primary num">{caseRef}</span>
                        <span className="data-table__secondary num">{maskedAcc}</span>
                      </td>
                      <td>{getFirstName(dispute.borrower_name)}</td>
                      <td>{formatDisputeReason(dispute.reason_code)}</td>
                      <td>
                        <span>{dispute.description}</span>
                        {dispute.resolution_outcome && (
                          <span className="data-table__secondary">
                            Outcome: {formatDisputeOutcome(dispute.resolution_outcome)}
                            {dispute.resolved_by_username ? ` by ${dispute.resolved_by_username}` : ''}
                            {dispute.resolved_at ? `, ${formatDateTime(dispute.resolved_at)}` : ''}
                          </span>
                        )}
                      </td>
                      <td>
                        <DisputeStatusChip status={dispute.status} />
                      </td>
                      <td>{dispute.owner_username || 'Unassigned'}</td>
                      <td>
                        <StatusChip status={dispute.case_status} />
                      </td>
                      <td>
                        {canResolve ? (
                          <button
                            type="button"
                            className="btn btn--secondary"
                            onClick={() => openResolve(dispute)}
                          >
                            Resolve
                          </button>
                        ) : (
                          <span className="data-table__secondary">Resolved</span>
                        )}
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
        open={Boolean(activeDispute)}
        title={`Resolve dispute on ${formatCaseReference(activeDispute?.case_id, activeDispute?.case_reference)}`}
        description="Resolving a dispute never closes or pays a case. Only a confirmed payment does."
        onClose={() => setActiveDispute(null)}
        busy={saving}
      >
        <form className="form-stack" onSubmit={handleResolve} noValidate>
          <div className="field">
            <label className="field__label" htmlFor="dispute-outcome">Outcome</label>
            <select
              id="dispute-outcome"
              className="field__control"
              value={outcome}
              onChange={(e) => {
                setOutcome(e.target.value);
                setFormError('');
              }}
              disabled={saving}
            >
              {DISPUTE_OUTCOME_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>{opt.label}</option>
              ))}
            </select>
          </div>

          <div className="field">
            <label className="field__label" htmlFor="dispute-note">
              Resolution note {outcome === 'ADJUSTMENT_REQUIRED' ? '(required)' : '(optional)'}
            </label>
            <textarea
              id="dispute-note"
              className="field__control field__textarea"
              placeholder="Summarize verification findings for the bank team"
              value={note}
              onChange={(e) => {
                setNote(e.target.value);
                setFormError('');
              }}
              disabled={saving}
              maxLength={2000}
              aria-required={outcome === 'ADJUSTMENT_REQUIRED'}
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
              onClick={() => setActiveDispute(null)}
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
              <span>{saving ? 'Resolving…' : 'Confirm resolution'}</span>
            </button>
          </div>
        </form>
      </ModalDialog>
    </>
  );
}
