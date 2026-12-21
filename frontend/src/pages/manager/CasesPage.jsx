import { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { managerApi } from '../../api/client';
import { ApiErrorState } from '../../components/ApiErrorState';
import { CaseDrawer } from '../../components/CaseDrawer';
import { ArrowUpDownIcon, RefreshIcon, SearchIcon } from '../../components/Icons';
import { RiskBadge } from '../../components/RiskBadge';
import { ChannelChip, EscalationChip, OverrideChip, StatusChip } from '../../components/StatusChip';
import { useAuth } from '../../context/AuthContext';
import { useT } from '../../i18n';
import { translateApiError } from '../../i18n/errorMap';
import { formatInr, formatNextAction, pluralize } from '../../utils/format';
import {
  formatAge,
  formatCaseReference,
  getFirstName,
  maskAccount,
} from '../../utils/masking';

const STATUS_OPTION_KEYS = [
  { value: '', labelKey: 'cases.allStatuses' },
  { value: 'NEW', labelKey: 'status.case.NEW' },
  { value: 'ASSIGNED', labelKey: 'status.case.ASSIGNED' },
  { value: 'IN_PROGRESS', labelKey: 'status.case.IN_PROGRESS' },
  { value: 'PROMISE_MADE', labelKey: 'status.case.PROMISE_MADE' },
  { value: 'DISPUTED', labelKey: 'status.case.DISPUTED' },
  { value: 'PAID', labelKey: 'status.case.PAID' },
  { value: 'CLOSED', labelKey: 'status.case.CLOSED' },
];

const CHANNEL_OPTION_KEYS = [
  { value: '', labelKey: 'cases.allChannels' },
  { value: 'FIELD', labelKey: 'status.caseChannel.FIELD' },
  { value: 'DIGITAL', labelKey: 'status.caseChannel.DIGITAL' },
];

const RISK_OPTION_KEYS = [
  { value: '', labelKey: 'cases.allRiskBands' },
  { value: 'HIGH', labelKey: 'agent.bandHigh' },
  { value: 'MEDIUM', labelKey: 'agent.bandMedium' },
  { value: 'LOW', labelKey: 'agent.bandLow' },
];

const DEFAULT_OPTION_KEYS = [
  { value: '', labelKey: 'cases.allCases' },
  { value: 'true', labelKey: 'cases.defaultOnly' },
  { value: 'false', labelKey: 'cases.nonDefaultOnly' },
];

const PAGE_SIZE = 20;

export function CasesPage() {
  const { token } = useAuth();
  const { t, lang } = useT();
  const [searchParams, setSearchParams] = useSearchParams();

  const status = searchParams.get('status') || '';
  const channel = searchParams.get('channel') || '';
  const riskBand = searchParams.get('risk_band') || '';
  const pinCode = searchParams.get('pin_code') || '';
  const branch = searchParams.get('branch') || '';
  const region = searchParams.get('region') || '';
  const portfolioCode = searchParams.get('portfolio_code') || '';
  const isDefault = searchParams.get('is_default') || '';
  const q = searchParams.get('q') || '';
  const sortBy = searchParams.get('sort_by') || 'risk_score';
  const sortDir = searchParams.get('sort_dir') || 'desc';
  const page = Math.max(1, Number(searchParams.get('page')) || 1);

  const [searchInput, setSearchInput] = useState(q);
  const [pinInput, setPinInput] = useState(pinCode);
  const [branchInput, setBranchInput] = useState(branch);
  const [regionInput, setRegionInput] = useState(region);
  const [portfolioInput, setPortfolioInput] = useState(portfolioCode);

  const [cases, setCases] = useState([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [selectedCase, setSelectedCase] = useState(null);

  useEffect(() => {
    setSearchInput(q);
  }, [q]);

  useEffect(() => {
    setPinInput(pinCode);
  }, [pinCode]);

  useEffect(() => {
    setBranchInput(branch);
  }, [branch]);

  useEffect(() => {
    setRegionInput(region);
  }, [region]);

  useEffect(() => {
    setPortfolioInput(portfolioCode);
  }, [portfolioCode]);

  const updateParams = useCallback(
    (patch) => {
      const next = new URLSearchParams(searchParams);
      Object.entries(patch).forEach(([key, value]) => {
        if (value === '' || value === null || value === undefined) {
          next.delete(key);
        } else {
          next.set(key, String(value));
        }
      });
      setSearchParams(next, { replace: true });
    },
    [searchParams, setSearchParams],
  );

  const loadCases = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError('');
    try {
      const response = await managerApi.listCases(token, {
        status,
        channel,
        riskBand,
        pinCode,
        branch,
        region,
        portfolioCode,
        isDefault,
        q,
        sortBy,
        sortDir,
        page,
        pageSize: PAGE_SIZE,
      });
      setCases(response?.items || []);
      setTotal(response?.total ?? 0);
    } catch (err) {
      setError(translateApiError(err, t, 'cases.loadError'));
    } finally {
      setLoading(false);
    }
  }, [token, status, channel, riskBand, pinCode, branch, region, portfolioCode, isDefault, q, sortBy, sortDir, page, t]);

  useEffect(() => {
    loadCases();
  }, [loadCases]);

  const handleSort = (column) => {
    if (sortBy === column) {
      updateParams({ sort_dir: sortDir === 'desc' ? 'asc' : 'desc', page: 1 });
    } else {
      updateParams({ sort_by: column, sort_dir: 'desc', page: 1 });
    }
  };

  const getAriaSort = (column) => {
    if (sortBy !== column) return 'none';
    return sortDir === 'asc' ? 'ascending' : 'descending';
  };

  const handleSearchSubmit = (event) => {
    event.preventDefault();
    updateParams({
      q: searchInput.trim(),
      pin_code: pinInput.trim(),
      branch: branchInput.trim(),
      region: regionInput.trim(),
      portfolio_code: portfolioInput.trim(),
      page: 1,
    });
  };

  const hasFilters = Boolean(
    status || channel || riskBand || pinCode || branch || region || portfolioCode || isDefault || q,
  );

  const clearFilters = () => {
    setSearchInput('');
    setPinInput('');
    setBranchInput('');
    setRegionInput('');
    setPortfolioInput('');
    setSearchParams(new URLSearchParams(), { replace: true });
  };

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <>
      <header className="mgr-page-head">
        <div className="mgr-page-head__text">
          <h1 className="mgr-page-title">{t('cases.title')}</h1>
          <p className="mgr-page-subtitle">
            {t('cases.subtitle')}
          </p>
        </div>
        <div className="mgr-page-actions">
          <button
            type="button"
            className="btn btn--secondary"
            onClick={loadCases}
            disabled={loading}
          >
            <RefreshIcon size={16} />
            <span>{t('common.refresh')}</span>
          </button>
        </div>
      </header>

      <form className="mgr-filters" onSubmit={handleSearchSubmit} aria-label={t('cases.filterAria')}>
        <div className="mgr-filter-field mgr-filter-field--search">
          <label className="field__label" htmlFor="cases-search">{t('cases.searchLabel')}</label>
          <div className="mgr-search-wrap">
            <span className="mgr-search-wrap__icon"><SearchIcon size={16} /></span>
            <input
              id="cases-search"
              type="search"
              className="field__control mgr-search-input"
              placeholder={t('cases.searchPlaceholder')}
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
            />
          </div>
        </div>

        <div className="mgr-filter-field">
          <label className="field__label" htmlFor="cases-status">{t('cases.status')}</label>
          <select
            id="cases-status"
            className="field__control"
            value={status}
            onChange={(e) => updateParams({ status: e.target.value, page: 1 })}
          >
            {STATUS_OPTION_KEYS.map((opt) => (
              <option key={opt.value} value={opt.value}>{t(opt.labelKey)}</option>
            ))}
          </select>
        </div>

        <div className="mgr-filter-field">
          <label className="field__label" htmlFor="cases-channel">{t('cases.channel')}</label>
          <select
            id="cases-channel"
            className="field__control"
            value={channel}
            onChange={(e) => updateParams({ channel: e.target.value, page: 1 })}
          >
            {CHANNEL_OPTION_KEYS.map((opt) => (
              <option key={opt.value} value={opt.value}>{t(opt.labelKey)}</option>
            ))}
          </select>
        </div>

        <div className="mgr-filter-field">
          <label className="field__label" htmlFor="cases-risk">{t('cases.riskBand')}</label>
          <select
            id="cases-risk"
            className="field__control"
            value={riskBand}
            onChange={(e) => updateParams({ risk_band: e.target.value, page: 1 })}
          >
            {RISK_OPTION_KEYS.map((opt) => (
              <option key={opt.value} value={opt.value}>{t(opt.labelKey)}</option>
            ))}
          </select>
        </div>

        <div className="mgr-filter-field">
          <label className="field__label" htmlFor="cases-pin">{t('cases.pinCode')}</label>
          <input
            id="cases-pin"
            type="text"
            inputMode="numeric"
            className="field__control num"
            placeholder="411030"
            maxLength={10}
            value={pinInput}
            onChange={(e) => setPinInput(e.target.value)}
          />
        </div>

        <div className="mgr-filter-field">
          <label className="field__label" htmlFor="cases-branch">{t('cases.branch')}</label>
          <input
            id="cases-branch"
            type="text"
            className="field__control"
            placeholder={t('cases.branchPlaceholder')}
            maxLength={80}
            value={branchInput}
            onChange={(e) => setBranchInput(e.target.value)}
          />
        </div>

        <div className="mgr-filter-field">
          <label className="field__label" htmlFor="cases-region">{t('cases.region')}</label>
          <input
            id="cases-region"
            type="text"
            className="field__control"
            placeholder={t('cases.regionPlaceholder')}
            maxLength={80}
            value={regionInput}
            onChange={(e) => setRegionInput(e.target.value)}
          />
        </div>

        <div className="mgr-filter-field">
          <label className="field__label" htmlFor="cases-portfolio">{t('cases.portfolioCode')}</label>
          <input
            id="cases-portfolio"
            type="text"
            className="field__control"
            placeholder={t('cases.portfolioPlaceholder')}
            maxLength={64}
            value={portfolioInput}
            onChange={(e) => setPortfolioInput(e.target.value)}
          />
        </div>

        <div className="mgr-filter-field">
          <label className="field__label" htmlFor="cases-default">{t('cases.defaultFlag')}</label>
          <select
            id="cases-default"
            className="field__control"
            value={isDefault}
            onChange={(e) => updateParams({ is_default: e.target.value, page: 1 })}
          >
            {DEFAULT_OPTION_KEYS.map((opt) => (
              <option key={opt.value} value={opt.value}>{t(opt.labelKey)}</option>
            ))}
          </select>
        </div>

        <button type="submit" className="btn mgr-filter-clear">{t('common.apply')}</button>
        {hasFilters && (
          <button
            type="button"
            className="btn btn--quiet mgr-filter-clear"
            onClick={clearFilters}
          >
            {t('common.clear')}
          </button>
        )}
      </form>

      {loading && (
        <section className="mgr-panel mgr-panel--padded" role="status" aria-label={t('cases.loading')}>
          <div className="skeleton-stack">
            <div className="skeleton-row" />
            <div className="skeleton-row" />
            <div className="skeleton-row" />
            <div className="skeleton-row" />
          </div>
        </section>
      )}

      {!loading && error && (
        <ApiErrorState
          title={t('cases.loadErrorTitle')}
          message={error}
          onRetry={loadCases}
        />
      )}

      {!loading && !error && cases.length === 0 && (
        <section className="empty-state">
          <h2 className="empty-state__title">{t('cases.emptyTitle')}</h2>
          <p className="empty-state__body">
            {hasFilters ? t('cases.emptyFiltered') : t('cases.emptyNoData')}
          </p>
          {hasFilters && (
            <button type="button" className="btn btn--secondary" onClick={clearFilters}>
              {t('agent.clearFilters')}
            </button>
          )}
        </section>
      )}

      {!loading && !error && cases.length > 0 && (
        <section className="mgr-panel" aria-label={t('cases.tableAria')}>
          <div className="mgr-panel__head">
            <h2 className="mgr-panel__title">{t('cases.rankedQueue')}</h2>
            <span className="mgr-panel__meta num">{pluralize(total, 'total case')}</span>
          </div>

          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">{t('cases.colCaseRef')}</th>
                  <th scope="col">{t('cases.colBorrower')}</th>
                  <th scope="col" className="data-table__num" aria-sort={getAriaSort('overdue_amount')}>
                    <button
                      type="button"
                      className={`sort-btn ${sortBy === 'overdue_amount' ? 'sort-btn--active' : ''}`}
                      onClick={() => handleSort('overdue_amount')}
                      aria-label={`Sort by overdue amount, currently ${getAriaSort('overdue_amount')}`}
                    >
                      <span>{t('cases.colOverdue')}</span>
                      <ArrowUpDownIcon size={14} />
                    </button>
                  </th>
                  <th scope="col" className="data-table__num" aria-sort={getAriaSort('dpd')}>
                    <button
                      type="button"
                      className={`sort-btn ${sortBy === 'dpd' ? 'sort-btn--active' : ''}`}
                      onClick={() => handleSort('dpd')}
                      aria-label={`Sort by DPD, currently ${getAriaSort('dpd')}`}
                    >
                      <span>{t('cases.colDpd')}</span>
                      <ArrowUpDownIcon size={14} />
                    </button>
                  </th>
                  <th scope="col" aria-sort={getAriaSort('risk_score')}>
                    <button
                      type="button"
                      className={`sort-btn ${sortBy === 'risk_score' ? 'sort-btn--active' : ''}`}
                      onClick={() => handleSort('risk_score')}
                      aria-label={`Sort by risk score, currently ${getAriaSort('risk_score')}`}
                    >
                      <span>{t('cases.colRisk')}</span>
                      <ArrowUpDownIcon size={14} />
                    </button>
                  </th>
                  <th scope="col" aria-sort={getAriaSort('status')}>
                    <button
                      type="button"
                      className={`sort-btn ${sortBy === 'status' ? 'sort-btn--active' : ''}`}
                      onClick={() => handleSort('status')}
                      aria-label={`Sort by status, currently ${getAriaSort('status')}`}
                    >
                      <span>{t('cases.colStatus')}</span>
                      <ArrowUpDownIcon size={14} />
                    </button>
                  </th>
                  <th scope="col">{t('cases.colChannel')}</th>
                  <th scope="col">{t('cases.colAgent')}</th>
                  <th scope="col">{t('cases.colNextAction')}</th>
                </tr>
              </thead>
              <tbody>
                {cases.map((row) => {
                  const ref = formatCaseReference(row.id, row.case_reference);
                  const maskedAcc = maskAccount(row.masked_account || row.account_number);
                  const isSelected = selectedCase?.id === row.id;
                  return (
                    <tr
                      key={row.id}
                      className={`data-table__row--interactive ${isSelected ? 'data-table__row--selected' : ''}`}
                      onClick={() => setSelectedCase(row)}
                    >
                      <td>
                        <button
                          type="button"
                          className="row-link-btn num"
                          onClick={(event) => {
                            event.stopPropagation();
                            setSelectedCase(row);
                          }}
                          aria-label={`Open details for ${ref}`}
                        >
                          {ref}
                        </button>
                        <span className="data-table__secondary num">{maskedAcc}</span>
                      </td>
                      <td>
                        <span className="data-table__primary">{getFirstName(row.borrower_name)}</span>
                        <span className="data-table__secondary">{row.city}</span>
                      </td>
                      <td className="data-table__num">{formatInr(row.overdue_amount, lang)}</td>
                      <td className="data-table__num">{row.dpd}</td>
                      <td>
                        <div className="case-card__chips">
                          <RiskBadge band={row.score_band} score={row.risk_score} />
                          <OverrideChip activeOverride={row.active_override} />
                        </div>
                        {row.active_override?.active && (
                          <span className="data-table__secondary num">
                            {t('cases.computed', { score: row.original_risk_score })}
                          </span>
                        )}
                      </td>
                      <td>
                        <div className="case-card__chips">
                          <StatusChip status={row.status} />
                          <EscalationChip nextAction={row.next_action} />
                        </div>
                      </td>
                      <td>
                        <ChannelChip channel={row.channel} />
                      </td>
                      <td>
                        <span>{row.assigned_agent_name || t('cases.unassigned')}</span>
                      </td>
                      <td>
                        <span>{formatNextAction(row.next_action) || t('common.none')}</span>
                        <span className="data-table__secondary num">
                          {formatAge(row.last_activity_at || row.updated_at)}
                        </span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          <div className="pagination-bar">
            <span className="num">
              {t('cases.pageOf', { page, total: totalPages })}
            </span>
            <div className="pagination-bar__controls">
              <button
                type="button"
                className="btn btn--quiet"
                disabled={page <= 1}
                onClick={() => updateParams({ page: page - 1 })}
              >
                {t('cases.previous')}
              </button>
              <button
                type="button"
                className="btn btn--quiet"
                disabled={page >= totalPages}
                onClick={() => updateParams({ page: page + 1 })}
              >
                {t('cases.next')}
              </button>
            </div>
          </div>
        </section>
      )}

      {selectedCase && (
        <CaseDrawer
          caseId={selectedCase.id}
          caseSummary={selectedCase}
          onClose={() => setSelectedCase(null)}
          onCaseUpdated={loadCases}
        />
      )}
    </>
  );
}
