import { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { managerApi } from '../../api/client';
import { ApiErrorState } from '../../components/ApiErrorState';
import { CaseDrawer } from '../../components/CaseDrawer';
import { ArrowUpDownIcon, RefreshIcon, SearchIcon } from '../../components/Icons';
import { RiskBadge } from '../../components/RiskBadge';
import { ChannelChip, EscalationChip, OverrideChip, StatusChip } from '../../components/StatusChip';
import { useAuth } from '../../context/AuthContext';
import { formatInr, formatNextAction, pluralize } from '../../utils/format';
import {
  formatAge,
  formatCaseReference,
  getFirstName,
  maskAccount,
} from '../../utils/masking';

const STATUS_OPTIONS = [
  { value: '', label: 'All statuses' },
  { value: 'NEW', label: 'New' },
  { value: 'ASSIGNED', label: 'Assigned' },
  { value: 'IN_PROGRESS', label: 'In progress' },
  { value: 'PROMISE_MADE', label: 'Promise made' },
  { value: 'DISPUTED', label: 'Disputed' },
  { value: 'PAID', label: 'Paid' },
  { value: 'CLOSED', label: 'Closed' },
];

const CHANNEL_OPTIONS = [
  { value: '', label: 'All channels' },
  { value: 'FIELD', label: 'Field' },
  { value: 'DIGITAL', label: 'Digital' },
];

const RISK_OPTIONS = [
  { value: '', label: 'All risk bands' },
  { value: 'HIGH', label: 'High risk (60+)' },
  { value: 'MEDIUM', label: 'Medium risk (35-59)' },
  { value: 'LOW', label: 'Low risk (<35)' },
];

const DEFAULT_OPTIONS = [
  { value: '', label: 'All cases' },
  { value: 'true', label: 'Default only' },
  { value: 'false', label: 'Non-default only' },
];

const PAGE_SIZE = 20;

export function CasesPage() {
  const { token } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();

  const status = searchParams.get('status') || '';
  const channel = searchParams.get('channel') || '';
  const riskBand = searchParams.get('risk_band') || '';
  const pinCode = searchParams.get('pin_code') || '';
  const isDefault = searchParams.get('is_default') || '';
  const q = searchParams.get('q') || '';
  const sortBy = searchParams.get('sort_by') || 'risk_score';
  const sortDir = searchParams.get('sort_dir') || 'desc';
  const page = Math.max(1, Number(searchParams.get('page')) || 1);

  const [searchInput, setSearchInput] = useState(q);
  const [pinInput, setPinInput] = useState(pinCode);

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
      setError(err.message || 'Unable to reach the server.');
    } finally {
      setLoading(false);
    }
  }, [token, status, channel, riskBand, pinCode, isDefault, q, sortBy, sortDir, page]);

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
    updateParams({ q: searchInput.trim(), pin_code: pinInput.trim(), page: 1 });
  };

  const hasFilters = Boolean(status || channel || riskBand || pinCode || isDefault || q);

  const clearFilters = () => {
    setSearchInput('');
    setPinInput('');
    setSearchParams(new URLSearchParams(), { replace: true });
  };

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <>
      <header className="mgr-page-head">
        <div className="mgr-page-head__text">
          <h1 className="mgr-page-title">Cases</h1>
          <p className="mgr-page-subtitle">
            Ranked queue showing masked case references only. Select a row to inspect full history.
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
            <span>Refresh</span>
          </button>
        </div>
      </header>

      <form className="mgr-filters" onSubmit={handleSearchSubmit} aria-label="Filter cases">
        <div className="mgr-filter-field mgr-filter-field--search">
          <label className="field__label" htmlFor="cases-search">Search name or case reference</label>
          <div className="mgr-search-wrap">
            <span className="mgr-search-wrap__icon"><SearchIcon size={16} /></span>
            <input
              id="cases-search"
              type="search"
              className="field__control mgr-search-input"
              placeholder="Ramesh or CASE-0001"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
            />
          </div>
        </div>

        <div className="mgr-filter-field">
          <label className="field__label" htmlFor="cases-status">Status</label>
          <select
            id="cases-status"
            className="field__control"
            value={status}
            onChange={(e) => updateParams({ status: e.target.value, page: 1 })}
          >
            {STATUS_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>{opt.label}</option>
            ))}
          </select>
        </div>

        <div className="mgr-filter-field">
          <label className="field__label" htmlFor="cases-channel">Channel</label>
          <select
            id="cases-channel"
            className="field__control"
            value={channel}
            onChange={(e) => updateParams({ channel: e.target.value, page: 1 })}
          >
            {CHANNEL_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>{opt.label}</option>
            ))}
          </select>
        </div>

        <div className="mgr-filter-field">
          <label className="field__label" htmlFor="cases-risk">Risk band</label>
          <select
            id="cases-risk"
            className="field__control"
            value={riskBand}
            onChange={(e) => updateParams({ risk_band: e.target.value, page: 1 })}
          >
            {RISK_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>{opt.label}</option>
            ))}
          </select>
        </div>

        <div className="mgr-filter-field">
          <label className="field__label" htmlFor="cases-pin">Pin code</label>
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
          <label className="field__label" htmlFor="cases-default">Default flag</label>
          <select
            id="cases-default"
            className="field__control"
            value={isDefault}
            onChange={(e) => updateParams({ is_default: e.target.value, page: 1 })}
          >
            {DEFAULT_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>{opt.label}</option>
            ))}
          </select>
        </div>

        <button type="submit" className="btn mgr-filter-clear">Apply</button>
        {hasFilters && (
          <button
            type="button"
            className="btn btn--quiet mgr-filter-clear"
            onClick={clearFilters}
          >
            Clear
          </button>
        )}
      </form>

      {loading && (
        <section className="mgr-panel mgr-panel--padded" role="status" aria-label="Loading cases">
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
          title="Could not load cases"
          message={error}
          onRetry={loadCases}
        />
      )}

      {!loading && !error && cases.length === 0 && (
        <section className="empty-state">
          <h2 className="empty-state__title">No matching cases</h2>
          <p className="empty-state__body">
            {hasFilters
              ? 'No cases match the active filters. Clear them to view your full team queue.'
              : 'Upload a CSV file on the Intake page to create and score overdue cases.'}
          </p>
          {hasFilters && (
            <button type="button" className="btn btn--secondary" onClick={clearFilters}>
              Clear filters
            </button>
          )}
        </section>
      )}

      {!loading && !error && cases.length > 0 && (
        <section className="mgr-panel" aria-label="Ranked cases table">
          <div className="mgr-panel__head">
            <h2 className="mgr-panel__title">Ranked queue</h2>
            <span className="mgr-panel__meta num">{pluralize(total, 'total case')}</span>
          </div>

          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">Case reference</th>
                  <th scope="col">Borrower</th>
                  <th scope="col" className="data-table__num" aria-sort={getAriaSort('overdue_amount')}>
                    <button
                      type="button"
                      className={`sort-btn ${sortBy === 'overdue_amount' ? 'sort-btn--active' : ''}`}
                      onClick={() => handleSort('overdue_amount')}
                      aria-label={`Sort by overdue amount, currently ${getAriaSort('overdue_amount')}`}
                    >
                      <span>Overdue</span>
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
                      <span>DPD</span>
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
                      <span>Risk</span>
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
                      <span>Status</span>
                      <ArrowUpDownIcon size={14} />
                    </button>
                  </th>
                  <th scope="col">Channel</th>
                  <th scope="col">Assigned agent</th>
                  <th scope="col">Next action</th>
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
                      <td className="data-table__num">{formatInr(row.overdue_amount)}</td>
                      <td className="data-table__num">{row.dpd}</td>
                      <td>
                        <div className="case-card__chips">
                          <RiskBadge band={row.score_band} score={row.risk_score} />
                          <OverrideChip activeOverride={row.active_override} />
                        </div>
                        {row.active_override?.active && (
                          <span className="data-table__secondary num">
                            Computed {row.original_risk_score}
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
                        <span>{row.assigned_agent_name || 'Unassigned'}</span>
                      </td>
                      <td>
                        <span>{formatNextAction(row.next_action) || 'None'}</span>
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
              Page {page} of {totalPages}
            </span>
            <div className="pagination-bar__controls">
              <button
                type="button"
                className="btn btn--quiet"
                disabled={page <= 1}
                onClick={() => updateParams({ page: page - 1 })}
              >
                Previous
              </button>
              <button
                type="button"
                className="btn btn--quiet"
                disabled={page >= totalPages}
                onClick={() => updateParams({ page: page + 1 })}
              >
                Next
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
