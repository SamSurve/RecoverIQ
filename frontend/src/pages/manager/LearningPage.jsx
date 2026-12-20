import { useCallback, useEffect, useState } from 'react';
import { managerApi } from '../../api/client';
import { ApiErrorState } from '../../components/ApiErrorState';
import { AlertIcon, CheckCircleIcon, LockIcon, RefreshIcon } from '../../components/Icons';
import { ModalDialog } from '../../components/ModalDialog';
import { SuggestionStatusChip } from '../../components/StatusChip';
import { useAuth } from '../../context/AuthContext';
import {
  formatDateTime,
  formatOutcomeLabel,
  formatRatioPercent,
  pluralize,
} from '../../utils/format';

const OUTCOME_COLUMNS = [
  'PAID_IN_FULL',
  'PARTIAL_PAID',
  'PROMISE_KEPT',
  'PROMISE_BROKEN',
  'NO_CONTACT',
  'DISPUTED',
  'STILL_OPEN',
];

export function LearningPage() {
  const { token, user } = useAuth();
  const isReadOnly = user?.role === 'L2_MANAGER';

  const [outcomes, setOutcomes] = useState(null);
  const [suggestions, setSuggestions] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [outcomeTab, setOutcomeTab] = useState('band');

  const [confirmRunOpen, setConfirmRunOpen] = useState(false);
  const [running, setRunning] = useState(false);
  const [confirmRescoreOpen, setConfirmRescoreOpen] = useState(false);
  const [rescoring, setRescoring] = useState(false);
  const [actionBanner, setActionBanner] = useState(null);
  const [rescoreSummary, setRescoreSummary] = useState(null);

  const [decisionTarget, setDecisionTarget] = useState(null); // { suggestion, decision }
  const [decisionNote, setDecisionNote] = useState('');
  const [decisionError, setDecisionError] = useState('');
  const [deciding, setDeciding] = useState(false);

  const loadData = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError('');
    try {
      const [outcomesRes, suggestionsRes] = await Promise.all([
        managerApi.getLearningOutcomes(token),
        managerApi.getLearningSuggestions(token),
      ]);
      setOutcomes(outcomesRes);
      setSuggestions(suggestionsRes?.items || []);
    } catch (err) {
      setError(err?.message || 'Unable to load learning loop data.');
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const pendingSuggestions = suggestions.filter((item) => item.status === 'PENDING');
  const decidedSuggestions = suggestions.filter((item) => item.status !== 'PENDING');

  const handleRunLearning = async () => {
    if (isReadOnly || running) return;
    setRunning(true);
    setActionBanner(null);
    try {
      const result = await managerApi.runLearning(token);
      setConfirmRunOpen(false);
      setActionBanner({
        type: result.enough_data ? 'success' : 'warning',
        text: result.message || 'Learning recomputation finished.',
      });
      await loadData();
    } catch (err) {
      setConfirmRunOpen(false);
      setActionBanner({
        type: 'error',
        text: err?.message || 'Unable to recompute suggestions.',
      });
    } finally {
      setRunning(false);
    }
  };

  const handleRescore = async () => {
    if (isReadOnly || rescoring) return;
    setRescoring(true);
    setActionBanner(null);
    setRescoreSummary(null);
    try {
      const result = await managerApi.rescoreOpenCases(token);
      setConfirmRescoreOpen(false);
      setRescoreSummary(result);
      setActionBanner({
        type: 'success',
        text: `Rescored ${pluralize(result.rescored_count, 'open case')} using ${result.model_version}. Skipped ${pluralize(result.skipped_closed_count, 'paid/closed case')}. ${pluralize(result.moved_bands_count, 'case')} moved bands.`,
      });
      await loadData();
    } catch (err) {
      setConfirmRescoreOpen(false);
      setActionBanner({
        type: 'error',
        text: err?.message || 'Unable to rescore open cases.',
      });
    } finally {
      setRescoring(false);
    }
  };

  const handleDecideSubmit = async (event) => {
    event.preventDefault();
    if (!decisionTarget || deciding || isReadOnly) return;
    const cleaned = decisionNote.trim();
    if (cleaned.length < 3) {
      setDecisionError('Enter a decision note (at least 3 characters).');
      return;
    }
    setDeciding(true);
    setDecisionError('');
    try {
      const res = await managerApi.decideLearningSuggestion(token, decisionTarget.suggestion.id, {
        decision: decisionTarget.decision,
        note: cleaned,
      });
      const verb = decisionTarget.decision === 'APPROVE' ? 'Approved' : 'Rejected';
      const extra = res.weights_changed
        ? ` Active model version is now ${res.model_version}. Existing open cases are unchanged until you run Rescore open cases.`
        : ' No weights or model versions changed.';
      setDecisionTarget(null);
      setDecisionNote('');
      setActionBanner({
        type: 'success',
        text: `${verb} ${decisionTarget.suggestion.factor_label}.${extra}`,
      });
      await loadData();
    } catch (err) {
      setDecisionError(err?.message || 'Unable to save decision.');
    } finally {
      setDeciding(false);
    }
  };

  const activeWeightRows = outcomes?.by_factor || [];

  return (
    <>
      <header className="mgr-page-head">
        <div className="mgr-page-head__text">
          <h1 className="mgr-page-title">Learning</h1>
          <p className="mgr-page-subtitle">
            Suggestions come from rule-weight tuning on past outcomes. Nothing changes until a manager approves.
          </p>
        </div>
        <div className="mgr-page-actions">
          <button
            type="button"
            className="btn btn--secondary"
            onClick={loadData}
            disabled={loading || running || rescoring}
          >
            <RefreshIcon size={16} />
            <span>Refresh</span>
          </button>
          <button
            type="button"
            className="btn btn--secondary"
            onClick={() => {
              setActionBanner(null);
              setConfirmRunOpen(true);
            }}
            disabled={isReadOnly || loading || running || rescoring}
          >
            <span>Recompute suggestions</span>
          </button>
          <button
            type="button"
            className="btn"
            onClick={() => {
              setActionBanner(null);
              setConfirmRescoreOpen(true);
            }}
            disabled={isReadOnly || loading || running || rescoring}
          >
            <span>Rescore open cases</span>
          </button>
        </div>
      </header>

      <div className="notice" role="note">
        <span className="notice__icon"><AlertIcon size={16} /></span>
        <span>
          Transparent rule-weight tuning from confirmed outcomes only. No black-box model or machine learning accuracy claim is used. Language, state, city, and protected attributes are never scoring inputs.
        </span>
      </div>

      {isReadOnly && (
        <div className="notice notice--warning" role="note">
          <span className="notice__icon"><LockIcon size={16} /></span>
          <span>
            Read-only view. Only L1 Managers and Executives can recompute suggestions, approve or reject weight changes, or rescore open cases.
          </span>
        </div>
      )}

      {actionBanner && (
        <div
          className={`notice ${
            actionBanner.type === 'success'
              ? 'notice--success'
              : actionBanner.type === 'warning'
                ? 'notice--warning'
                : 'notice--error'
          }`}
          role={actionBanner.type === 'error' ? 'alert' : 'status'}
        >
          <span className="notice__icon">
            {actionBanner.type === 'success' ? (
              <CheckCircleIcon size={16} />
            ) : (
              <AlertIcon size={16} />
            )}
          </span>
          <span>{actionBanner.text}</span>
        </div>
      )}

      {loading && (
        <section className="mgr-panel mgr-panel--padded" role="status" aria-label="Loading learning loop">
          <div className="skeleton-stack">
            <div className="skeleton-row" />
            <div className="skeleton-row" />
            <div className="skeleton-row" />
          </div>
        </section>
      )}

      {!loading && error && (
        <ApiErrorState
          title="Could not load learning data"
          message={error}
          onRetry={loadData}
        />
      )}

      {!loading && !error && outcomes && (
        <>
          <section className="mgr-stat-strip" aria-label="Active scoring model summary">
            <div className="mgr-stat">
              <span className="mgr-stat__label">Active model version</span>
              <span className="mgr-stat__value num">{outcomes.model_version}</span>
            </div>
            <div className="mgr-stat">
              <span className="mgr-stat__label">Total cases</span>
              <span className="mgr-stat__value num">{outcomes.total_cases}</span>
            </div>
            <div className="mgr-stat">
              <span className="mgr-stat__label">Decided outcomes</span>
              <span className="mgr-stat__value num">
                {outcomes.decided_cases} / {outcomes.min_cases}
              </span>
            </div>
            <div className="mgr-stat">
              <span className="mgr-stat__label">Pending suggestions</span>
              <span className="mgr-stat__value num">{pendingSuggestions.length}</span>
            </div>
          </section>

          {rescoreSummary && rescoreSummary.band_moves?.length > 0 && (
            <section className="mgr-panel" aria-labelledby="rescore-moves-heading">
              <div className="mgr-panel__head">
                <h2 id="rescore-moves-heading" className="mgr-panel__title">
                  Last rescore band changes ({rescoreSummary.model_version})
                </h2>
                <span className="mgr-panel__meta num">
                  {pluralize(rescoreSummary.moved_bands_count, 'case')} moved
                </span>
              </div>
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th scope="col">Case reference</th>
                      <th scope="col" className="data-table__num">Previous score</th>
                      <th scope="col" className="data-table__num">New score</th>
                      <th scope="col">Band change</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rescoreSummary.band_moves.map((move) => (
                      <tr key={move.case_reference}>
                        <td className="num">{move.case_reference}</td>
                        <td className="data-table__num">{move.old_score ?? 'Unscored'}</td>
                        <td className="data-table__num">{move.new_score}</td>
                        <td>
                          {move.old_band} to {move.new_band}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          <section className="mgr-panel" aria-labelledby="pending-suggestions-heading">
            <div className="mgr-panel__head">
              <h2 id="pending-suggestions-heading" className="mgr-panel__title">
                Pending suggestions
              </h2>
              <span className="mgr-panel__meta num">
                {pluralize(pendingSuggestions.length, 'pending suggestion')}
              </span>
            </div>

            {pendingSuggestions.length === 0 ? (
              <div className="empty-state">
                <h3 className="empty-state__title">
                  {outcomes.enough_data ? 'No pending suggestions' : 'Not enough data yet'}
                </h3>
                <p className="empty-state__body">
                  {outcomes.enough_data
                    ? 'No rule-weight changes are waiting for review. Run Recompute suggestions to check current outcomes.'
                    : outcomes.message}
                </p>
              </div>
            ) : (
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th scope="col">Factor</th>
                      <th scope="col" className="data-table__num">Current</th>
                      <th scope="col" className="data-table__num">Proposed</th>
                      <th scope="col">Status</th>
                      <th scope="col">Evidence</th>
                      <th scope="col">Review</th>
                    </tr>
                  </thead>
                  <tbody>
                    {pendingSuggestions.map((item) => (
                      <tr key={item.id}>
                        <td>
                          <span className="data-table__primary">{item.factor_label}</span>
                          <span className="data-table__secondary">{item.factor}</span>
                        </td>
                        <td className="data-table__num">{item.current_weight}</td>
                        <td className="data-table__num">
                          <strong>{item.proposed_weight}</strong>
                          <span className="data-table__secondary">
                            {item.delta >= 0 ? `+${item.delta}` : item.delta} ({item.delta_pct >= 0 ? `+${item.delta_pct}` : item.delta_pct}%)
                          </span>
                        </td>
                        <td>
                          <SuggestionStatusChip status={item.status} />
                        </td>
                        <td className="audit-details">
                          <span>{item.evidence?.rationale || 'Outcome separation exceeded threshold.'}</span>
                          <span className="data-table__secondary num">
                            Sample n={item.evidence?.decided_cases ?? outcomes.decided_cases}
                            {' '}
                            (high n={item.evidence?.high_count ?? 0}, low n={item.evidence?.low_count ?? 0})
                          </span>
                        </td>
                        <td>
                          <div className="drawer-pref-actions">
                            <button
                              type="button"
                              className="btn"
                              disabled={isReadOnly}
                              onClick={() => {
                                setDecisionError('');
                                setDecisionNote('');
                                setDecisionTarget({ suggestion: item, decision: 'APPROVE' });
                              }}
                            >
                              Approve
                            </button>
                            <button
                              type="button"
                              className="btn btn--secondary"
                              disabled={isReadOnly}
                              onClick={() => {
                                setDecisionError('');
                                setDecisionNote('');
                                setDecisionTarget({ suggestion: item, decision: 'REJECT' });
                              }}
                            >
                              Reject
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="mgr-panel" aria-labelledby="outcome-table-heading">
            <div className="mgr-panel__head">
              <h2 id="outcome-table-heading" className="mgr-panel__title">
                Outcome table (confirmed data only)
              </h2>
              <div className="sentiment-tabs" role="group" aria-label="Outcome breakdown view">
                <button
                  type="button"
                  className="sentiment-tab"
                  aria-pressed={outcomeTab === 'band'}
                  onClick={() => setOutcomeTab('band')}
                >
                  By score band
                </button>
                <button
                  type="button"
                  className="sentiment-tab"
                  aria-pressed={outcomeTab === 'factor'}
                  onClick={() => setOutcomeTab('factor')}
                >
                  By scoring factor
                </button>
              </div>
            </div>

            {outcomeTab === 'band' ? (
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th scope="col">Score band</th>
                      <th scope="col" className="data-table__num">Sample</th>
                      <th scope="col" className="data-table__num">Decided</th>
                      {OUTCOME_COLUMNS.map((col) => (
                        <th key={col} scope="col" className="data-table__num">
                          {formatOutcomeLabel(col)}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {(outcomes.by_score_band || []).map((row) => (
                      <tr key={row.band}>
                        <td>
                          <span className="data-table__primary">{row.band}</span>
                          {!row.has_min_sample && (
                            <span className="data-table__secondary">Below minimum sample</span>
                          )}
                        </td>
                        <td className="data-table__num">{row.sample_size}</td>
                        <td className="data-table__num">{row.decided_count}</td>
                        {OUTCOME_COLUMNS.map((col) => (
                          <td key={col} className="data-table__num">
                            {row.counts?.[col] ?? 0}
                            {row.sample_size > 0 && (
                              <span className="data-table__secondary">
                                {formatRatioPercent(row.rates?.[col] ?? 0)}
                              </span>
                            )}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th scope="col">Factor</th>
                      <th scope="col" className="data-table__num">Weight / cap</th>
                      <th scope="col">Exposure group</th>
                      <th scope="col" className="data-table__num">Sample</th>
                      <th scope="col" className="data-table__num">Good</th>
                      <th scope="col" className="data-table__num">Broken / no contact</th>
                      <th scope="col" className="data-table__num">Bad rate</th>
                      <th scope="col" className="data-table__num">Separation</th>
                    </tr>
                  </thead>
                  <tbody>
                    {activeWeightRows.flatMap((factorRow) =>
                      (factorRow.buckets || []).map((bucket, idx) => (
                        <tr key={`${factorRow.factor}-${bucket.bucket}`}>
                          <td>
                            {idx === 0 ? (
                              <span className="data-table__primary">{factorRow.label}</span>
                            ) : (
                              <span className="data-table__secondary">{factorRow.factor}</span>
                            )}
                          </td>
                          <td className="data-table__num">
                            {idx === 0 ? `${factorRow.current_weight} / ${factorRow.cap}` : ''}
                          </td>
                          <td>{bucket.label}</td>
                          <td className="data-table__num">{bucket.sample_size}</td>
                          <td className="data-table__num">{bucket.positive_count}</td>
                          <td className="data-table__num">{bucket.negative_count}</td>
                          <td className="data-table__num">
                            {bucket.bad_rate !== null && bucket.bad_rate !== undefined
                              ? formatRatioPercent(bucket.bad_rate)
                              : 'No data'}
                          </td>
                          <td className="data-table__num">
                            {idx === 0
                              ? factorRow.separation !== null && factorRow.separation !== undefined
                                ? `${factorRow.separation >= 0 ? '+' : ''}${(factorRow.separation * 100).toFixed(1)}%`
                                : 'Too few'
                              : ''}
                          </td>
                        </tr>
                      )),
                    )}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="mgr-panel" aria-labelledby="decision-history-heading">
            <div className="mgr-panel__head">
              <h2 id="decision-history-heading" className="mgr-panel__title">
                Decision history
              </h2>
              <span className="mgr-panel__meta num">
                {pluralize(decidedSuggestions.length, 'decision')}
              </span>
            </div>

            {decidedSuggestions.length === 0 ? (
              <div className="empty-state">
                <h3 className="empty-state__title">No past decisions yet</h3>
                <p className="empty-state__body">
                  Approved and rejected suggestions will appear here with who decided, when, and why.
                </p>
              </div>
            ) : (
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th scope="col">Factor</th>
                      <th scope="col" className="data-table__num">Change</th>
                      <th scope="col">Status</th>
                      <th scope="col">Decided by</th>
                      <th scope="col">Note</th>
                    </tr>
                  </thead>
                  <tbody>
                    {decidedSuggestions.map((item) => (
                      <tr key={item.id}>
                        <td>{item.factor_label}</td>
                        <td className="data-table__num">
                          {item.current_weight} to {item.proposed_weight}
                        </td>
                        <td>
                          <SuggestionStatusChip status={item.status} />
                        </td>
                        <td>
                          <span className="data-table__primary">{item.decided_by_name || 'System'}</span>
                          <span className="data-table__secondary num">
                            {formatDateTime(item.decided_at || item.created_at)}
                          </span>
                        </td>
                        <td className="audit-details">{item.decision_note || 'None'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}

      <ModalDialog
        open={confirmRunOpen}
        title="Confirm recompute suggestions"
        description="Evaluates confirmed case outcomes against current rule weights and proposes +/-20% adjustments when minimum sample size is met. Does not alter scores or weights."
        onClose={() => setConfirmRunOpen(false)}
        busy={running}
      >
        <div className="modal-actions">
          <button
            type="button"
            className="btn btn--secondary"
            disabled={running}
            onClick={() => setConfirmRunOpen(false)}
          >
            Cancel
          </button>
          <button
            type="button"
            className="btn"
            disabled={running}
            aria-busy={running}
            onClick={handleRunLearning}
          >
            {running ? 'Computing…' : 'Confirm recompute'}
          </button>
        </div>
      </ModalDialog>

      <ModalDialog
        open={confirmRescoreOpen}
        title="Confirm rescore open cases"
        description={`Appends new risk score history rows for open cases using active model version ${outcomes?.model_version || 'rules-v1'}. Paid and closed cases are never rescored.`}
        onClose={() => setConfirmRescoreOpen(false)}
        busy={rescoring}
      >
        <div className="modal-actions">
          <button
            type="button"
            className="btn btn--secondary"
            disabled={rescoring}
            onClick={() => setConfirmRescoreOpen(false)}
          >
            Cancel
          </button>
          <button
            type="button"
            className="btn"
            disabled={rescoring}
            aria-busy={rescoring}
            onClick={handleRescore}
          >
            {rescoring ? 'Rescoring…' : 'Confirm rescore'}
          </button>
        </div>
      </ModalDialog>

      <ModalDialog
        open={Boolean(decisionTarget)}
        title={
          decisionTarget?.decision === 'APPROVE'
            ? 'Approve weight suggestion'
            : 'Reject weight suggestion'
        }
        description={
          decisionTarget
            ? `${decisionTarget.suggestion.factor_label}: ${decisionTarget.suggestion.current_weight} to ${decisionTarget.suggestion.proposed_weight}. ${
                decisionTarget.decision === 'APPROVE'
                  ? 'Updates config and bumps model version without rescoring existing cases.'
                  : 'Keeps current scoring weights and model version unchanged.'
              }`
            : ''
        }
        onClose={() => {
          if (!deciding) setDecisionTarget(null);
        }}
        busy={deciding}
      >
        <form className="form-stack" onSubmit={handleDecideSubmit} noValidate>
          <div className="field">
            <label className="field__label" htmlFor="learning-decision-note">
              Decision note (required)
            </label>
            <textarea
              id="learning-decision-note"
              className="field__control field__textarea"
              placeholder="Explain why you approved or rejected this change (no personal data)"
              value={decisionNote}
              onChange={(e) => {
                setDecisionNote(e.target.value);
                setDecisionError('');
              }}
              disabled={deciding}
              maxLength={500}
            />
            {decisionError && (
              <span className="field__helper field__helper--error" role="alert">
                {decisionError}
              </span>
            )}
          </div>
          <div className="modal-actions">
            <button
              type="button"
              className="btn btn--secondary"
              disabled={deciding}
              onClick={() => setDecisionTarget(null)}
            >
              Cancel
            </button>
            <button type="submit" className="btn" disabled={deciding} aria-busy={deciding}>
              {deciding
                ? 'Saving…'
                : decisionTarget?.decision === 'APPROVE'
                  ? 'Confirm approve'
                  : 'Confirm reject'}
            </button>
          </div>
        </form>
      </ModalDialog>
    </>
  );
}
