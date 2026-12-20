import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { agentApi, publicPayApi } from '../api/client';
import {
  AlertIcon,
  ArrowLeftIcon,
  CheckCircleIcon,
  ClockIcon,
  MapPinIcon,
  PhoneIcon,
  ReceiptIcon,
} from '../components/Icons';
import { BorrowerNoteSection, BorrowerNotesList } from '../components/BorrowerNoteSection';
import { DisputeSection } from '../components/DisputeSection';
import { NextActionsList } from '../components/NextActionsList';
import { OfflineBanner } from '../components/OfflineBanner';
import { PromiseSection } from '../components/PromiseSection';
import { ReceiptBox } from '../components/ReceiptBox';
import { RiskBadge } from '../components/RiskBadge';
import { AttemptStatusChip, EscalationChip, OverrideChip, StatusChip } from '../components/StatusChip';
import { useAuth } from '../context/AuthContext';
import { useOffline } from '../context/OfflineContext';
import { useT } from '../i18n';
import { translateApiError } from '../i18n/errorMap';
import { getCaseCache, saveCaseCache } from '../offline/idb';
import { generateClientActionId } from '../offline/privacy';
import {
  formatChannel,
  formatCoords,
  formatDateTime,
  formatInr,
  formatLanguage,
  formatPaymentSummary,
  formatStatus,
  generateIdempotencyKey,
} from '../utils/format';
import { maskAccount } from '../utils/masking';

const VISIT_OUTCOMES = [
  { value: 'Borrower met', labelKey: 'caseDetail.visitOutcomes.borrowerMet' },
  { value: 'Promise discussed', labelKey: 'caseDetail.visitOutcomes.promiseDiscussed' },
  { value: 'Family member met', labelKey: 'caseDetail.visitOutcomes.familyMet' },
  { value: 'Premises locked', labelKey: 'caseDetail.visitOutcomes.premisesLocked' },
  { value: 'Address not found', labelKey: 'caseDetail.visitOutcomes.addressNotFound' },
];

const CALL_OUTCOMES = [
  { value: 'Spoke with borrower', labelKey: 'caseDetail.callOutcomes.spoke' },
  { value: 'No answer', labelKey: 'caseDetail.callOutcomes.noAnswer' },
  { value: 'Switched off', labelKey: 'caseDetail.callOutcomes.switchedOff' },
  { value: 'Callback requested', labelKey: 'caseDetail.callOutcomes.callback' },
  { value: 'Number busy', labelKey: 'caseDetail.callOutcomes.busy' },
];

function geoErrorMessage(error, t) {
  if (!error) return t('caseDetail.gpsGeneric');
  if (error.code === 1) return t('caseDetail.gpsDenied');
  if (error.code === 2) return t('caseDetail.gpsUnavailable');
  if (error.code === 3) return t('caseDetail.gpsTimeout');
  return t('caseDetail.gpsGeneric');
}

const EVENT_LABEL_KEYS = {
  SCORE: 'caseDetail.eventLabels.SCORE',
  ALLOCATION: 'caseDetail.eventLabels.ALLOCATION',
  VISIT: 'caseDetail.eventLabels.VISIT',
  CALL: 'caseDetail.eventLabels.CALL',
  PROMISE: 'caseDetail.eventLabels.PROMISE',
  DISPUTE: 'caseDetail.eventLabels.DISPUTE',
};

