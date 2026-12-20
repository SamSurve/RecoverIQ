import { useCallback, useEffect, useState } from 'react';
import { managerApi } from '../../api/client';
import { ApiErrorState } from '../../components/ApiErrorState';
import {
  AlertIcon,
  CheckCircleIcon,
  DownloadIcon,
  LockIcon,
  RefreshIcon,
} from '../../components/Icons';
import { useAuth } from '../../context/AuthContext';
import { formatDateTime, formatRole, pluralize } from '../../utils/format';

function formatDetailsText(details) {
  if (!details || typeof details !== 'object') return 'None';
  const entries = Object.entries(details);
  if (entries.length === 0) return 'None';
  return entries
    .map(([key, value]) => {
      const text =
        value !== null && typeof value === 'object' ? JSON.stringify(value) : String(value ?? '');
      return `${key}=${text}`;
    })
    .join(', ');
}

export function AuditPage() {
  const { token, user } = useAuth();
  const canVerifyAndExport = user?.role === 'L1_MANAGER' || user?.role === 'EXECUTIVE';

  const [items, setItems] = useState([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const pageSize = 25;

  const [actionFilter, setActionFilter] = useState('');
  const [actorFilter, setActorFilter] = useState('');
  const [entityTypeFilter, setEntityTypeFilter] = useState('');
  const [entityIdFilter, setEntityIdFilter] = useState('');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');

  const [appliedFilters, setAppliedFilters] = useState({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const [verifying, setVerifying] = useState(false);
  const [verifyResult, setVerifyResult] = useState(null);
  const [verifyError, setVerifyError] = useState('');
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState('');

  const loadAudit = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const data = await managerApi.getAuditLogs(token, {
        ...appliedFilters,
        page,
        pageSize,
      });
      setItems(data?.items || []);
      setTotal(data?.total ?? 0);
    } catch (err) {
      setError(err?.message || 'Unable to load audit trail.');
    } finally {
      setLoading(false);
    }
  }, [token, appliedFilters, page]);

  useEffect(() => {
    loadAudit();
  }, [loadAudit]);

  const handleApplyFilters = (event) => {
    event.preventDefault();
    setPage(1);
    setAppliedFilters({
      action: actionFilter.trim() || undefined,
      actor: actorFilter.trim() || undefined,
      entityType: entityTypeFilter.trim() || undefined,
      entityId: entityIdFilter.trim() || undefined,
      dateFrom: dateFrom || undefined,
      dateTo: dateTo || undefined,
    });
  };

  const handleResetFilters = () => {
    setActionFilter('');
    setActorFilter('');
    setEntityTypeFilter('');
    setEntityIdFilter('');
    setDateFrom('');
    setDateTo('');
    setPage(1);
    setAppliedFilters({});
  };

  const handleVerifyChain = async () => {
    setVerifying(true);
    setVerifyError('');
    try {
      const res = await managerApi.verifyAuditChain(token);
      setVerifyResult(res);
    } catch (err) {
      setVerifyResult(null);
      setVerifyError(err?.message || 'Unable to verify audit hash chain.');
    } finally {
      setVerifying(false);
    }
  };

  const handleExportCsv = async () => {
    setExporting(true);
    setExportError('');
    try {
      const csvText = await managerApi.exportAuditCsv(token, appliedFilters);
      const blob = new Blob([csvText], { type: 'text/csv;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = 'audit-trail.csv';
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      setExportError(err?.message || 'Unable to export audit CSV.');
    } finally {
      setExporting(false);
    }
  };

  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const hasFilters = Object.values(appliedFilters).some(Boolean);

  return (
    <>
      <header className="mgr-page-head">
        <div className="mgr-page-head__text">
          <h1 className="mgr-page-title">Audit trail</h1>
          <p className="mgr-page-subtitle">
            Audit rows are append-only and hash-chained. This screen is read-only.
          </p>
        </div>
        <div className="mgr-page-actions">
          {canVerifyAndExport && (
            <>
              <button
                type="button"
                className="btn btn--secondary"
                onClick={handleExportCsv}
                disabled={exporting}
              >
                <DownloadIcon size={16} />
                <span>{exporting ? 'Exporting…' : 'Export CSV'}</span>
              </button>
              <button
                type="button"
                className="btn"
                onClick={handleVerifyChain}
                disabled={verifying}
              >
                <LockIcon size={16} />
                <span>{verifying ? 'Verifying…' : 'Verify chain'}</span>
              </button>
            </>
          )}
          <button
            type="button"
            className="btn btn--secondary"
            onClick={loadAudit}
            disabled={loading}
          >
            <RefreshIcon size={16} />
            <span>Refresh</span>
          </button>
        </div>
      </header>

      {!canVerifyAndExport && (
        <div className="notice notice--full" role="status">
          <span className="notice__icon"><LockIcon size={16} /></span>
          <span className="notice__body">
            Showing events by actors in your team. Chain verification and CSV export require L1 Manager or Executive access.
          </span>
        </div>
      )}

      {verifyResult && (
        <div
          className={`notice notice--full ${verifyResult.ok ? 'notice--success' : 'notice--error'}`}
          role="status"
          aria-live="polite"
        >
          <span className="notice__icon">
            {verifyResult.ok ? <CheckCircleIcon size={18} /> : <AlertIcon size={18} />}
          </span>
          <span className="notice__body">
            {verifyResult.ok
              ? `Chain verified: ${pluralize(verifyResult.total_rows_checked, 'row')} checked at ${formatDateTime(verifyResult.checked_at)}.`
              : `Chain check failed at row #${verifyResult.first_broken_row_id} (${pluralize(verifyResult.total_rows_checked, 'row')} checked).`}
          </span>
        </div>
      )}

      {verifyError && (
        <div className="notice notice--error notice--full" role="alert">
          <span className="notice__icon"><AlertIcon size={16} /></span>
          <span className="notice__body">{verifyError}</span>
        </div>
      )}

      {exportError && (
        <div className="notice notice--error notice--full" role="alert">
          <span className="notice__icon"><AlertIcon size={16} /></span>
          <span className="notice__body">{exportError}</span>
        </div>
      )}

      <form className="mgr-filters audit-filters" onSubmit={handleApplyFilters} aria-label="Audit filters">
        <div className="mgr-filter-field">
          <label className="field__label" htmlFor="audit-action-filter">Action</label>
          <input
            id="audit-action-filter"
            type="text"
            className="field__control"
            placeholder="CONTACT_REVEALED"
            value={actionFilter}
            onChange={(e) => setActionFilter(e.target.value)}
          />
        </div>
        <div className="mgr-filter-field">
          <label className="field__label" htmlFor="audit-actor-filter">Actor</label>
          <input
            id="audit-actor-filter"
            type="text"
            className="field__control"
            placeholder="Username or name"
            value={actorFilter}
            onChange={(e) => setActorFilter(e.target.value)}
          />
        </div>
        <div className="mgr-filter-field">
          <label className="field__label" htmlFor="audit-entity-type-filter">Entity type</label>
          <input
            id="audit-entity-type-filter"
            type="text"
            className="field__control"
            placeholder="CASE"
            value={entityTypeFilter}
            onChange={(e) => setEntityTypeFilter(e.target.value)}
          />
        </div>
        <div className="mgr-filter-field">
          <label className="field__label" htmlFor="audit-entity-id-filter">Entity ID</label>
          <input
            id="audit-entity-id-filter"
            type="text"
            className="field__control num"
            placeholder="1"
            value={entityIdFilter}
            onChange={(e) => setEntityIdFilter(e.target.value)}
          />
        </div>
        <div className="mgr-filter-field">
          <label className="field__label" htmlFor="audit-date-from">From date</label>
          <input
            id="audit-date-from"
            type="date"
            className="field__control"
            value={dateFrom}
            onChange={(e) => setDateFrom(e.target.value)}
          />
        </div>
        <div className="mgr-filter-field">
          <label className="field__label" htmlFor="audit-date-to">To date</label>
          <input
            id="audit-date-to"
            type="date"
            className="field__control"
            value={dateTo}
            onChange={(e) => setDateTo(e.target.value)}
          />
        </div>
        <button type="submit" className="btn mgr-filter-clear">Apply</button>
        {hasFilters && (
          <button
            type="button"
            className="btn btn--quiet mgr-filter-clear"
            onClick={handleResetFilters}
          >
            Reset
          </button>
        )}
      </form>

      {loading && (
        <section className="mgr-panel mgr-panel--padded" role="status" aria-label="Loading audit trail">
          <div className="skeleton-row" />
          <div className="skeleton-row" />
          <div className="skeleton-row" />
        </section>
      )}

      {!loading && error && (
        <ApiErrorState title="Could not load audit trail" message={error} onRetry={loadAudit} />
      )}

      {!loading && !error && items.length === 0 && (
        <section className="mgr-panel mgr-panel--padded empty-state">
          <h2 className="empty-state__title">No matching audit entries</h2>
          <p className="empty-state__body">
            Try clearing your filters or perform an action to record a new audit event.
          </p>
          {hasFilters && (
            <button type="button" className="btn btn--secondary" onClick={handleResetFilters}>
              Clear filters
            </button>
          )}
        </section>
      )}

      {!loading && !error && items.length > 0 && (
        <section className="mgr-panel" aria-label="Audit trail table">
          <div className="mgr-panel__head">
            <h2 className="mgr-panel__title">Events</h2>
            <span className="mgr-panel__meta num">
              {pluralize(total, 'audit entry', 'audit entries')}
            </span>
          </div>

          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">Time</th>
                  <th scope="col">Actor</th>
                  <th scope="col">Action</th>
                  <th scope="col">Entity</th>
                  <th scope="col">Details</th>
                </tr>
              </thead>
              <tbody>
                {items.map((row) => (
                  <tr key={row.id}>
                    <td className="num">{formatDateTime(row.created_at)}</td>
                    <td>
                      <div className="audit-actor">
                        <span className="audit-actor__name">{row.actor_name || 'System'}</span>
                        <span className="audit-actor__role">
                          {row.actor_role ? formatRole(row.actor_role) : 'System'}
                        </span>
                      </div>
                    </td>
                    <td className="audit-action">{row.action}</td>
                    <td className="num">
                      {row.entity_type}
                      {row.entity_id ? ` #${row.entity_id}` : ''}
                    </td>
                    <td className="audit-details">{formatDetailsText(row.details)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="pagination-bar">
            <span className="mgr-panel__meta num">
              Page {page} of {totalPages}
            </span>
            <div className="pagination-bar__controls">
              <button
                type="button"
                className="btn btn--secondary"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
              >
                Previous
              </button>
              <button
                type="button"
                className="btn btn--secondary"
                disabled={page >= totalPages}
                onClick={() => setPage((p) => p + 1)}
              >
                Next
              </button>
            </div>
          </div>
        </section>
      )}
    </>
  );
}
