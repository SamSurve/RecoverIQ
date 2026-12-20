import { useCallback, useEffect, useState } from 'react';
import { managerApi } from '../../api/client';
import { ApiErrorState } from '../../components/ApiErrorState';
import { AlertIcon, CheckCircleIcon, RefreshIcon } from '../../components/Icons';
import { ModalDialog } from '../../components/ModalDialog';
import { DisputeStatusChip, StatusChip } from '../../components/StatusChip';
import { useAuth } from '../../context/AuthContext';
import { useT } from '../../i18n';
import { translateApiError } from '../../i18n/errorMap';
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

const STATUS_FILTER_KEYS = [
  { value: '', labelKey: 'cases.allStatuses' },
  { value: 'OPEN', labelKey: 'status.dispute.OPEN' },
  { value: 'IN_REVIEW', labelKey: 'status.dispute.IN_REVIEW' },
  { value: 'RESOLVED', labelKey: 'status.dispute.RESOLVED' },
  { value: 'REJECTED', labelKey: 'status.dispute.REJECTED' },
];

export function DisputesPage() {
  const { token } = useAuth();
  const { t, lang } = useT();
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
      setError(translateApiError(err, t, 'disputes.loadError'));
    } finally {
      setLoading(false);
    }
  }, [token, statusFilter, t]);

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
      setFormError(t('disputes.noteRequiredError'));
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
        text: t('disputes.resolveSuccess', {
          id: activeDispute.id,
          ref: caseRef,
          outcome: formatDisputeOutcome(updated.resolution_outcome),
          status: updated.case_status,
        }),
      });
      setActiveDispute(null);
      setNote('');
    } catch (err) {
      setFormError(translateApiError(err, t, 'disputes.resolveError'));
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <header className="mgr-page-head">
        <div className="mgr-page-head__text">
          <h1 className="mgr-page-title">{t('disputes.title')}</h1>
          <p className="mgr-page-subtitle">
            {t('disputes.subtitle')}
          </p>
        </div>
        <div className="mgr-page-actions">
          <label className="sr-only" htmlFor="disputes-status-filter">{t('agent.filterStatusAria')}</label>
          <select
            id="disputes-status-filter"
            className="filter-control"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            {STATUS_FILTER_KEYS.map((opt) => (
              <option key={opt.value} value={opt.value}>{t(opt.labelKey)}</option>
            ))}
          </select>
          <button
            type="button"
            className="btn btn--secondary"
            onClick={loadDisputes}
            disabled={loading}
          >
            <RefreshIcon size={16} />
            <span>{t('common.refresh')}</span>
          </button>
        </div>
      </header>

      <div className="notice notice--warning" role="note">
        <span className="notice__icon"><AlertIcon size={16} /></span>
        <span>
          {t('disputes.nonPaidReminder')}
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
        <section className="mgr-panel mgr-panel--padded" role="status" aria-label={t('disputes.loading')}>
          <div className="skeleton-stack">
            <div className="skeleton-row" />
            <div className="skeleton-row" />
          </div>
        </section>
      )}

      {!loading && error && (
        <ApiErrorState
          title={t('disputes.loadErrorTitle')}
          message={error}
          onRetry={loadDisputes}
        />
      )}

      {!loading && !error && items.length === 0 && (
        <section className="empty-state">
          <h2 className="empty-state__title">{t('disputes.emptyTitle')}</h2>
          <p className="empty-state__body">
            {statusFilter ? t('disputes.emptyFiltered') : t('disputes.emptyBody')}
          </p>
        </section>
      )}

      {!loading && !error && items.length > 0 && (
        <section className="mgr-panel" aria-label={t('disputes.tableAria')}>
          <div className="mgr-panel__head">
            <h2 className="mgr-panel__title">{t('disputes.disputeQueue')}</h2>
            <span className="mgr-panel__meta num">{pluralize(items.length, 'dispute')}</span>
          </div>
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">{t('escalations.colCase')}</th>
                  <th scope="col">{t('cases.colBorrower')}</th>
                  <th scope="col">{t('disputes.colReasonCode')}</th>
                  <th scope="col">{t('disputes.colDetails')}</th>
                  <th scope="col">{t('disputes.colDisputeStatus')}</th>
                  <th scope="col">{t('disputes.colOwner')}</th>
                  <th scope="col">{t('disputes.colCaseStatus')}</th>
                  <th scope="col">{t('escalations.colAction')}</th>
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
                            {t('dispute.outcomeMeta', { outcome: formatDisputeOutcome(dispute.resolution_outcome) })}
                            {dispute.resolved_by_username ? ` (${dispute.resolved_by_username})` : ''}
                            {dispute.resolved_at ? `, ${formatDateTime(dispute.resolved_at, lang)}` : ''}
                          </span>
                        )}
                      </td>
                      <td>
                        <DisputeStatusChip status={dispute.status} />
                      </td>
                      <td>{dispute.owner_username || t('cases.unassigned')}</td>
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
                            {t('disputes.resolve')}
                          </button>
                        ) : (
                          <span className="data-table__secondary">{t('disputes.resolved')}</span>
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
        title={t('disputes.resolveTitle', { ref: formatCaseReference(activeDispute?.case_id, activeDispute?.case_reference) })}
        description={t('disputes.resolveDesc')}
        onClose={() => setActiveDispute(null)}
        busy={saving}
      >
        <form className="form-stack" onSubmit={handleResolve} noValidate>
          <div className="field">
            <label className="field__label" htmlFor="dispute-outcome">{t('disputes.outcomeLabel')}</label>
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
                <option key={opt.value} value={opt.value}>{formatDisputeOutcome(opt.value)}</option>
              ))}
            </select>
          </div>

          <div className="field">
            <label className="field__label" htmlFor="dispute-note">
              {outcome === 'ADJUSTMENT_REQUIRED' ? t('disputes.noteLabelRequired') : t('disputes.noteLabelOptional')}
            </label>
            <textarea
              id="dispute-note"
              className="field__control field__textarea"
              placeholder={t('disputes.notePlaceholder')}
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
              {t('common.cancel')}
            </button>
            <button
              type="submit"
              className="btn"
              disabled={saving}
              aria-busy={saving}
            >
              {saving && <span className="spinner" aria-hidden="true" />}
              <span>{saving ? t('disputes.resolving') : t('disputes.confirmResolve')}</span>
            </button>
          </div>
        </form>
      </ModalDialog>
    </>
  );
}
