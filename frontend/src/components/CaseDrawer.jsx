import { useCallback, useEffect, useRef, useState } from 'react';
import { managerApi } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { useT } from '../i18n';
import { translateApiError } from '../i18n/errorMap';
import {
  formatCaseChannel,
  formatChannel,
  formatDate,
  formatDateTime,
  formatDisputeOutcome,
  formatDisputeReason,
  formatInr,
  formatLanguage,
  formatNextAction,
  formatNoteReason,
  formatPaymentSummary,
  pluralize,
} from '../utils/format';
import {
  formatCaseReference,
  formatMaskedArea,
  getFirstName,
  maskAccount,
  maskEmail,
  maskPhone,
} from '../utils/masking';
import { ApiErrorState } from './ApiErrorState';
import { AlertIcon, CheckCircleIcon, CloseIcon, KeyboardIcon, MicIcon } from './Icons';
import { NextActionsList } from './NextActionsList';
import { RiskBadge } from './RiskBadge';
import { ScoreOverridePanel } from './ScoreOverridePanel';
import {
  AttemptStatusChip,
  ChannelChip,
  DisputeStatusChip,
  EscalationChip,
  OverrideChip,
  PromiseStatusChip,
  SentimentChip,
  StatusChip,
} from './StatusChip';

const EVENT_LABELS = {
  SCORE: 'Risk score',
  ALLOCATION: 'Allocation',
  VISIT: 'Visit',
  CALL: 'Call',
  PROMISE: 'Promise',
  DISPUTE: 'Dispute',
};

function sanitizeContactReason(text) {
  if (!text) return '';
  return String(text).replace(/\/pay\/[A-Za-z0-9_-]+/g, '/pay/[REDACTED]');
}

function getBrokenPromisesFromReasons(reasons, fallbackCount) {
  if (!Array.isArray(reasons) || reasons.length === 0) {
    return fallbackCount ?? 0;
  }
  for (const reason of reasons) {
    const match = String(reason).match(/^(\d+)\s+broken\s+promises?\b/i);
    if (match) {
      return Number(match[1]);
    }
  }
  return 0;
}