export function CaseDetailPage() {
  const { id } = useParams();
  const { token, user } = useAuth();
  const { isOnline, pendingItems, syncVersion, queueAction } = useOffline();
  const { t, lang } = useT();

  const [detail, setDetail] = useState(null);
  const [timeline, setTimeline] = useState([]);
  const [contactAttempts, setContactAttempts] = useState([]);
  const [casePayments, setCasePayments] = useState([]);
  const [promises, setPromises] = useState([]);
  const [disputes, setDisputes] = useState([]);
  const [notes, setNotes] = useState([]);
  const [nextActions, setNextActions] = useState([]);
  const [nextActionsDisclaimer, setNextActionsDisclaimer] = useState('');
  const [cacheSavedAt, setCacheSavedAt] = useState(null);
  const [usingCache, setUsingCache] = useState(false);
  const [promisePrefill, setPromisePrefill] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  // Visit check-in state
  const [locating, setLocating] = useState(false);
  const [geoError, setGeoError] = useState('');
  const [coords, setCoords] = useState(null);
  const [visitOutcome, setVisitOutcome] = useState(VISIT_OUTCOMES[0].value);
  const [visitNotes, setVisitNotes] = useState('');
  const [savingVisit, setSavingVisit] = useState(false);
  const [visitFeedback, setVisitFeedback] = useState(null);

  // Call log state
  const [callOutcome, setCallOutcome] = useState(CALL_OUTCOMES[0].value);
  const [callNotes, setCallNotes] = useState('');
  const [savingCall, setSavingCall] = useState(false);
  const [callFeedback, setCallFeedback] = useState(null);

  // On-spot payment state
  const [payAmount, setPayAmount] = useState('');
  const [payError, setPayError] = useState('');
  const [savingPayment, setSavingPayment] = useState(false);
  const [pendingPayment, setPendingPayment] = useState(null);
  const [triggeringGateway, setTriggeringGateway] = useState(false);
  const [paymentFeedback, setPaymentFeedback] = useState(null);
  const [activeReceipt, setActiveReceipt] = useState(null);
  const [loadingReceiptId, setLoadingReceiptId] = useState(null);

  // Audited phone reveal state (memory-only; never persisted to storage or URL)
  const [showRevealConfirm, setShowRevealConfirm] = useState(false);
  const [revealReason, setRevealReason] = useState('CALL_BORROWER');
  const [revealingPhone, setRevealingPhone] = useState(false);
  const [revealedPhone, setRevealedPhone] = useState('');
  const [revealSecondsLeft, setRevealSecondsLeft] = useState(0);
  const [revealError, setRevealError] = useState('');
  const revealHideTimerRef = useRef(null);
  const revealTickTimerRef = useRef(null);

  const paymentSubmitRef = useRef(false);
  const paymentIdempotencyRef = useRef(null);
  const pollTimerRef = useRef(null);
  const mountedRef = useRef(true);

  const stopPolling = useCallback(() => {
    if (pollTimerRef.current) {
      clearTimeout(pollTimerRef.current);
      pollTimerRef.current = null;
    }
  }, []);

  const stopRevealTimers = useCallback(() => {
    if (revealHideTimerRef.current) {
      clearTimeout(revealHideTimerRef.current);
      revealHideTimerRef.current = null;
    }
    if (revealTickTimerRef.current) {
      clearInterval(revealTickTimerRef.current);
      revealTickTimerRef.current = null;
    }
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      stopPolling();
      stopRevealTimers();
    };
  }, [stopPolling, stopRevealTimers]);

  const applyCachedCase = useCallback(async () => {
    if (!user?.id || !id) return false;
    try {
      const cached = await getCaseCache(user.id, id);
      if (cached && cached.detail) {
        if (!mountedRef.current) return true;
        setDetail(cached.detail);
        setTimeline(cached.timeline || []);
        setContactAttempts(cached.contactAttempts || []);
        setCasePayments(cached.payments || []);
        setPromises(cached.promises || []);
        setDisputes(cached.disputes || []);
        setNotes(cached.notes || []);
        setNextActions(cached.nextActions || []);
        setCacheSavedAt(cached.saved_at || null);
        setUsingCache(true);
        const defaultDue = Number(
          cached.detail?.amount_due ?? cached.detail?.account?.overdue_amount ?? 0,
        );
        setPayAmount(defaultDue > 0 ? String(defaultDue) : '');
        return true;
      }
    } catch {
      // Ignore IndexedDB read errors and fall through to friendly offline error.
    }
    return false;
  }, [user?.id, id]);

  const loadCase = useCallback(async () => {
    if (!token || !id) return;
    setLoading(true);
    setError('');

    if (!isOnline) {
      const hit = await applyCachedCase();
      if (!mountedRef.current) return;
      if (!hit) {
        setDetail(null);
        setError(t('caseDetail.offlineNoCache'));
      }
      setLoading(false);
      return;
    }

    try {
      const [detailData, timelineData, attemptsData, paymentsData, promisesData, disputesData, notesData, nextActionsData] =
        await Promise.all([
          agentApi.getCaseDetail(token, id),
          agentApi.getCaseTimeline(token, id),
          agentApi.getContactAttempts(token, id),
          agentApi.getCasePayments(token, id),
          agentApi.getCasePromises(token, id),
          agentApi.getCaseDisputes(token, id),
          agentApi.getCaseNotes(token, id),
          agentApi.getNextActions(token, id).catch(() => ({ suggestions: [] })),
        ]);
      if (!mountedRef.current) return;
      const bundle = {
        detail: detailData,
        timeline: timelineData?.items || [],
        contactAttempts: attemptsData?.items || [],
        payments: paymentsData?.items || [],
        promises: promisesData?.items || [],
        disputes: disputesData?.items || [],
        notes: notesData?.items || [],
        nextActions: nextActionsData?.suggestions || [],
      };
      setDetail(bundle.detail);
      setTimeline(bundle.timeline);
      setContactAttempts(bundle.contactAttempts);
      setCasePayments(bundle.payments);
      setPromises(bundle.promises);
      setDisputes(bundle.disputes);
      setNotes(bundle.notes);
      setNextActions(bundle.nextActions);
      setNextActionsDisclaimer(
        nextActionsData?.disclaimer || t('nextActions.defaultDisclaimer'),
      );
      setUsingCache(false);
      setCacheSavedAt(new Date().toISOString());
      if (user?.id) {
        // Privacy filter runs inside saveCaseCache (masked data only, own notes only).
        saveCaseCache(user.id, id, bundle).catch(() => {});
      }
      const defaultDue = Number(detailData?.amount_due ?? detailData?.account?.overdue_amount ?? 0);
      setPayAmount(defaultDue > 0 ? String(defaultDue) : '');
    } catch (err) {
      if (!mountedRef.current) return;
      if (err?.status === 0) {
        const hit = await applyCachedCase();
        if (!hit && mountedRef.current) {
          setError(t('caseDetail.offlineNoCache'));
        }
      } else {
        setError(translateApiError(err, t, 'caseDetail.loadError'));
      }
    } finally {
      if (mountedRef.current) setLoading(false);
    }
  }, [token, id, isOnline, user?.id, applyCachedCase, t]);

  useEffect(() => {
    loadCase();
  }, [loadCase, syncVersion]);

  useEffect(() => {
    if (!isOnline) {
      setShowRevealConfirm(false);
    }
  }, [isOnline]);

  const pendingForCase = useMemo(
    () => pendingItems.filter((item) => Number(item.case_id) === Number(id)),
    [pendingItems, id],
  );
  const pendingVisits = useMemo(
    () => pendingForCase.filter((item) => item.type === 'VISIT'),
    [pendingForCase],
  );
  const pendingCalls = useMemo(
    () => pendingForCase.filter((item) => item.type === 'CALL'),
    [pendingForCase],
  );
  const pendingPromises = useMemo(
    () => pendingForCase.filter((item) => item.type === 'PROMISE'),
    [pendingForCase],
  );
  const displayNotes = useMemo(() => {
    const queued = pendingForCase
      .filter((item) => item.type === 'NOTE')
      .map((item) => ({
        id: `pending-${item.client_action_id}`,
        text: item.payload?.text || '',
        language: item.payload?.language || 'en',
        source: item.payload?.source || 'TYPED',
        reason_code: item.payload?.reason_code || null,
        stated_promise_date: item.payload?.stated_promise_date || null,
        sentiment: null,
        agent_name: user?.full_name || user?.username || 'You',
        created_at: item.captured_at,
        waiting_to_sync: true,
      }))
      .reverse();
    return [...queued, ...notes];
  }, [pendingForCase, notes, user?.full_name, user?.username]);

  const caseLabel = detail?.borrower?.full_name
    ? `${detail.borrower.full_name} (CASE-${String(id).padStart(4, '0')})`
    : `CASE-${String(id).padStart(4, '0')}`;

  const captureLocation = () => {
    setGeoError('');
    setVisitFeedback(null);
    if (!navigator.geolocation) {
      setGeoError(t('caseDetail.gpsUnsupported'));
      return;
    }

    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      (position) => {
        setCoords({
          latitude: position.coords.latitude,
          longitude: position.coords.longitude,
          capturedAt: new Date().toISOString(),
        });
        setLocating(false);
      },
      (geoErr) => {
        setGeoError(geoErrorMessage(geoErr, t));
        setLocating(false);
      },
      { enableHighAccuracy: true, timeout: 12000, maximumAge: 0 },
    );
  };

  const handleVisitSubmit = async (event) => {
    event.preventDefault();
    if (!coords) {
      setGeoError(t('caseDetail.gpsRequired'));
      return;
    }
    setSavingVisit(true);
    setVisitFeedback(null);
    const clientActionId = generateClientActionId();
    const capturedAt = coords.capturedAt || new Date().toISOString();
    const visitPayload = {
      latitude: coords.latitude,
      longitude: coords.longitude,
      outcome: visitOutcome,
      notes: visitNotes.trim() || null,
    };

    try {
      if (!isOnline) {
        await queueAction({
          type: 'VISIT',
          caseId: id,
          caseLabel,
          payload: visitPayload,
          capturedAt,
          clientActionId,
        });
        setVisitNotes('');
        setCoords(null);
        setVisitFeedback({
          type: 'info',
          text: t('caseDetail.checkInOffline', { time: formatDateTime(capturedAt, lang) }),
        });
        return;
      }

      const saved = await agentApi.createVisit(token, id, {
        ...visitPayload,
        client_action_id: clientActionId,
        captured_at: capturedAt,
      });
      setVisitNotes('');
      setCoords(null);
      setVisitFeedback({
        type: 'success',
        text: t('caseDetail.checkInSaved', {
          time: formatDateTime(saved.checkin_time, lang),
          status: formatStatus(saved.case_status),
        }),
      });
      await loadCase();
    } catch (err) {
      if (err?.status === 0) {
        try {
          await queueAction({
            type: 'VISIT',
            caseId: id,
            caseLabel,
            payload: visitPayload,
            capturedAt,
            clientActionId,
          });
          setVisitNotes('');
          setCoords(null);
          setVisitFeedback({
            type: 'info',
            text: t('caseDetail.checkInDropped', { time: formatDateTime(capturedAt, lang) }),
          });
          return;
        } catch {
          setVisitFeedback({
            type: 'error',
            text: t('caseDetail.queueCheckInError'),
          });
          return;
        }
      }
      setVisitFeedback({
        type: 'error',
        text: translateApiError(err, t, 'caseDetail.checkInError'),
      });
    } finally {
      setSavingVisit(false);
    }
  };

  const handleCallSubmit = async (event) => {
    event.preventDefault();
    setSavingCall(true);
    setCallFeedback(null);
    const clientActionId = generateClientActionId();
    const capturedAt = new Date().toISOString();
    const callPayload = {
      outcome: callOutcome,
      notes: callNotes.trim() || null,
    };

    try {
      if (!isOnline) {
        await queueAction({
          type: 'CALL',
          caseId: id,
          caseLabel,
          payload: callPayload,
          capturedAt,
          clientActionId,
        });
        setCallNotes('');
        setCallFeedback({
          type: 'info',
          text: t('caseDetail.callOffline', { time: formatDateTime(capturedAt, lang) }),
        });
        return;
      }

      const saved = await agentApi.createCall(token, id, {
        ...callPayload,
        client_action_id: clientActionId,
        captured_at: capturedAt,
      });
      setCallNotes('');
      setCallFeedback({
        type: 'success',
        text: t('caseDetail.callSaved', { time: formatDateTime(saved.sent_at, lang) }),
      });
      const [timelineData, attemptsData] = await Promise.all([
        agentApi.getCaseTimeline(token, id),
        agentApi.getContactAttempts(token, id),
      ]);
      setTimeline(timelineData?.items || []);
      setContactAttempts(attemptsData?.items || []);
    } catch (err) {
      if (err?.status === 0) {
        try {
          await queueAction({
            type: 'CALL',
            caseId: id,
            caseLabel,
            payload: callPayload,
            capturedAt,
            clientActionId,
          });
          setCallNotes('');
          setCallFeedback({
            type: 'info',
            text: t('caseDetail.callDropped', { time: formatDateTime(capturedAt, lang) }),
          });
          return;
        } catch {
          setCallFeedback({
            type: 'error',
            text: t('caseDetail.queueCallError'),
          });
          return;
        }
      }
      setCallFeedback({
        type: 'error',
        text: translateApiError(err, t, 'caseDetail.callError'),
      });
    } finally {
      setSavingCall(false);
    }
  };

  const fetchReceipt = useCallback(
    async (paymentId) => {
      if (!token || !paymentId) return;
      setLoadingReceiptId(paymentId);
      try {
        const receiptData = await agentApi.getPaymentReceipt(token, paymentId);
        if (mountedRef.current) setActiveReceipt(receiptData);
      } catch (err) {
        if (mountedRef.current) {
          setPaymentFeedback({
            type: 'error',
            text: translateApiError(err, t, 'caseDetail.receiptLoadError'),
          });
        }
      } finally {
        if (mountedRef.current) setLoadingReceiptId(null);
      }
    },
    [token, t],
  );

  const pollPaymentStatus = useCallback(
    async (paymentId) => {
      if (!token || !mountedRef.current) return;
      try {
        const snapshot = await agentApi.getPayment(token, paymentId);
        if (!mountedRef.current) return;

        if (snapshot.status === 'CONFIRMED') {
          stopPolling();
          setPendingPayment(null);
          paymentIdempotencyRef.current = null;
          setPaymentFeedback({
            type: 'success',
            text:
              Number(snapshot.amount_due) === 0
                ? t('caseDetail.paymentFullConfirmed')
                : t('caseDetail.paymentPartialConfirmed', { due: formatInr(snapshot.amount_due, lang) }),
          });
          await loadCase();
          await fetchReceipt(paymentId);
          return;
        }

        if (snapshot.status === 'FAILED') {
          stopPolling();
          setPendingPayment(null);
          paymentIdempotencyRef.current = null;
          setPaymentFeedback({
            type: 'error',
            text: t('caseDetail.paymentFailed'),
          });
          await loadCase();
          return;
        }

        pollTimerRef.current = setTimeout(() => {
          pollPaymentStatus(paymentId);
        }, 1200);
      } catch (err) {
        if (!mountedRef.current) return;
        stopPolling();
        setPaymentFeedback({
          type: 'error',
          text: translateApiError(err, t, 'caseDetail.paymentStatusError'),
        });
      }
    },
    [token, stopPolling, loadCase, fetchReceipt, t, lang],
  );

  const handleCollectPayment = async (event) => {
    event.preventDefault();
    if (paymentSubmitRef.current || !detail) return;

    const maxDue = Number(detail.amount_due ?? detail.account?.overdue_amount ?? 0);
    const numeric = Number(payAmount);
    if (!Number.isFinite(numeric) || numeric <= 0) {
      setPayError(t('pay.amountInvalidPositive'));
      return;
    }
    if (numeric > maxDue) {
      setPayError(t('caseDetail.amountMaxError', { max: formatInr(maxDue, lang) }));
      return;
    }

    setPayError('');
    setPaymentFeedback(null);
    setActiveReceipt(null);
    paymentSubmitRef.current = true;
    setSavingPayment(true);
    if (!paymentIdempotencyRef.current) {
      paymentIdempotencyRef.current = generateIdempotencyKey('spot');
    }

    try {
      const initiated = await agentApi.createOnSpotPayment(
        token,
        id,
        numeric.toFixed(2),
        paymentIdempotencyRef.current,
      );
      if (!mountedRef.current) return;
      setPendingPayment(initiated);
      setPaymentFeedback(null);
      pollPaymentStatus(initiated.payment_id);
    } catch (err) {
      if (!mountedRef.current) return;
      setPaymentFeedback({
        type: 'error',
        text: translateApiError(err, t, 'caseDetail.paymentInitError'),
      });
    } finally {
      paymentSubmitRef.current = false;
      if (mountedRef.current) setSavingPayment(false);
    }
  };

  const handleDemoGateway = async (outcome) => {
    if (!pendingPayment || triggeringGateway) return;
    setTriggeringGateway(true);
    try {
      await publicPayApi.mockGatewayPay(pendingPayment.gateway_reference, outcome);
      if (mountedRef.current) {
        await pollPaymentStatus(pendingPayment.payment_id);
      }
    } catch (err) {
      if (mountedRef.current) {
        setPaymentFeedback({
          type: 'error',
          text: translateApiError(err, t, 'caseDetail.gatewayError'),
        });
      }
    } finally {
      if (mountedRef.current) setTriggeringGateway(false);
    }
  };

  if (loading) {
    return (
      <>
        <Link to="/agent" className="back-link">
          <ArrowLeftIcon size={16} />
          <span>{t('sync.backToWorklist')}</span>
        </Link>
        <div className="skeleton-stack" role="status" aria-label={t('caseDetail.loadingCase')}>
          <div className="skeleton-card" />
          <div className="skeleton-card" />
        </div>
      </>
    );
  }

  if (error || !detail) {
    return (
      <>
        <Link to="/agent" className="back-link">
          <ArrowLeftIcon size={16} />
          <span>{t('sync.backToWorklist')}</span>
        </Link>
        <div className="notice notice--error" role="alert">
          <span className="notice__icon"><AlertIcon size={16} /></span>
          <div className="form-stack">
            <span>{error || t('caseDetail.notFound')}</span>
            <button type="button" className="btn btn--quiet" onClick={loadCase}>
              {t('pay.tryAgain')}
            </button>
          </div>
        </div>
      </>
    );
  }

  const { borrower, account } = detail;
  const isClosed = detail.status === 'PAID' || detail.status === 'CLOSED';

  const handleRevealPhone = async () => {
    setRevealingPhone(true);
    setRevealError('');
    try {
      const data = await agentApi.revealContact(token, id, revealReason);
      const ttl = Number(data?.expires_in_seconds) || 30;
      stopRevealTimers();
      setRevealedPhone(data?.phone || '');
      setRevealSecondsLeft(ttl);
      setShowRevealConfirm(false);
      revealHideTimerRef.current = setTimeout(() => {
        setRevealedPhone('');
        setRevealSecondsLeft(0);
        stopRevealTimers();
      }, ttl * 1000);
      revealTickTimerRef.current = setInterval(() => {
        setRevealSecondsLeft((prev) => (prev > 1 ? prev - 1 : 0));
      }, 1000);
    } catch (err) {
      setRevealError(translateApiError(err, t, 'caseDetail.revealError'));
    } finally {
      setRevealingPhone(false);
    }
  };

  return (
    <>
      <Link to="/agent" className="back-link">
        <ArrowLeftIcon size={16} />
        <span>{t('sync.backToWorklist')}</span>
      </Link>

      {(!isOnline || usingCache) && <OfflineBanner savedAt={cacheSavedAt} />}

      <header className="detail-header">
        <h1 className="detail-title">{borrower.full_name}</h1>
        <p className="detail-sub">
          {borrower.city}, {borrower.state} {borrower.pin_code}
        </p>
        <div className="case-card__chips">
          <RiskBadge band={detail.score_band} score={detail.risk_score} />
          <OverrideChip activeOverride={detail.active_override} />
          <StatusChip status={detail.status} />
          <EscalationChip nextAction={detail.next_action} />
        </div>
        {detail.active_override?.active && (
          <div className="notice notice--warning" role="status">
            <span className="notice__icon"><AlertIcon size={16} /></span>
            <span>
              {t('caseDetail.overrideBanner', {
                original: detail.active_override.original_score,
                override: detail.active_override.override_score,
                by: detail.active_override.created_by_name || 'Manager',
                until: formatDateTime(detail.active_override.expires_at, lang),
                reason: detail.active_override.reason,
              })}
            </span>
          </div>
        )}
      </header>

      <section className="detail-section" aria-labelledby="borrower-heading">
        <h2 id="borrower-heading" className="section-heading">{t('caseDetail.borrowerHeading')}</h2>
        {borrower.do_not_contact && (
          <div className="notice notice--warning" role="status">
            <span className="notice__icon"><AlertIcon size={16} /></span>
            <span>{t('caseDetail.optOutNotice')}</span>
          </div>
        )}
        <dl className="kv-list">
          <div className="kv-item kv-item--wide">
            <dt>{t('caseDetail.phone')}</dt>
            <dd className="num reveal-phone-row">
              {revealedPhone ? (
                <>
                  <a href={`tel:${revealedPhone}`} className="tel-link">
                    {revealedPhone}
                  </a>
                  <span className="detail-sub">{t('caseDetail.hidesIn', { seconds: revealSecondsLeft })}</span>
                </>
              ) : (
                <span>{borrower.phone}</span>
              )}
              {!isClosed && !revealedPhone && !showRevealConfirm && (
                <>
                  <button
                    type="button"
                    className="btn btn--secondary"
                    disabled={!isOnline}
                    onClick={() => {
                      setRevealError('');
                      setShowRevealConfirm(true);
                    }}
                  >
                    {t('caseDetail.showPhone')}
                  </button>
                  {!isOnline && (
                    <span className="detail-sub">{t('common.needsConnection')}</span>
                  )}
                </>
              )}
            </dd>
          </div>
          {showRevealConfirm && !revealedPhone && !isClosed && (
            <div className="kv-item kv-item--wide">
              <div className="notice" role="region" aria-label={t('caseDetail.confirmRevealAria')}>
                <div className="reveal-confirm-body">
                  <p>
                    <strong>{t('caseDetail.revealLoggedPrefix')}</strong> {t('caseDetail.revealLoggedBody')}
                  </p>
                  <div className="reveal-confirm-controls">
                    <label className="sr-only" htmlFor="reveal-reason-select">{t('caseDetail.revealReasonAria')}</label>
                    <select
                      id="reveal-reason-select"
                      className="field__control"
                      value={revealReason}
                      onChange={(e) => setRevealReason(e.target.value)}
                      disabled={revealingPhone}
                    >
                      <option value="CALL_BORROWER">{t('caseDetail.revealCall')}</option>
                      <option value="VERIFY_IDENTITY">{t('caseDetail.revealVerify')}</option>
                    </select>
                    <button
                      type="button"
                      className="btn"
                      onClick={handleRevealPhone}
                      disabled={revealingPhone}
                    >
                      {revealingPhone ? t('caseDetail.revealing') : t('caseDetail.confirmReveal')}
                    </button>
                    <button
                      type="button"
                      className="btn btn--secondary"
                      onClick={() => setShowRevealConfirm(false)}
                      disabled={revealingPhone}
                    >
                      {t('common.cancel')}
                    </button>
                  </div>
                  {revealError && (
                    <p className="field__helper field__helper--error" role="alert">{revealError}</p>
                  )}
                </div>
              </div>
            </div>
          )}
          <div className="kv-item">
            <dt>{t('caseDetail.language')}</dt>
            <dd>{borrower.preferred_language}</dd>
          </div>
          {borrower.email && (
            <div className="kv-item kv-item--wide">
              <dt>{t('caseDetail.emailMasked')}</dt>
              <dd>{borrower.email}</dd>
            </div>
          )}
          {borrower.address && (
            <div className="kv-item kv-item--wide">
              <dt>{t('caseDetail.areaCityPin')}</dt>
              <dd>{borrower.address}</dd>
            </div>
          )}
        </dl>
        <p className="detail-sub">{t('caseDetail.maskedNotice')}</p>
      </section>

      <section className="detail-section" aria-labelledby="account-heading">
        <h2 id="account-heading" className="section-heading">{t('caseDetail.loanAccountHeading')}</h2>
        <dl className="kv-list">
          <div className="kv-item kv-item--wide">
            <dt>{t('caseDetail.accountNumber')}</dt>
            <dd className="num">{maskAccount(account.masked_account || account.account_number)}</dd>
          </div>
          <div className="kv-item">
            <dt>{t('caseDetail.overdueAmount')}</dt>
            <dd className="num">{formatInr(account.overdue_amount, lang)}</dd>
          </div>
          <div className="kv-item">
            <dt>{t('caseDetail.daysPastDue')}</dt>
            <dd className="num">{account.dpd}</dd>
          </div>
          <div className="kv-item">
            <dt>{t('caseDetail.emiAmount')}</dt>
            <dd className="num">{formatInr(account.emi_amount, lang)}</dd>
          </div>
          <div className="kv-item">
            <dt>{t('caseDetail.missedEmis')}</dt>
            <dd className="num">{account.missed_emis}</dd>
          </div>
          <div className="kv-item">
            <dt>{t('caseDetail.loanAmount')}</dt>
            <dd className="num">{formatInr(account.loan_amount, lang)}</dd>
          </div>
          <div className="kv-item">
            <dt>{t('caseDetail.lastPayment')}</dt>
            <dd className="num">{account.last_payment_date || t('caseDetail.noneRecorded')}</dd>
          </div>
        </dl>
      </section>

      <section className="detail-section" aria-labelledby="score-heading">
        <h2 id="score-heading" className="section-heading">
          {t('caseDetail.riskReasonsHeading')}
        </h2>
        <ul className="reason-list">
          {detail.reasons.map((reason) => (
            <li key={reason}>{reason}</li>
          ))}
        </ul>
      </section>

      <NextActionsList
        suggestions={nextActions}
        disclaimer={nextActionsDisclaimer}
        headingId="agent-next-actions-heading"
        headingLevel="h2"
      />

      <section className="action-panel" aria-labelledby="visit-heading">
        <h2 id="visit-heading" className="section-heading">{t('caseDetail.checkInHeading')}</h2>
        <button
          type="button"
          className="btn btn--secondary btn--full"
          onClick={captureLocation}
          disabled={locating || savingVisit}
          aria-busy={locating}
        >
          {locating ? <span className="spinner" aria-hidden="true" /> : <MapPinIcon size={18} />}
          <span>{locating ? t('caseDetail.capturingGps') : coords ? t('caseDetail.refreshGps') : t('caseDetail.checkInHeading')}</span>
        </button>

        {geoError && (
          <div className="notice notice--error" role="alert">
            <span className="notice__icon"><AlertIcon size={16} /></span>
            <div className="form-stack">
              <span>{geoError}</span>
              <button type="button" className="btn btn--quiet" onClick={captureLocation}>
                {t('common.retry')}
              </button>
            </div>
          </div>
        )}

        {coords && (
          <div className="coords-box" role="status">
            <span className="num">{t('caseDetail.coordsLabel', { coords: formatCoords(coords.latitude, coords.longitude) })}</span>
            <span className="num">{t('caseDetail.capturedLabel', { time: formatDateTime(coords.capturedAt, lang) })}</span>
          </div>
        )}

        <form className="form-stack" onSubmit={handleVisitSubmit}>
          <div className="field">
            <label className="field__label" htmlFor="visit-outcome">{t('caseDetail.visitOutcome')}</label>
            <select
              id="visit-outcome"
              className="field__control"
              value={visitOutcome}
              onChange={(e) => setVisitOutcome(e.target.value)}
              disabled={savingVisit}
            >
              {VISIT_OUTCOMES.map((opt) => (
                <option key={opt.value} value={opt.value}>{t(opt.labelKey)}</option>
              ))}
            </select>
          </div>

          <div className="field">
            <label className="field__label" htmlFor="visit-notes">{t('caseDetail.visitNotes')}</label>
            <textarea
              id="visit-notes"
              className="field__control field__textarea"
              placeholder={t('caseDetail.visitNotesPlaceholder')}
              value={visitNotes}
              onChange={(e) => setVisitNotes(e.target.value)}
              disabled={savingVisit}
              maxLength={2000}
            />
          </div>

          {visitFeedback && (visitFeedback.type !== 'info' || pendingVisits.length === 0) && (
            <div
              className={`notice ${
                visitFeedback.type === 'success'
                  ? 'notice--success'
                  : visitFeedback.type === 'info'
                    ? 'notice--warning'
                    : 'notice--error'
              }`}
              role={visitFeedback.type === 'error' ? 'alert' : 'status'}
            >
              <span className="notice__icon">
                {visitFeedback.type === 'success' ? (
                  <CheckCircleIcon size={16} />
                ) : visitFeedback.type === 'info' ? (
                  <ClockIcon size={16} />
                ) : (
                  <AlertIcon size={16} />
                )}
              </span>
              <span>{visitFeedback.text}</span>
            </div>
          )}

          {pendingVisits.map((item) => (
            <div key={item.client_action_id} className="notice notice--warning" role="status">
              <span className="notice__icon"><ClockIcon size={16} /></span>
              <span>
                {t('caseDetail.waitingSyncLine', {
                  label: item.payload?.outcome || t('sync.typeVisit'),
                  time: formatDateTime(item.captured_at, lang),
                })}
              </span>
            </div>
          ))}

          <button
            type="submit"
            className="btn btn--full"
            disabled={savingVisit || locating || !coords}
            aria-busy={savingVisit}
          >
            {savingVisit && <span className="spinner" aria-hidden="true" />}
            <span>{savingVisit ? t('caseDetail.savingCheckIn') : t('caseDetail.saveCheckIn')}</span>
          </button>
        </form>
      </section>

      <section className="action-panel" aria-labelledby="call-heading">
        <h2 id="call-heading" className="section-heading">{t('caseDetail.callHeading')}</h2>
        <form className="form-stack" onSubmit={handleCallSubmit}>
          <div className="field">
            <label className="field__label" htmlFor="call-outcome">{t('caseDetail.callOutcome')}</label>
            <select
              id="call-outcome"
              className="field__control"
              value={callOutcome}
              onChange={(e) => setCallOutcome(e.target.value)}
              disabled={savingCall}
            >
              {CALL_OUTCOMES.map((opt) => (
                <option key={opt.value} value={opt.value}>{t(opt.labelKey)}</option>
              ))}
            </select>
          </div>

          <div className="field">
            <label className="field__label" htmlFor="call-notes">{t('caseDetail.callNotes')}</label>
            <textarea
              id="call-notes"
              className="field__control field__textarea"
              placeholder={t('caseDetail.callNotesPlaceholder')}
              value={callNotes}
              onChange={(e) => setCallNotes(e.target.value)}
              disabled={savingCall}
              maxLength={2000}
            />
          </div>

          {callFeedback && (callFeedback.type !== 'info' || pendingCalls.length === 0) && (
            <div
              className={`notice ${
                callFeedback.type === 'success'
                  ? 'notice--success'
                  : callFeedback.type === 'info'
                    ? 'notice--warning'
                    : 'notice--error'
              }`}
              role={callFeedback.type === 'error' ? 'alert' : 'status'}
            >
              <span className="notice__icon">
                {callFeedback.type === 'success' ? (
                  <CheckCircleIcon size={16} />
                ) : callFeedback.type === 'info' ? (
                  <ClockIcon size={16} />
                ) : (
                  <AlertIcon size={16} />
                )}
              </span>
              <span>{callFeedback.text}</span>
            </div>
          )}

          {pendingCalls.map((item) => (
            <div key={item.client_action_id} className="notice notice--warning" role="status">
              <span className="notice__icon"><ClockIcon size={16} /></span>
              <span>
                {t('caseDetail.waitingSyncLine', {
                  label: item.payload?.outcome || t('sync.descCall'),
                  time: formatDateTime(item.captured_at, lang),
                })}
              </span>
            </div>
          ))}

          <button
            type="submit"
            className="btn btn--secondary btn--full"
            disabled={savingCall}
            aria-busy={savingCall}
          >
            {savingCall ? <span className="spinner" aria-hidden="true" /> : <PhoneIcon size={18} />}
            <span>{savingCall ? t('caseDetail.savingCall') : t('caseDetail.saveCall')}</span>
          </button>
        </form>
      </section>

      <BorrowerNoteSection
        token={token}
        caseId={id}
        caseLabel={caseLabel}
        defaultLanguage={borrower.preferred_language}
        isOnline={isOnline}
        onQueueOffline={queueAction}
        onSaved={async () => {
          const notesData = await agentApi.getCaseNotes(token, id);
          if (mountedRef.current) setNotes(notesData?.items || []);
        }}
        onPrefillPromise={(promisedDate, noteText) => {
          setPromisePrefill({ date: promisedDate, note: noteText, nonce: Date.now() });
          const el = document.getElementById('promise-heading');
          if (el && typeof el.scrollIntoView === 'function') {
            el.scrollIntoView({ behavior: 'smooth', block: 'start' });
          }
        }}
      />

      <PromiseSection
        token={token}
        caseId={id}
        caseLabel={caseLabel}
        caseStatus={detail.status}
        nextAction={detail.next_action}
        nextActionNote={detail.next_action_note}
        amountDue={detail.amount_due ?? account.overdue_amount}
        promises={promises}
        pendingPromises={pendingPromises}
        isOnline={isOnline}
        onQueueOffline={queueAction}
        onUpdated={loadCase}
        prefill={promisePrefill}
      />

      <DisputeSection
        token={token}
        caseId={id}
        caseStatus={detail.status}
        disputes={disputes}
        isOnline={isOnline}
        onUpdated={loadCase}
      />

      <section className="action-panel" aria-labelledby="payment-heading">
        <h2 id="payment-heading" className="section-heading">{t('caseDetail.collectHeading')}</h2>
        {!isOnline && (
          <div className="notice notice--warning" role="status">
            <span className="notice__icon"><AlertIcon size={16} /></span>
            <span>{t('caseDetail.paymentOfflineNotice')}</span>
          </div>
        )}
        <div className="payment-balance">
          <div>
            <p className="detail-sub">{t('caseDetail.amountDue')}</p>
            <p className="payment-balance__value">
              {formatInr(detail.amount_due ?? account.overdue_amount, lang)}
            </p>
          </div>
          <span
            className={`status-chip ${
              detail.payment_summary === 'PAID'
                ? 'status-chip--success'
                : detail.payment_summary === 'PARTIALLY_PAID'
                  ? 'status-chip--warning'
                  : ''
            }`}
          >
            {detail.payment_summary === 'PAID' && <CheckCircleIcon size={12} />}
            {detail.payment_summary === 'PARTIALLY_PAID' && <ClockIcon size={12} />}
            <span>{formatPaymentSummary(detail.payment_summary)}</span>
          </span>
        </div>

        {Number(detail.amount_paid || 0) > 0 && (
          <p className="detail-sub num">{t('caseDetail.confirmedPaidSoFar', { amount: formatInr(detail.amount_paid, lang) })}</p>
        )}

        <p className="detail-sub">{t('caseDetail.demoPaymentNote')}</p>

        {detail.status !== 'PAID' && detail.status !== 'CLOSED' && !pendingPayment && (
          <form className="form-stack" onSubmit={handleCollectPayment} noValidate>
            <div className="field">
              <label className="field__label" htmlFor="collect-amount">{t('caseDetail.paymentAmountLabel')}</label>
              <input
                id="collect-amount"
                type="number"
                inputMode="decimal"
                step="0.01"
                min="0.01"
                max={Number(detail.amount_due ?? account.overdue_amount)}
                className="field__control num"
                value={payAmount}
                onChange={(e) => {
                  setPayAmount(e.target.value);
                  setPayError('');
                }}
                disabled={savingPayment || !isOnline}
                aria-invalid={Boolean(payError)}
                aria-describedby="collect-amount-helper"
                aria-required="true"
              />
              <span
                id="collect-amount-helper"
                className={`field__helper ${payError ? 'field__helper--error' : ''}`}
                role={payError ? 'alert' : undefined}
              >
                {payError || t('caseDetail.idempotencyHelp')}
              </span>
            </div>

            <button
              type="submit"
              className="btn btn--full"
              disabled={savingPayment || !isOnline}
              aria-busy={savingPayment}
            >
              {savingPayment && <span className="spinner" aria-hidden="true" />}
              <span>{savingPayment ? t('caseDetail.initiatingPayment') : t('caseDetail.collectHeading')}</span>
            </button>
          </form>
        )}

        {pendingPayment && (
          <div className="form-stack">
            <div className="notice notice--warning" role="status">
              <span className="notice__icon"><ClockIcon size={16} /></span>
              <span>
                {t('caseDetail.waitingConfirmBody', {
                  amount: formatInr(pendingPayment.amount, lang),
                  ref: pendingPayment.gateway_reference,
                })}
              </span>
            </div>
            <div className="pay-actions">
              <button
                type="button"
                className="btn btn--full"
                onClick={() => handleDemoGateway('SUCCESS')}
                disabled={triggeringGateway || !isOnline}
                aria-busy={triggeringGateway}
              >
                {triggeringGateway && <span className="spinner" aria-hidden="true" />}
                <span>{t('pay.confirmMock')}</span>
              </button>
              <button
                type="button"
                className="btn btn--secondary btn--full"
                onClick={() => handleDemoGateway('FAILED')}
                disabled={triggeringGateway || !isOnline}
              >
                {t('pay.failMock')}
              </button>
            </div>
          </div>
        )}

        {paymentFeedback && (
          <div
            className={`notice ${
              paymentFeedback.type === 'success'
                ? 'notice--success'
                : paymentFeedback.type === 'warning'
                  ? 'notice--warning'
                  : 'notice--error'
            }`}
            role={paymentFeedback.type === 'error' ? 'alert' : 'status'}
          >
            <span className="notice__icon">
              {paymentFeedback.type === 'success' ? (
                <CheckCircleIcon size={16} />
              ) : paymentFeedback.type === 'warning' ? (
                <ClockIcon size={16} />
              ) : (
                <AlertIcon size={16} />
              )}
            </span>
            <span>{paymentFeedback.text}</span>
          </div>
        )}

        {activeReceipt && <ReceiptBox receipt={activeReceipt} />}

        {casePayments.some((p) => p.receipt_available) && (
          <ul className="payment-history-list" aria-label={t('caseDetail.confirmedPaymentsAria')}>
            {casePayments
              .filter((p) => p.receipt_available)
              .map((payment) => (
                <li key={payment.id} className="payment-row">
                  <div className="contact-item__top">
                    <span className="contact-item__channel num">
                      {formatInr(payment.amount, lang)} ({payment.mode === 'ON_SPOT' ? t('caseDetail.modeOnSpot') : t('caseDetail.modeLink')})
                    </span>
                    <button
                      type="button"
                      className="btn btn--quiet"
                      onClick={() => fetchReceipt(payment.id)}
                      disabled={loadingReceiptId === payment.id}
                    >
                      <ReceiptIcon size={14} />
                      <span>{loadingReceiptId === payment.id ? t('receipt.loadingReceipt') : t('receipt.viewReceipt')}</span>
                    </button>
                  </div>
                  <span className="timeline-item__time num">
                    {t('sync.confirmedAt', { time: formatDateTime(payment.confirmed_at, lang) })}
                  </span>
                </li>
              ))}
          </ul>
        )}
      </section>

      <section className="detail-section" aria-labelledby="contacts-heading">
        <h2 id="contacts-heading" className="section-heading">{t('caseDetail.contactHistoryHeading')}</h2>
        {contactAttempts.length === 0 ? (
          <p className="home-subtitle">{t('caseDetail.noContacts')}</p>
        ) : (
          <ul className="contact-list">
            {contactAttempts.map((attempt) => (
              <li key={attempt.id} className="contact-item">
                <div className="contact-item__top">
                  <span className="contact-item__channel">
                    {formatChannel(attempt.channel)}
                    {attempt.language ? `, ${formatLanguage(attempt.language)}` : ''}
                    {attempt.is_mock ? ` (${t('common.mock')})` : ''}
                  </span>
                  <AttemptStatusChip status={attempt.status} />
                </div>
                <p className="contact-item__reason">{attempt.reason}</p>
                <span className="timeline-item__time num">
                  {formatDateTime(attempt.sent_at, lang)}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="detail-section" aria-labelledby="history-heading">
        <h2 id="history-heading" className="section-heading">{t('caseDetail.scoreHistoryHeading')}</h2>
        <ul className="history-list">
          {detail.score_history.map((entry) => (
            <li key={entry.id} className="history-item">
              <div className="timeline-item__top">
                <span className="timeline-item__title num">
                  {t('caseDetail.scoreEntry', { score: entry.score, band: entry.band })}
                </span>
                <span className="timeline-item__time num">
                  {formatDateTime(entry.created_at, lang)}
                </span>
              </div>
              <p className="timeline-item__detail">{entry.reasons.join('; ')}</p>
            </li>
          ))}
        </ul>
      </section>

      <section className="detail-section" aria-labelledby="timeline-heading">
        <h2 id="timeline-heading" className="section-heading">{t('caseDetail.timelineHeading')}</h2>
        {timeline.length === 0 && pendingForCase.length === 0 ? (
          <p className="home-subtitle">{t('caseDetail.noActivity')}</p>
        ) : (
          <ol className="timeline-list">
            {timeline.map((event) => (
              <li key={event.id} className="timeline-item">
                <div className="timeline-item__top">
                  <span className="timeline-item__title">
                    {EVENT_LABEL_KEYS[event.event_type] ? t(EVENT_LABEL_KEYS[event.event_type]) : event.event_type}: {event.title}
                  </span>
                  <span className="timeline-item__time num">
                    {formatDateTime(event.timestamp, lang)}
                  </span>
                </div>
                <p className="timeline-item__detail">{event.detail}</p>
                {event.meta?.recorded_offline && (
                  <div className="timeline-item__badges">
                    <span className="status-chip">
                      <ClockIcon size={12} />
                      <span>{t('sync.recordedOffline')}</span>
                    </span>
                  </div>
                )}
                {typeof event.latitude === 'number' && typeof event.longitude === 'number' && (
                  <p className="timeline-item__time num">
                    {t('caseDetail.gpsLine', { coords: formatCoords(event.latitude, event.longitude) })}
                  </p>
                )}
              </li>
            ))}
            {pendingForCase.map((item) => (
              <li key={`pending-${item.client_action_id}`} className="timeline-item">
                <div className="timeline-item__top">
                  <span className="timeline-item__title">
                    {EVENT_LABEL_KEYS[item.type] ? t(EVENT_LABEL_KEYS[item.type]) : item.type}: {item.payload?.outcome || t('caseDetail.pendingAction')}
                  </span>
                  <span className="status-chip status-chip--warning">
                    <ClockIcon size={12} />
                    <span>{t('sync.waitingToSync')}</span>
                  </span>
                </div>
                <p className="timeline-item__time num">
                  {t('sync.captured', { time: formatDateTime(item.captured_at, lang) })}
                </p>
              </li>
            ))}
          </ol>
        )}
      </section>

      <section className="detail-section" aria-labelledby="notes-list-heading">
        <h2 id="notes-list-heading" className="section-heading">{t('notes.listHeading')}</h2>
        <BorrowerNotesList
          notes={displayNotes}
          canCreatePromise={
            detail.status !== 'PAID' &&
            detail.status !== 'CLOSED' &&
            detail.status !== 'DISPUTED' &&
            !promises.some((p) => p.status === 'OPEN')
          }
          onPrefillPromise={(promisedDate, noteText) => {
            setPromisePrefill({ date: promisedDate, note: noteText, nonce: Date.now() });
            const el = document.getElementById('promise-heading');
            if (el && typeof el.scrollIntoView === 'function') {
              el.scrollIntoView({ behavior: 'smooth', block: 'start' });
            }
          }}
        />
      </section>
    </>
  );
}
