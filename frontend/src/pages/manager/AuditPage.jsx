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
import { useT } from '../../i18n';
import { translateApiError } from '../../i18n/errorMap';
import { formatDateTime, formatRole } from '../../utils/format';

function formatDetailsText(details, noneLabel) {
  if (!details || typeof details !== 'object') return noneLabel;
  const entries = Object.entries(details);
  if (entries.length === 0) return noneLabel;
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
  const { t, lang } = useT();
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
      setError(translateApiError(err, t, 'audit.loadError'));
    } finally {
      setLoading(false);
    }
  }, [token, appliedFilters, page, t]);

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
      setVerifyError(translateApiError(err, t, 'audit.verifyError'));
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
      setExportError(translateApiError(err, t, 'audit.exportError'));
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
          <h1 className="mgr-page-title">{t('audit.title')}</h1>
          <p className="mgr-page-subtitle">
            {t('audit.subtitle')}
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
                <span>{exporting ? t('audit.exporting') : t('audit.exportCsv')}</span>
              </button>
              <button
                type="button"
                className="btn"
                onClick={handleVerifyChain}
                disabled={verifying}
              >
                <LockIcon size={16} />
                <span>{verifying ? t('audit.verifying') : t('audit.verifyChain')}</span>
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
            <span>{t('common.refresh')}</span>
          </button>
        </div>
      </header>

      {!canVerifyAndExport && (
        <div className="notice notice--full" role="status">
          <span className="notice__icon"><LockIcon size={16} /></span>
          <span className="notice__body">
            {t('audit.l2ScopeNote')}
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
              ? t('audit.chainOk', {
                  count: t('audit.rowCount', { count: verifyResult.total_rows_checked }),
                  time: formatDateTime(verifyResult.checked_at, lang),
                })
              : t('audit.chainFailed', {
                  rowId: verifyResult.first_broken_row_id,
                  count: t('audit.rowCount', { count: verifyResult.total_rows_checked }),
                })}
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

      <form className="mgr-filters audit-filters" onSubmit={handleApplyFilters} aria-label={t('audit.filtersAria')}>
        <div className="mgr-filter-field">
          <label className="field__label" htmlFor="audit-action-filter">{t('audit.action')}</label>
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
          <label className="field__label" htmlFor="audit-actor-filter">{t('audit.actor')}</label>
          <input
            id="audit-actor-filter"
            type="text"
            className="field__control"
            placeholder={t('audit.actorPlaceholder')}
            value={actorFilter}
            onChange={(e) => setActorFilter(e.target.value)}
          />
        </div>
        <div className="mgr-filter-field">
          <label className="field__label" htmlFor="audit-entity-type-filter">{t('audit.entityType')}</label>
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
          <label className="field__label" htmlFor="audit-entity-id-filter">{t('audit.entityId')}</label>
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
          <label className="field__label" htmlFor="audit-date-from">{t('audit.fromDate')}</label>
          <input
            id="audit-date-from"
            type="date"
            className="field__control"
            value={dateFrom}
            onChange={(e) => setDateFrom(e.target.value)}
          />
        </div>
        <div className="mgr-filter-field">
          <label className="field__label" htmlFor="audit-date-to">{t('audit.toDate')}</label>
          <input
            id="audit-date-to"
            type="date"
            className="field__control"
            value={dateTo}
            onChange={(e) => setDateTo(e.target.value)}
          />
        </div>
        <button type="submit" className="btn mgr-filter-clear">{t('common.apply')}</button>
        {hasFilters && (
          <button
            type="button"
            className="btn btn--quiet mgr-filter-clear"
            onClick={handleResetFilters}
          >
            {t('common.reset')}
          </button>
        )}
      </form>

      {loading && (
        <section className="mgr-panel mgr-panel--padded" role="status" aria-label={t('audit.loading')}>
          <div className="skeleton-row" />
          <div className="skeleton-row" />
          <div className="skeleton-row" />
        </section>
      )}

      {!loading && error && (
        <ApiErrorState title={t('audit.loadErrorTitle')} message={error} onRetry={loadAudit} />
      )}

      {!loading && !error && items.length === 0 && (
        <section className="mgr-panel mgr-panel--padded empty-state">
          <h2 className="empty-state__title">{t('audit.emptyTitle')}</h2>
          <p className="empty-state__body">
            {t('audit.emptyBody')}
          </p>
          {hasFilters && (
            <button type="button" className="btn btn--secondary" onClick={handleResetFilters}>
              {t('agent.clearFilters')}
            </button>
          )}
        </section>
      )}

      {!loading && !error && items.length > 0 && (
        <section className="mgr-panel" aria-label={t('audit.tableAria')}>
          <div className="mgr-panel__head">
            <h2 className="mgr-panel__title">{t('audit.events')}</h2>
            <span className="mgr-panel__meta num">
              {t('audit.entryCount', { count: total })}
            </span>
          </div>

          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">{t('audit.colTime')}</th>
                  <th scope="col">{t('audit.colActor')}</th>
                  <th scope="col">{t('audit.colAction')}</th>
                  <th scope="col">{t('audit.colEntity')}</th>
                  <th scope="col">{t('audit.colDetails')}</th>
                </tr>
              </thead>
              <tbody>
                {items.map((row) => (
                  <tr key={row.id}>
                    <td className="num">{formatDateTime(row.created_at, lang)}</td>
                    <td>
                      <div className="audit-actor">
                        <span className="audit-actor__name">{row.actor_name || t('audit.system')}</span>
                        <span className="audit-actor__role">
                          {row.actor_role ? formatRole(row.actor_role) : t('audit.system')}
                        </span>
                      </div>
                    </td>
                    <td className="audit-action">{row.action}</td>
                    <td className="num">
                      {row.entity_type}
                      {row.entity_id ? ` #${row.entity_id}` : ''}
                    </td>
                    <td className="audit-details">{formatDetailsText(row.details, t('common.none'))}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="pagination-bar">
            <span className="mgr-panel__meta num">
              {t('cases.pageOf', { page, total: totalPages })}
            </span>
            <div className="pagination-bar__controls">
              <button
                type="button"
                className="btn btn--secondary"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
              >
                {t('cases.previous')}
              </button>
              <button
                type="button"
                className="btn btn--secondary"
                disabled={page >= totalPages}
                onClick={() => setPage((p) => p + 1)}
              >
                {t('cases.next')}
              </button>
            </div>
          </div>
        </section>
      )}
    </>
  );
}
