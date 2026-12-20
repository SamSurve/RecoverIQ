import { useCallback, useEffect, useRef, useState } from 'react';
import { useParams } from 'react-router-dom';
import { publicPayApi } from '../api/client';
import { AlertIcon, CheckCircleIcon, ClockIcon } from '../components/Icons';
import { ReceiptBox } from '../components/ReceiptBox';
import {
  PAY_LANGUAGE_OPTIONS,
  PAY_STRINGS,
  resolvePayLanguage,
} from '../data/payTranslations';
import { formatDateTime, formatInr, generateIdempotencyKey } from '../utils/format';

export function PayPage() {
  const { token } = useParams();

  // States: loading | invalid | ready | processing | confirmed | failed
  const [phase, setPhase] = useState('loading');
  const [lang, setLang] = useState('en');
  const [userPickedLang, setUserPickedLang] = useState(false);
  const [linkData, setLinkData] = useState(null);
  const [amountInput, setAmountInput] = useState('');
  const [amountError, setAmountError] = useState('');
  const [errorMessage, setErrorMessage] = useState('');

  const [initiating, setInitiating] = useState(false);
  const [triggeringGateway, setTriggeringGateway] = useState(false);
  const [activePayment, setActivePayment] = useState(null);
  const [confirmedState, setConfirmedState] = useState(null);
  const [receipt, setReceipt] = useState(null);
  const [optingOut, setOptingOut] = useState(false);
  const [optedOutDone, setOptedOutDone] = useState(false);
  const [optOutServerMessage, setOptOutServerMessage] = useState('');
  const [optOutError, setOptOutError] = useState('');

  const submittingRef = useRef(false);
  const idempotencyKeyRef = useRef(null);
  const pollTimerRef = useRef(null);
  const mountedRef = useRef(true);

  const t = PAY_STRINGS[lang] || PAY_STRINGS.en;

  const stopPolling = useCallback(() => {
    if (pollTimerRef.current) {
      clearTimeout(pollTimerRef.current);
      pollTimerRef.current = null;
    }
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      stopPolling();
    };
  }, [stopPolling]);

  const loadLink = useCallback(async () => {
    stopPolling();
    if (!token) {
      setPhase('invalid');
      setErrorMessage('Link not valid.');
      return;
    }
    setPhase('loading');
    setErrorMessage('');
    setAmountError('');
    try {
      const data = await publicPayApi.getLink(token);
      if (!mountedRef.current) return;
      setLinkData(data);
      if (!userPickedLang && data?.preferred_language) {
        setLang(resolvePayLanguage(data.preferred_language));
      }
      setAmountInput(String(Number(data.amount_due)));
      setOptOutError('');
      setOptedOutDone(Boolean(data.do_not_contact));
      setOptOutServerMessage('');
      setPhase('ready');
    } catch (err) {
      if (!mountedRef.current) return;
      setLinkData(null);
      setErrorMessage(err.message || 'Link not valid.');
      setPhase('invalid');
    }
  }, [token, stopPolling, userPickedLang]);

  useEffect(() => {
    loadLink();
  }, [loadLink]);

  const pollStatus = useCallback(
    async (paymentId) => {
      if (!mountedRef.current || !token) return;
      try {
        const snapshot = await publicPayApi.getPaymentStatus(token, paymentId);
        if (!mountedRef.current) return;

        if (snapshot.status === 'CONFIRMED') {
          stopPolling();
          setConfirmedState(snapshot);
          try {
            const receiptData = await publicPayApi.getReceipt(token);
            if (mountedRef.current) setReceipt(receiptData);
          } catch {
            // Receipt fetch failure should not hide the confirmed status from the server.
          }
          if (mountedRef.current) setPhase('confirmed');
          return;
        }

        if (snapshot.status === 'FAILED') {
          stopPolling();
          setErrorMessage(t.failedBody);
          setPhase('failed');
          return;
        }

        pollTimerRef.current = setTimeout(() => {
          pollStatus(paymentId);
        }, 1200);
      } catch (err) {
        if (!mountedRef.current) return;
        stopPolling();
        setErrorMessage(err.message || t.statusError);
        setPhase('failed');
      }
    },
    [token, stopPolling, t.failedBody, t.statusError],
  );

  const handlePayNow = async (event) => {
    event.preventDefault();
    if (submittingRef.current || !linkData) return;

    const numeric = Number(amountInput);
    const maxDue = Number(linkData.amount_due);
    if (!Number.isFinite(numeric) || numeric <= 0) {
      setAmountError(t.amountInvalidPositive);
      return;
    }
    if (numeric > maxDue) {
      setAmountError(t.amountInvalidMax(formatInr(maxDue)));
      return;
    }

    setAmountError('');
    setErrorMessage('');
    submittingRef.current = true;
    setInitiating(true);
    if (!idempotencyKeyRef.current) {
      idempotencyKeyRef.current = generateIdempotencyKey('link');
    }

    try {
      const initiated = await publicPayApi.initiatePayment(
        token,
        numeric.toFixed(2),
        idempotencyKeyRef.current,
      );
      if (!mountedRef.current) return;
      setActivePayment(initiated);
      setPhase('processing');
      pollStatus(initiated.payment_id);
    } catch (err) {
      if (!mountedRef.current) return;
      if (err.status === 404) {
        setErrorMessage(err.message || 'Link not valid.');
        setPhase('invalid');
      } else {
        setErrorMessage(err.message || t.startError);
      }
    } finally {
      submittingRef.current = false;
      if (mountedRef.current) setInitiating(false);
    }
  };

  const handleMockGateway = async (outcome) => {
    if (!activePayment || triggeringGateway) return;
    setTriggeringGateway(true);
    setErrorMessage('');
    try {
      await publicPayApi.mockGatewayPay(activePayment.gateway_reference, outcome);
      if (mountedRef.current) {
        await pollStatus(activePayment.payment_id);
      }
    } catch (err) {
      if (!mountedRef.current) return;
      setErrorMessage(err.message || t.gatewayError);
    } finally {
      if (mountedRef.current) setTriggeringGateway(false);
    }
  };

  const handleTryAgain = () => {
    stopPolling();
    idempotencyKeyRef.current = null;
    setActivePayment(null);
    setConfirmedState(null);
    setReceipt(null);
    setErrorMessage('');
    loadLink();
  };

  return (
    <main className="pay-shell" lang={lang}>
      <header className="pay-header">
        <div className="brand-mark">
          <span className="brand-tile" aria-hidden="true">R</span>
          <span>RecoverIQ</span>
        </div>

        <div className="pay-lang-switch" role="group" aria-label={t.languageLabel}>
          {PAY_LANGUAGE_OPTIONS.map((opt) => (
            <button
              key={opt.value}
              type="button"
              className="pay-lang-btn"
              lang={opt.value}
              aria-pressed={lang === opt.value}
              onClick={() => {
                setUserPickedLang(true);
                setLang(opt.value);
              }}
            >
              {opt.label}
            </button>
          ))}
        </div>

        <div className="notice notice--warning" role="note">
          <span className="notice__icon"><AlertIcon size={16} /></span>
          <span className="pay-lang-text">{t.demoLabel}</span>
        </div>
      </header>

      {phase === 'loading' && (
        <section className="pay-panel" role="status" aria-label={t.loading}>
          <div className="skeleton-card" />
          <p className="pay-meta pay-lang-text">{t.loading}</p>
        </section>
      )}

      {phase === 'invalid' && (
        <section className="pay-panel" aria-labelledby="invalid-title">
          <h1 id="invalid-title" className="detail-title pay-lang-text">{t.invalidTitle}</h1>
          <div className="notice notice--error" role="alert">
            <span className="notice__icon"><AlertIcon size={16} /></span>
            <span className="pay-lang-text">
              {errorMessage || 'Link not valid.'} {t.invalidBody}
            </span>
          </div>
          <p className="pay-meta pay-lang-text">{t.invalidHint}</p>
        </section>
      )}

      {phase === 'ready' && linkData && (
        <section className="pay-panel" aria-labelledby="pay-title">
          <div>
            <h1 id="pay-title" className="detail-title pay-lang-text">
              {t.hello(linkData.first_name)}
            </h1>
            <p className="pay-meta pay-lang-text">{t.amountDueSubtitle}</p>
            <p className="pay-amount">{formatInr(linkData.amount_due)}</p>
          </div>

          <dl className="kv-list">
            {Number(linkData.amount_paid) > 0 && (
              <div className="kv-item">
                <dt className="pay-lang-text">{t.alreadyPaid}</dt>
                <dd className="num">{formatInr(linkData.amount_paid)}</dd>
              </div>
            )}
            <div className="kv-item kv-item--wide">
              <dt className="pay-lang-text">{t.validUntil}</dt>
              <dd className="num">{formatDateTime(linkData.expires_at)}</dd>
            </div>
          </dl>

          <form className="form-stack" onSubmit={handlePayNow} noValidate>
            <div className="field">
              <label className="field__label pay-lang-text" htmlFor="pay-amount">
                {t.paymentAmountLabel}
              </label>
              <input
                id="pay-amount"
                type="number"
                inputMode="decimal"
                step="0.01"
                min="0.01"
                max={Number(linkData.amount_due)}
                className="field__control num"
                value={amountInput}
                onChange={(e) => {
                  setAmountInput(e.target.value);
                  setAmountError('');
                }}
                disabled={initiating}
                aria-invalid={Boolean(amountError)}
                aria-describedby="pay-amount-helper"
                aria-required="true"
              />
              <span
                id="pay-amount-helper"
                className={`field__helper pay-lang-text ${amountError ? 'field__helper--error' : ''}`}
                role={amountError ? 'alert' : undefined}
              >
                {amountError || t.amountHelper(formatInr(linkData.amount_due))}
              </span>
            </div>

            {errorMessage && (
              <div className="notice notice--error" role="alert">
                <span className="notice__icon"><AlertIcon size={16} /></span>
                <span className="pay-lang-text">{errorMessage}</span>
              </div>
            )}

            <button
              type="submit"
              className="btn btn--full"
              disabled={initiating}
              aria-busy={initiating}
            >
              {initiating && <span className="spinner" aria-hidden="true" />}
              <span className="pay-lang-text">{initiating ? t.payButtonBusy : t.payButton}</span>
            </button>
          </form>

          <div className="optout-footer">
            {optedOutDone ? (
              <div className="notice notice--success" role="status">
                <span className="notice__icon"><CheckCircleIcon size={16} /></span>
                <span className="pay-lang-text">
                  {lang === 'en' && optOutServerMessage ? optOutServerMessage : t.optOutConfirmed}
                </span>
              </div>
            ) : (
              <button
                type="button"
                className="optout-link pay-lang-text"
                onClick={async () => {
                  if (optingOut || !token) return;
                  setOptingOut(true);
                  setOptOutError('');
                  try {
                    const res = await publicPayApi.optOut(token);
                    if (!mountedRef.current) return;
                    setOptedOutDone(true);
                    setOptOutServerMessage(res?.message || '');
                    setLinkData((prev) => (prev ? { ...prev, do_not_contact: true } : prev));
                  } catch (err) {
                    if (!mountedRef.current) return;
                    setOptOutError(err?.message || t.optOutError);
                  } finally {
                    if (mountedRef.current) setOptingOut(false);
                  }
                }}
                disabled={optingOut}
              >
                {optingOut ? t.stopRemindersBusy : t.stopReminders}
              </button>
            )}
            {optOutError && (
              <div className="notice notice--error" role="alert">
                <span className="notice__icon"><AlertIcon size={16} /></span>
                <span className="pay-lang-text">{optOutError}</span>
              </div>
            )}
          </div>
        </section>
      )}

      {phase === 'processing' && activePayment && (
        <section className="pay-panel" aria-labelledby="processing-title">
          <h1 id="processing-title" className="detail-title pay-lang-text">{t.processingTitle}</h1>
          <div className="notice notice--warning" role="status">
            <span className="notice__icon"><ClockIcon size={16} /></span>
            <span className="pay-lang-text">{t.processingBody(formatInr(activePayment.amount))}</span>
          </div>

          <dl className="kv-list">
            <div className="kv-item kv-item--wide">
              <dt className="pay-lang-text">{t.gatewayRefLabel}</dt>
              <dd className="num">{activePayment.gateway_reference}</dd>
            </div>
          </dl>

          {errorMessage && (
            <div className="notice notice--error" role="alert">
              <span className="notice__icon"><AlertIcon size={16} /></span>
              <span className="pay-lang-text">{errorMessage}</span>
            </div>
          )}

          <div className="pay-actions">
            <button
              type="button"
              className="btn btn--full"
              onClick={() => handleMockGateway('SUCCESS')}
              disabled={triggeringGateway}
              aria-busy={triggeringGateway}
            >
              {triggeringGateway && <span className="spinner" aria-hidden="true" />}
              <span>{t.confirmMock}</span>
            </button>
            <button
              type="button"
              className="btn btn--secondary btn--full"
              onClick={() => handleMockGateway('FAILED')}
              disabled={triggeringGateway}
            >
              {t.failMock}
            </button>
          </div>
        </section>
      )}

      {phase === 'confirmed' && confirmedState && (
        <section className="pay-panel" aria-labelledby="confirmed-title">
          <h1 id="confirmed-title" className="detail-title pay-lang-text">{t.confirmedTitle}</h1>
          <div className="notice notice--success" role="status">
            <span className="notice__icon"><CheckCircleIcon size={16} /></span>
            <span className="pay-lang-text">
              {Number(confirmedState.amount_due) === 0
                ? t.confirmedFull
                : t.confirmedPartial(formatInr(confirmedState.amount_due))}
            </span>
          </div>

          <ReceiptBox receipt={receipt} />

          {Number(confirmedState.amount_due) > 0 && (
            <button type="button" className="btn btn--secondary btn--full" onClick={handleTryAgain}>
              <span className="pay-lang-text">{t.payRemaining}</span>
            </button>
          )}
        </section>
      )}

      {phase === 'failed' && (
        <section className="pay-panel" aria-labelledby="failed-title">
          <h1 id="failed-title" className="detail-title pay-lang-text">{t.failedTitle}</h1>
          <div className="notice notice--error" role="alert">
            <span className="notice__icon"><AlertIcon size={16} /></span>
            <span className="pay-lang-text">{errorMessage || t.failedBody}</span>
          </div>
          <button type="button" className="btn btn--full" onClick={handleTryAgain}>
            <span className="pay-lang-text">{t.tryAgain}</span>
          </button>
        </section>
      )}
    </main>
  );
}