export function CaseDrawer({ caseId, caseSummary, onClose, onCaseUpdated }) {
  const { token, user } = useAuth();
  const { t, lang } = useT();
  const panelRef = useRef(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [detail, setDetail] = useState(null);
  const [timeline, setTimeline] = useState([]);
  const [attempts, setAttempts] = useState([]);
  const [promises, setPromises] = useState([]);
  const [disputes, setDisputes] = useState([]);
  const [notes, setNotes] = useState([]);
  const [nextActions, setNextActions] = useState([]);
  const [nextActionsDisclaimer, setNextActionsDisclaimer] = useState('');
  const [latestSentiment, setLatestSentiment] = useState(null);
  const [overrideNoteId, setOverrideNoteId] = useState(null);
  const [overrideSentiment, setOverrideSentiment] = useState('NEUTRAL');
  const [overrideReason, setOverrideReason] = useState('');
  const [savingOverride, setSavingOverride] = useState(false);
  const [overrideFeedback, setOverrideFeedback] = useState(null);
  const [prefOpen, setPrefOpen] = useState(false);
  const [prefReason, setPrefReason] = useState('');
  const [savingPref, setSavingPref] = useState(false);
  const [prefFeedback, setPrefFeedback] = useState(null);

  const loadDrawerData = useCallback(async () => {
    if (!token || !caseId) return;
    setLoading(true);
    setError('');
    try {
      const [detailRes, timelineRes, attemptsRes, promisesRes, disputesRes, notesRes, nextActionsRes] =
        await Promise.all([
          managerApi.getCaseDetail(token, caseId),
          managerApi.getCaseTimeline(token, caseId),
          managerApi.getContactAttempts(token, caseId),
          managerApi.getCasePromises(token, caseId),
          managerApi.getCaseDisputes(token, caseId),
          managerApi.getCaseNotes(token, caseId),
          managerApi.getNextActions(token, caseId).catch(() => ({ suggestions: [] })),
        ]);
      setDetail(detailRes);
      setTimeline(timelineRes?.items || []);
      setAttempts(attemptsRes?.items || []);
      setPromises(promisesRes?.items || []);
      setDisputes(disputesRes?.items || []);
      setNotes(notesRes?.items || []);
      setLatestSentiment(notesRes?.latest_sentiment || null);
      setNextActions(nextActionsRes?.suggestions || []);
      setNextActionsDisclaimer(
        nextActionsRes?.disclaimer || 'Suggestions are rule-based hints only. No automated action is taken.',
      );
    } catch (err) {
      setError(translateApiError(err, t, 'drawer.loadError'));
    } finally {
      setLoading(false);
    }
  }, [token, caseId, t]);

  useEffect(() => {
    loadDrawerData();
  }, [loadDrawerData]);

  useEffect(() => {
    if (!caseId) return undefined;
    const prevFocus = document.activeElement;
    if (panelRef.current) {
      const closeBtn = panelRef.current.querySelector('button');
      if (closeBtn && typeof closeBtn.focus === 'function') closeBtn.focus();
    }
    const onKeyDown = (event) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        onClose();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.removeEventListener('keydown', onKeyDown);
      if (prevFocus && typeof prevFocus.focus === 'function') prevFocus.focus();
    };
  }, [caseId, onClose]);

  if (!caseId) return null;

  const caseRef = formatCaseReference(caseId, caseSummary?.case_reference);
  const maskedAcc = maskAccount(detail?.account?.masked_account || detail?.account?.account_number || caseSummary?.masked_account);
  const borrower = detail?.borrower;
  const account = detail?.account;
  const borrowerFirst = getFirstName(borrower?.full_name || caseSummary?.borrower_name);

  return (
    <div
      className="drawer-backdrop"
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <aside
        ref={panelRef}
        className="drawer-panel"
        role="dialog"
        aria-modal="true"
        aria-label={`Case ${caseRef} details`}
      >
        <div className="drawer-head">
          <div className="modal-header__text">
            <h2 className="modal-title num">{caseRef}</h2>
            <p className="modal-subtitle">
              {borrowerFirst}, {borrower?.city || caseSummary?.city || 'Unknown city'}
            </p>
            <div className="case-card__chips">
              <RiskBadge
                band={detail?.score_band || caseSummary?.score_band}
                score={detail?.risk_score ?? caseSummary?.risk_score}
              />
              <OverrideChip activeOverride={detail?.active_override || caseSummary?.active_override} />
              <StatusChip status={detail?.status || caseSummary?.status} />
              <ChannelChip channel={detail?.channel || caseSummary?.channel} />
              <EscalationChip nextAction={detail?.next_action || caseSummary?.next_action} />
              {latestSentiment && <SentimentChip sentiment={latestSentiment} />}
            </div>
          </div>
          <button
            type="button"
            className="icon-btn"
            aria-label="Close drawer"
            onClick={onClose}
          >
            <CloseIcon size={18} />
          </button>
        </div>

        <div className="drawer-body">
          {loading && (
            <div className="skeleton-stack" role="status" aria-label="Loading case detail">
              <div className="skeleton-row" />
              <div className="skeleton-card" />
              <div className="skeleton-card" />
            </div>
          )}

          {!loading && error && (
            <ApiErrorState
              title="Could not load case"
              message={error}
              onRetry={loadDrawerData}
            />
          )}

          {!loading && !error && detail && (
            <>
              <section className="detail-section" aria-labelledby="drawer-borrower-heading">
                <h3 id="drawer-borrower-heading" className="section-heading">{t('drawer.maskedBorrower')}</h3>
                <dl className="kv-list">
                  <div className="kv-item">
                    <dt>{t('drawer.firstName')}</dt>
                    <dd>{borrowerFirst}</dd>
                  </div>
                  <div className="kv-item">
                    <dt>{t('drawer.phoneMasked')}</dt>
                    <dd className="num">{maskPhone(borrower?.phone)}</dd>
                  </div>
                  <div className="kv-item">
                    <dt>{t('caseDetail.emailMasked')}</dt>
                    <dd>{borrower?.email ? maskEmail(borrower.email) : t('caseDetail.noneRecorded')}</dd>
                  </div>
                  <div className="kv-item">
                    <dt>{t('caseDetail.language')}</dt>
                    <dd>{borrower?.preferred_language || 'en'}</dd>
                  </div>
                  <div className="kv-item kv-item--wide">
                    <dt>{t('drawer.areaFull')}</dt>
                    <dd>{formatMaskedArea(borrower?.city, borrower?.state, borrower?.pin_code)}</dd>
                  </div>
                  {(detail?.branch || detail?.region || detail?.portfolio_code) && (
                    <div className="kv-item kv-item--wide">
                      <dt>{t('drawer.orgUnit')}</dt>
                      <dd>
                        {[
                          detail.branch ? `${t('cases.branch')}: ${detail.branch}` : null,
                          detail.region ? `${t('cases.region')}: ${detail.region}` : null,
                          detail.portfolio_code
                            ? `${t('cases.portfolioCode')}: ${detail.portfolio_code}`
                            : null,
                        ]
                          .filter(Boolean)
                          .join(' | ')}
                      </dd>
                    </div>
                  )}
                  <div className="kv-item kv-item--wide">
                    <dt>{t('drawer.contactReveals')}</dt>
                    <dd className="num">
                      {t('drawer.contactRevealedCount', { count: detail.contact_reveal_count ?? 0 })}
                    </dd>
                  </div>
                  <div className="kv-item kv-item--wide">
                    <dt>{t('drawer.digitalReminders')}</dt>
                    <dd>
                      {borrower?.do_not_contact
                        ? t('drawer.optedOut', { source: borrower.do_not_contact_source || 'UNKNOWN' })
                        : t('drawer.allowed')}
                    </dd>
                  </div>
                </dl>
                {prefFeedback && (
                  <div
                    className={`notice ${prefFeedback.type === 'success' ? 'notice--success' : 'notice--error'}`}
                    role={prefFeedback.type === 'success' ? 'status' : 'alert'}
                  >
                    <span className="notice__icon">
                      {prefFeedback.type === 'success' ? <CheckCircleIcon size={16} /> : <AlertIcon size={16} />}
                    </span>
                    <span className="notice__body">{prefFeedback.text}</span>
                  </div>
                )}
                {!prefOpen ? (
                  <button
                    type="button"
                    className="btn btn--secondary"
                    onClick={() => {
                      setPrefFeedback(null);
                      setPrefReason('');
                      setPrefOpen(true);
                    }}
                  >
                    {borrower?.do_not_contact ? t('drawer.clearOptOut') : t('drawer.markDnc')}
                  </button>
                ) : (
                  <form
                    className="drawer-pref-form"
                    onSubmit={async (e) => {
                      e.preventDefault();
                      const cleaned = prefReason.trim();
                      if (cleaned.length < 3) {
                        setPrefFeedback({ type: 'error', text: 'Enter a reason (at least 3 characters).' });
                        return;
                      }
                      const nextValue = !borrower?.do_not_contact;
                      setSavingPref(true);
                      setPrefFeedback(null);
                      try {
                        await managerApi.updateContactPreference(token, caseId, {
                          doNotContact: nextValue,
                          reason: cleaned,
                        });
                        setPrefOpen(false);
                        setPrefReason('');
                        await loadDrawerData();
                        setPrefFeedback({
                          type: 'success',
                          text: nextValue
                            ? 'Borrower marked do not contact. Digital reminders are paused.'
                            : 'Opt-out cleared. Digital reminders are allowed again.',
                        });
                      } catch (err) {
                        setPrefFeedback({
                          type: 'error',
                          text: err?.message || 'Unable to update reminder preference.',
                        });
                      } finally {
                        setSavingPref(false);
                      }
                    }}
                  >
                    <label className="field__label" htmlFor="drawer-pref-reason">
                      Reason to {borrower?.do_not_contact ? 'clear opt-out' : 'stop digital reminders'}
                    </label>
                    <input
                      id="drawer-pref-reason"
                      type="text"
                      className="field__control"
                      placeholder="e.g. Borrower withdrew request at branch"
                      value={prefReason}
                      onChange={(e) => setPrefReason(e.target.value)}
                      disabled={savingPref}
                      maxLength={255}
                    />
                    <div className="drawer-pref-actions">
                      <button type="submit" className="btn" disabled={savingPref}>
                        {savingPref ? 'Saving…' : borrower?.do_not_contact ? 'Confirm clear opt-out' : 'Confirm do not contact'}
                      </button>
                      <button
                        type="button"
                        className="btn btn--secondary"
                        onClick={() => {
                          setPrefOpen(false);
                          setPrefReason('');
                        }}
                        disabled={savingPref}
                      >
                        Cancel
                      </button>
                    </div>
                  </form>
                )}
                <p className="detail-sub">
                  {t('drawer.hiddenNotice')}
                </p>
              </section>

              <section className="detail-section" aria-labelledby="drawer-account-heading">
                <h3 id="drawer-account-heading" className="section-heading">{t('drawer.loanSummary')}</h3>
                <dl className="kv-list">
                  <div className="kv-item">
                    <dt>{t('drawer.accountMasked')}</dt>
                    <dd className="num">{maskedAcc}</dd>
                  </div>
                  <div className="kv-item">
                    <dt>{t('cases.channel')}</dt>
                    <dd>{formatCaseChannel(detail.channel)}</dd>
                  </div>
                  <div className="kv-item">
                    <dt>{t('caseDetail.overdueAmount')}</dt>
                    <dd className="num">{formatInr(account?.overdue_amount, lang)}</dd>
                  </div>
                  <div className="kv-item">
                    <dt>{t('caseDetail.amountDue')}</dt>
                    <dd className="num">{formatInr(detail.amount_due, lang)}</dd>
                  </div>
                  <div className="kv-item">
                    <dt>{t('drawer.confirmedPaid')}</dt>
                    <dd className="num">{formatInr(detail.amount_paid, lang)}</dd>
                  </div>
                  <div className="kv-item">
                    <dt>{t('drawer.paymentStatus')}</dt>
                    <dd>{formatPaymentSummary(detail.payment_summary)}</dd>
                  </div>
                  <div className="kv-item">
                    <dt>{t('caseDetail.daysPastDue')}</dt>
                    <dd className="num">{account?.dpd ?? 0}</dd>
                  </div>
                  <div className="kv-item">
                    <dt>{t('caseDetail.missedEmis')}</dt>
                    <dd className="num">{account?.missed_emis ?? 0}</dd>
                  </div>
                  <div className="kv-item">
                    <dt>{t('drawer.brokenPromises')}</dt>
                    <dd className="num">{getBrokenPromisesFromReasons(detail.reasons, account?.broken_promises)}</dd>
                  </div>
                  <div className="kv-item">
                    <dt>{t('drawer.defaultFlag')}</dt>
                    <dd>{detail.is_default ? t('drawer.defaultValue') : t('drawer.standardValue')}</dd>
                  </div>
                  <div className="kv-item">
                    <dt>{t('cases.colNextAction')}</dt>
                    <dd>{formatNextAction(detail.next_action) || t('common.none')}</dd>
                  </div>
                  <div className="kv-item">
                    <dt>{t('caseDetail.lastPayment')}</dt>
                    <dd className="num">{account?.last_payment_date ? formatDate(account.last_payment_date, lang) : t('caseDetail.noneRecorded')}</dd>
                  </div>
                  {detail.next_action_note && (
                    <div className="kv-item kv-item--wide">
                      <dt>{t('drawer.managerNote')}</dt>
                      <dd>{detail.next_action_note}</dd>
                    </div>
                  )}
                </dl>
              </section>

              <section className="detail-section" aria-labelledby="drawer-reasons-heading">
                <h3 id="drawer-reasons-heading" className="section-heading">{t('caseDetail.riskReasonsHeading')}</h3>
                {detail.reasons?.length > 0 ? (
                  <ul className="reason-list">
                    {detail.reasons.map((reason) => (
                      <li key={reason}>{reason}</li>
                    ))}
                  </ul>
                ) : (
                  <p className="detail-sub">{t('common.noData')}</p>
                )}
              </section>

              <ScoreOverridePanel
                token={token}
                userRole={user?.role}
                caseId={caseId}
                caseStatus={detail.status}
                originalScore={detail.original_risk_score ?? detail.risk_score}
                effectiveScore={detail.risk_score}
                activeOverride={detail.active_override}
                onUpdated={async () => {
                  await loadDrawerData();
                  if (typeof onCaseUpdated === 'function') await onCaseUpdated();
                }}
              />

              <NextActionsList
                suggestions={nextActions}
                disclaimer={nextActionsDisclaimer}
                headingId="drawer-next-actions-heading"
              />

              <section className="detail-section" aria-labelledby="drawer-score-history-heading">
                <h3 id="drawer-score-history-heading" className="section-heading">{t('caseDetail.scoreHistoryHeading')}</h3>
                {detail.score_history?.length > 0 ? (
                  <ul className="history-list">
                    {detail.score_history.map((entry) => (
                      <li key={entry.id} className="history-item">
                        <div className="timeline-item__top">
                          <RiskBadge band={entry.band} score={entry.score} />
                          <span className="timeline-item__time num">{formatDateTime(entry.created_at, lang)}</span>
                        </div>
                        <p className="timeline-item__detail">
                          {entry.reasons?.join('; ')} ({entry.model_version})
                        </p>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="detail-sub">{t('common.noData')}</p>
                )}
              </section>

              <section className="detail-section" aria-labelledby="drawer-promises-heading">
                <h3 id="drawer-promises-heading" className="section-heading">{t('drawer.promises')}</h3>
                {promises.length > 0 ? (
                  <ul className="history-list">
                    {promises.map((item) => (
                      <li key={item.id} className="history-item">
                        <div className="timeline-item__top">
                          <PromiseStatusChip status={item.status} />
                          <span className="timeline-item__title num">
                            {formatInr(item.promised_amount, lang)}
                          </span>
                        </div>
                        <p className="timeline-item__detail num">
                          {t('promise.promisedDateMeta', { date: formatDate(item.promised_date, lang) })}
                          {item.escalated_to_username ? `, ${t('promise.escalatedToMeta', { name: item.escalated_to_username })}` : ''}
                        </p>
                        {item.note && <p className="timeline-item__detail">{item.note}</p>}
                        {item.cancel_reason && (
                          <p className="timeline-item__detail">{t('promise.cancelReasonMeta', { reason: item.cancel_reason })}</p>
                        )}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="detail-sub">{t('drawer.noPromises')}</p>
                )}
              </section>

              <section className="detail-section" aria-labelledby="drawer-contacts-heading">
                <h3 id="drawer-contacts-heading" className="section-heading">{t('caseDetail.contactHistoryHeading')}</h3>
                {attempts.length > 0 ? (
                  <ul className="contact-list">
                    {attempts.map((attempt) => (
                      <li key={attempt.id} className="contact-item">
                        <div className="contact-item__top">
                          <span className="contact-item__channel">
                            {formatChannel(attempt.channel)}
                            {attempt.language ? `, ${formatLanguage(attempt.language)}` : ''}
                            {attempt.is_mock ? ` (${t('common.mock')})` : ''}
                          </span>
                          <AttemptStatusChip status={attempt.status} />
                        </div>
                        <p className="contact-item__reason">{sanitizeContactReason(attempt.reason)}</p>
                        <span className="timeline-item__time num">{formatDateTime(attempt.sent_at, lang)}</span>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="detail-sub">{t('caseDetail.noContacts')}</p>
                )}
              </section>

              {disputes.length > 0 && (
                <section className="detail-section" aria-labelledby="drawer-disputes-heading">
                  <h3 id="drawer-disputes-heading" className="section-heading">{t('nav.disputes')}</h3>
                  <ul className="history-list">
                    {disputes.map((dispute) => (
                      <li key={dispute.id} className="history-item">
                        <div className="contact-item__top">
                          <span className="contact-item__channel">
                            {formatDisputeReason(dispute.reason_code)}
                          </span>
                          <DisputeStatusChip status={dispute.status} />
                        </div>
                        <p className="timeline-item__detail">{dispute.description}</p>
                        {dispute.resolution_outcome && (
                          <p className="timeline-item__detail">
                            Outcome: {formatDisputeOutcome(dispute.resolution_outcome)}
                            {dispute.resolution_note ? ` - ${dispute.resolution_note}` : ''}
                          </p>
                        )}
                      </li>
                    ))}
                  </ul>
                </section>
              )}

              <section className="detail-section" aria-labelledby="drawer-notes-heading">
                <div className="note-item__head">
                  <h3 id="drawer-notes-heading" className="section-heading">{t('notes.listHeading')}</h3>
                  {latestSentiment && <SentimentChip sentiment={latestSentiment} />}
                </div>
                {overrideFeedback && (
                  <div
                    className={`notice ${overrideFeedback.type === 'success' ? 'notice--success' : 'notice--error'}`}
                    role={overrideFeedback.type === 'success' ? 'status' : 'alert'}
                  >
                    <span className="notice__icon">
                      {overrideFeedback.type === 'success' ? <CheckCircleIcon size={16} /> : <AlertIcon size={16} />}
                    </span>
                    <span className="notice__body">{overrideFeedback.text}</span>
                  </div>
                )}
                {notes.length > 0 ? (
                  <ul className="note-list">
                    {notes.map((note) => (
                      <li key={note.id} className="note-item">
                        <div className="note-item__head">
                          <div className="note-item__tags">
                            <SentimentChip sentiment={note.sentiment} />
                            <span className="note-source-chip">
                              {note.source === 'VOICE' ? <MicIcon size={12} /> : <KeyboardIcon size={12} />}
                              <span>{note.source === 'VOICE' ? 'Voice' : 'Typed'}</span>
                            </span>
                            <span className="note-source-chip">{formatLanguage(note.language)}</span>
                          </div>
                          <span className="timeline-item__time num">{formatDateTime(note.created_at)}</span>
                        </div>
                        <p className="note-text" lang={note.language}>{note.text}</p>
                        <div className="note-meta">
                          <span>By {note.agent_name}</span>
                          {note.reason_code && <span>Reason: {formatNoteReason(note.reason_code)}</span>}
                          {note.sentiment_original && note.sentiment_original !== note.sentiment && (
                            <span>Original rule label: {note.sentiment_original}</span>
                          )}
                          {note.sentiment_override_reason && (
                            <span>Override note: {note.sentiment_override_reason}</span>
                          )}
                        </div>
                        {note.sentiment_matches?.length > 0 && (
                          <p className="note-help">
                            Rule matches:{' '}
                            {note.sentiment_matches
                              .map((m) => `${m.term}${m.negated ? ' (negated)' : ''}`)
                              .join(', ')}
                          </p>
                        )}
                        {overrideNoteId !== note.id ? (
                          <div>
                            <button
                              type="button"
                              className="btn btn--quiet"
                              onClick={() => {
                                setOverrideNoteId(note.id);
                                setOverrideSentiment(note.sentiment || 'NEUTRAL');
                                setOverrideReason('');
                                setOverrideFeedback(null);
                              }}
                            >
                              Correct label
                            </button>
                          </div>
                        ) : (
                          <form
                            className="note-override-form"
                            onSubmit={async (event) => {
                              event.preventDefault();
                              const cleaned = overrideReason.trim();
                              if (cleaned.length < 3) {
                                setOverrideFeedback({
                                  type: 'error',
                                  text: 'Enter a reason (at least 3 characters) to correct the label.',
                                });
                                return;
                              }
                              setSavingOverride(true);
                              setOverrideFeedback(null);
                              try {
                                await managerApi.overrideNoteSentiment(token, note.id, {
                                  sentiment: overrideSentiment,
                                  reason: cleaned,
                                });
                                setOverrideNoteId(null);
                                setOverrideReason('');
                                await loadDrawerData();
                                setOverrideFeedback({
                                  type: 'success',
                                  text: 'Sentiment label updated. Original rule-based value preserved.',
                                });
                              } catch (err) {
                                setOverrideFeedback({
                                  type: 'error',
                                  text: err?.message || 'Unable to update sentiment label.',
                                });
                              } finally {
                                setSavingOverride(false);
                              }
                            }}
                          >
                            <label className="field__label" htmlFor={`override-label-${note.id}`}>
                              Corrected sentiment
                            </label>
                            <select
                              id={`override-label-${note.id}`}
                              className="field__control"
                              value={overrideSentiment}
                              onChange={(e) => setOverrideSentiment(e.target.value)}
                              disabled={savingOverride}
                            >
                              <option value="POSITIVE">{t('status.sentiment.POSITIVE')}</option>
                              <option value="NEUTRAL">{t('status.sentiment.NEUTRAL')}</option>
                              <option value="NEGATIVE">{t('status.sentiment.NEGATIVE')}</option>
                            </select>
                            <label className="field__label" htmlFor={`override-reason-${note.id}`}>
                              Reason for correction
                            </label>
                            <input
                              id={`override-reason-${note.id}`}
                              type="text"
                              className="field__control"
                              placeholder="e.g. sarcasm or nuance missed by starter lexicon"
                              value={overrideReason}
                              onChange={(e) => setOverrideReason(e.target.value)}
                              disabled={savingOverride}
                              maxLength={500}
                            />
                            <div className="drawer-pref-actions">
                              <button type="submit" className="btn" disabled={savingOverride}>
                                {savingOverride ? 'Saving…' : 'Save correction'}
                              </button>
                              <button
                                type="button"
                                className="btn btn--secondary"
                                onClick={() => setOverrideNoteId(null)}
                                disabled={savingOverride}
                              >
                                Cancel
                              </button>
                            </div>
                          </form>
                        )}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="detail-sub">{t('notes.emptyList')}</p>
                )}
              </section>

              <section className="detail-section" aria-labelledby="drawer-timeline-heading">
                <h3 id="drawer-timeline-heading" className="section-heading">{t('drawer.mergedTimeline')}</h3>
                {timeline.length > 0 ? (
                  <ul className="timeline-list">
                    {timeline.map((event) => (
                      <li key={event.id} className="timeline-item">
                        <div className="timeline-item__top">
                          <span className="timeline-item__title">
                            {EVENT_LABELS[event.event_type] || event.event_type}: {event.title}
                          </span>
                          <span className="timeline-item__time num">{formatDateTime(event.timestamp, lang)}</span>
                        </div>
                        <p className="timeline-item__detail">{event.detail}</p>
                        {event.actor && (
                          <span className="timeline-item__time">{t('notes.byAgent', { name: event.actor })}</span>
                        )}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="detail-sub">{t('drawer.noTimeline')}</p>
                )}
              </section>
            </>
          )}
        </div>
      </aside>
    </div>
  );
}
