import { useCallback, useEffect, useState } from 'react';
import { managerApi } from '../../api/client';
import { ApiErrorState } from '../../components/ApiErrorState';
import { AlertIcon, CheckCircleIcon, LockIcon, RefreshIcon } from '../../components/Icons';
import { ModalDialog } from '../../components/ModalDialog';
import { SuggestionStatusChip } from '../../components/StatusChip';
import { useAuth } from '../../context/AuthContext';
import { useT } from '../../i18n';
import { translateApiError } from '../../i18n/errorMap';
import {
  formatDateTime,
  formatOutcomeLabel,
  formatRatioPercent,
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
  const { t } = useT();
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
      setError(translateApiError(err, t, 'learning.loadError'));
    } finally {
      setLoading(false);
    }
  }, [token, t]);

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
        text: result.message || t('learning.recomputeDone'),
      });
      await loadData();
    } catch (err) {
      setConfirmRunOpen(false);
      setActionBanner({
        type: 'error',
        text: err?.message || t('learning.recomputeError'),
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
        text: t('learning.rescoreSummaryBanner', {
          rescored: result.rescored_count,
          version: result.model_version,
          skipped: result.skipped_closed_count,
          moved: result.moved_bands_count,
        }),
      });
      await loadData();
    } catch (err) {
      setConfirmRescoreOpen(false);
      setActionBanner({
        type: 'error',
        text: err?.message || t('learning.rescoreError'),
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
      setDecisionError(t('learning.decisionNoteError'));
      return;
    }
    setDeciding(true);
    setDecisionError('');
    try {
      const res = await managerApi.decideLearningSuggestion(token, decisionTarget.suggestion.id, {
        decision: decisionTarget.decision,
        note: cleaned,
      });
      const text = res.weights_changed
        ? t('learning.decisionSavedApproved', {
            factor: decisionTarget.suggestion.factor_label,
            version: res.model_version,
          })
        : t('learning.decisionSavedRejected', {
            factor: decisionTarget.suggestion.factor_label,
          });
      setDecisionTarget(null);
      setDecisionNote('');
      setActionBanner({ type: 'success', text });
      await loadData();
    } catch (err) {
      setDecisionError(err?.message || t('learning.saveDecisionError'));
    } finally {
      setDeciding(false);
    }
  };

  const activeWeightRows = outcomes?.by_factor || [];

  return (
    <>
      <header className="mgr-page-head">
        <div className="mgr-page-head__text">
          <h1 className="mgr-page-title">{t('learning.title')}</h1>
          <p className="mgr-page-subtitle">
            {t('learning.subtitle')}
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
            <span>{t('common.refresh')}</span>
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
            <span>{t('learning.recompute')}</span>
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
            <span>{t('learning.rescore')}</span>
          </button>
        </div>
      </header>

      <div className="notice" role="note">
        <span className="notice__icon"><AlertIcon size={16} /></span>
        <span>
          {t('learning.transparencyNotice')}
        </span>
      </div>

      {isReadOnly && (
        <div className="notice notice--warning" role="note">
          <span className="notice__icon"><LockIcon size={16} /></span>
          <span>
            {t('learning.readOnlyNote')}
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
        <section className="mgr-panel mgr-panel--padded" role="status" aria-label={t('learning.loadingAria')}>
          <div className="skeleton-stack">
            <div className="skeleton-row" />
            <div className="skeleton-row" />
            <div className="skeleton-row" />
          </div>
        </section>
      )}

      {!loading && error && (
        <ApiErrorState
          title={t('learning.loadErrorTitle')}
          message={error}
          onRetry={loadData}
        />
      )}

      {!loading && !error && outcomes && (
        <>
          <section className="mgr-stat-strip" aria-label={t('learning.modelSummaryAria')}>
            <div className="mgr-stat">
              <span className="mgr-stat__label">{t('learning.modelVersion')}</span>
              <span className="mgr-stat__value num">{outcomes.model_version}</span>
            </div>
            <div className="mgr-stat">
              <span className="mgr-stat__label">{t('learning.totalCases')}</span>
              <span className="mgr-stat__value num">{outcomes.total_cases}</span>
            </div>
            <div className="mgr-stat">
              <span className="mgr-stat__label">{t('learning.decidedOutcomes')}</span>
              <span className="mgr-stat__value num">
                {outcomes.decided_cases} / {outcomes.min_cases}
              </span>
            </div>
            <div className="mgr-stat">
              <span className="mgr-stat__label">{t('learning.pendingSuggestions')}</span>
              <span className="mgr-stat__value num">{pendingSuggestions.length}</span>
            </div>
          </section>

          {rescoreSummary && rescoreSummary.band_moves?.length > 0 && (
            <section className="mgr-panel" aria-labelledby="rescore-moves-heading">
              <div className="mgr-panel__head">
                <h2 id="rescore-moves-heading" className="mgr-panel__title">
                  {t('learning.lastRescoreHeading', { version: rescoreSummary.model_version })}
                </h2>
                <span className="mgr-panel__meta num">
                  {t('learning.casesMoved', { count: rescoreSummary.moved_bands_count })}
                </span>
              </div>
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th scope="col">{t('learning.colCaseRef')}</th>
                      <th scope="col" className="data-table__num">{t('learning.colPrevScore')}</th>
                      <th scope="col" className="data-table__num">{t('learning.colNewScore')}</th>
                      <th scope="col">{t('learning.colBandChange')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rescoreSummary.band_moves.map((move) => (
                      <tr key={move.case_reference}>
                        <td className="num">{move.case_reference}</td>
                        <td className="data-table__num">{move.old_score ?? t('learning.unscored')}</td>
                        <td className="data-table__num">{move.new_score}</td>
                        <td>
                          {t('learning.bandMoveText', { oldBand: move.old_band, newBand: move.new_band })}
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
                {t('learning.pendingHeading')}
              </h2>
              <span className="mgr-panel__meta num">
                {pendingSuggestions.length}
              </span>
            </div>

            {pendingSuggestions.length === 0 ? (
              <div className="empty-state">
                <h3 className="empty-state__title">
                  {outcomes.enough_data ? t('learning.noPending') : t('learning.notEnoughData')}
                </h3>
                <p className="empty-state__body">
                  {outcomes.enough_data
                    ? t('learning.noPendingBody')
                    : outcomes.message}
                </p>
              </div>
            ) : (
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th scope="col">{t('learning.colFactor')}</th>
                      <th scope="col" className="data-table__num">{t('learning.colCurrent')}</th>
                      <th scope="col" className="data-table__num">{t('learning.colProposed')}</th>
                      <th scope="col">{t('learning.colStatus')}</th>
                      <th scope="col">{t('learning.colEvidence')}</th>
                      <th scope="col">{t('learning.colReview')}</th>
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
                          <span>{item.evidence?.rationale || t('learning.defaultRationale')}</span>
                          <span className="data-table__secondary num">
                            {t('learning.sampleMeta', {
                              total: item.evidence?.decided_cases ?? outcomes.decided_cases,
                              high: item.evidence?.high_count ?? 0,
                              low: item.evidence?.low_count ?? 0,
                            })}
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
                              {t('learning.approve')}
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
                              {t('learning.reject')}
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
                {t('learning.outcomeTableHeading')}
              </h2>
              <div className="sentiment-tabs" role="group" aria-label={t('learning.breakdownAria')}>
                <button
                  type="button"
                  className="sentiment-tab"
                  aria-pressed={outcomeTab === 'band'}
                  onClick={() => setOutcomeTab('band')}
                >
                  {t('learning.byBand')}
                </button>
                <button
                  type="button"
                  className="sentiment-tab"
                  aria-pressed={outcomeTab === 'factor'}
                  onClick={() => setOutcomeTab('factor')}
                >
                  {t('learning.byFactor')}
                </button>
              </div>
            </div>

            {outcomeTab === 'band' ? (
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th scope="col">{t('learning.colScoreBand')}</th>
                      <th scope="col" className="data-table__num">{t('learning.colSample')}</th>
                      <th scope="col" className="data-table__num">{t('learning.colDecided')}</th>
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
                            <span className="data-table__secondary">{t('learning.belowMinSample')}</span>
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
                      <th scope="col">{t('learning.colFactor')}</th>
                      <th scope="col" className="data-table__num">{t('learning.colWeightCap')}</th>
                      <th scope="col">{t('learning.colExposureGroup')}</th>
                      <th scope="col" className="data-table__num">{t('learning.colSample')}</th>
                      <th scope="col" className="data-table__num">{t('learning.colGood')}</th>
                      <th scope="col" className="data-table__num">{t('learning.colBrokenNoContact')}</th>
                      <th scope="col" className="data-table__num">{t('learning.colBadRate')}</th>
                      <th scope="col" className="data-table__num">{t('learning.colSeparation')}</th>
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
                              : t('learning.noData')}
                          </td>
                          <td className="data-table__num">
                            {idx === 0
                              ? factorRow.separation !== null && factorRow.separation !== undefined
                                ? `${factorRow.separation >= 0 ? '+' : ''}${(factorRow.separation * 100).toFixed(1)}%`
                                : t('learning.tooFew')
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
                {t('learning.decisionHistory')}
              </h2>
              <span className="mgr-panel__meta num">
                {decidedSuggestions.length}
              </span>
            </div>

            {decidedSuggestions.length === 0 ? (
              <div className="empty-state">
                <h3 className="empty-state__title">{t('learning.noDecisionsTitle')}</h3>
                <p className="empty-state__body">
                  {t('learning.noDecisionsBody')}
                </p>
              </div>
            ) : (
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th scope="col">{t('learning.colFactor')}</th>
                      <th scope="col" className="data-table__num">{t('learning.colChange')}</th>
                      <th scope="col">{t('learning.colStatus')}</th>
                      <th scope="col">{t('learning.colDecidedBy')}</th>
                      <th scope="col">{t('learning.colNote')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {decidedSuggestions.map((item) => (
                      <tr key={item.id}>
                        <td>{item.factor_label}</td>
                        <td className="data-table__num">
                          {t('learning.weightMoveText', {
                            oldWeight: item.current_weight,
                            newWeight: item.proposed_weight,
                          })}
                        </td>
                        <td>
                          <SuggestionStatusChip status={item.status} />
                        </td>
                        <td>
                          <span className="data-table__primary">{item.decided_by_name || t('learning.systemActor')}</span>
                          <span className="data-table__secondary num">
                            {formatDateTime(item.decided_at || item.created_at)}
                          </span>
                        </td>
                        <td className="audit-details">{item.decision_note || t('learning.noneValue')}</td>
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
        title={t('learning.confirmRecomputeTitle')}
        description={t('learning.confirmRecomputeDesc')}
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
            {t('common.cancel')}
          </button>
          <button
            type="button"
            className="btn"
            disabled={running}
            aria-busy={running}
            onClick={handleRunLearning}
          >
            {running ? t('learning.computing') : t('learning.confirmRecomputeBtn')}
          </button>
        </div>
      </ModalDialog>

      <ModalDialog
        open={confirmRescoreOpen}
        title={t('learning.confirmRescoreTitle')}
        description={t('learning.confirmRescoreDesc', { version: outcomes?.model_version || 'rules-v1' })}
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
            {t('common.cancel')}
          </button>
          <button
            type="button"
            className="btn"
            disabled={rescoring}
            aria-busy={rescoring}
            onClick={handleRescore}
          >
            {rescoring ? t('learning.rescoring') : t('learning.confirmRescoreBtn')}
          </button>
        </div>
      </ModalDialog>

      <ModalDialog
        open={Boolean(decisionTarget)}
        title={
          decisionTarget?.decision === 'APPROVE'
            ? t('learning.approveTitle')
            : t('learning.rejectTitle')
        }
        description={
          decisionTarget
            ? t(
                decisionTarget.decision === 'APPROVE'
                  ? 'learning.confirmDescApprove'
                  : 'learning.confirmDescReject',
                {
                  factor: decisionTarget.suggestion.factor_label,
                  oldWeight: decisionTarget.suggestion.current_weight,
                  newWeight: decisionTarget.suggestion.proposed_weight,
                },
              )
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
              {t('learning.decisionNoteLabel')}
            </label>
            <textarea
              id="learning-decision-note"
              className="field__control field__textarea"
              placeholder={t('learning.decisionNotePlaceholder')}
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
              {t('common.cancel')}
            </button>
            <button type="submit" className="btn" disabled={deciding} aria-busy={deciding}>
              {deciding
                ? t('learning.saving')
                : decisionTarget?.decision === 'APPROVE'
                  ? t('learning.confirmApprove')
                  : t('learning.confirmReject')}
            </button>
          </div>
        </form>
      </ModalDialog>
    </>
  );
}
