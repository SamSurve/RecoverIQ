import { useCallback, useEffect, useRef, useState } from 'react';
import { useParams } from 'react-router-dom';
import { publicPayApi } from '../api/client';
import { AlertIcon, CheckCircleIcon, ClockIcon } from '../components/Icons';
import { ReceiptBox } from '../components/ReceiptBox';
import { formatDateTime, formatInr, generateIdempotencyKey } from '../utils/format';

export function PayPage() {
  const { token } = useParams();

  // States: loading | invalid | ready | processing | confirmed | failed
  const [phase, setPhase] = useState('loading');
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
  const [optOutMessage, setOptOutMessage] = useState('');
  const [optOutError, setOptOutError] = useState('');

  const submittingRef = useRef(false);
  const idempotencyKeyRef = useRef(null);
  const pollTimerRef = useRef(null);
  const mountedRef = useRef(true);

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
      setAmountInput(String(Number(data.amount_due)));
      setOptOutError('');
      setOptOutMessage(
        data.do_not_contact
          ? 'You will not receive more reminder messages. Your loan balance is unchanged and you can still pay with this link.'
          : '',
      );
      setPhase('ready');
    } catch (err) {
      if (!mountedRef.current) return;
      setLinkData(null);
      setErrorMessage(err.message || 'Link not valid.');
      setPhase('invalid');
    }
  }, [token, stopPolling]);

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
          setErrorMessage('Payment was declined by the demo gateway. Your case status has not changed.');
          setPhase('failed');
          return;
        }

        pollTimerRef.current = setTimeout(() => {
          pollStatus(paymentId);
        }, 1200);
      } catch (err) {
        if (!mountedRef.current) return;
        stopPolling();
        setErrorMessage(err.message || 'Could not confirm payment status right now. Refresh to check.');
        setPhase('failed');
      }
    },
    [token, stopPolling],
  );

  const handlePayNow = async (event) => {
    event.preventDefault();
    if (submittingRef.current || !linkData) return;

    const numeric = Number(amountInput);
    const maxDue = Number(linkData.amount_due);
    if (!Number.isFinite(numeric) || numeric <= 0) {
      setAmountError('Enter an amount greater than 0.');
      return;
    }
    if (numeric > maxDue) {
      setAmountError(`Enter an amount up to ${formatInr(maxDue)}.`);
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
        setErrorMessage(err.message || 'Could not start the demo payment. Try again.');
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
      setErrorMessage(err.message || 'Could not reach the mock gateway.');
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
    <main className="pay-shell">
      <header className="pay-header">
        <div className="brand-mark">
          <span className="brand-tile" aria-hidden="true">R</span>
          <span>RecoverIQ</span>
        </div>
        <div className="notice notice--warning" role="note">
          <span className="notice__icon"><AlertIcon size={16} /></span>
          <span>Demo payment, no real money</span>
        </div>
      </header>

      {phase === 'loading' && (
        <section className="pay-panel" role="status" aria-label="Loading payment link">
          <div className="skeleton-card" />
          <p className="pay-meta">Checking your payment link…</p>
        </section>
      )}

      {phase === 'invalid' && (
        <section className="pay-panel" aria-labelledby="invalid-title">
          <h1 id="invalid-title" className="detail-title">Link not valid</h1>
          <div className="notice notice--error" role="alert">
            <span className="notice__icon"><AlertIcon size={16} /></span>
            <span>{errorMessage || 'Link not valid.'} This link may have expired or already been used.</span>
          </div>
          <p className="pay-meta">Contact support if you need a fresh payment link.</p>
        </section>
      )}

      {phase === 'ready' && linkData && (
        <section className="pay-panel" aria-labelledby="pay-title">
          <div>
            <h1 id="pay-title" className="detail-title">Hello {linkData.first_name}</h1>
            <p className="pay-meta">Amount due on your account</p>
            <p className="pay-amount">{formatInr(linkData.amount_due)}</p>
          </div>

          <dl className="kv-list">
            {Number(linkData.amount_paid) > 0 && (
              <div className="kv-item">
                <dt>Already paid</dt>
                <dd className="num">{formatInr(linkData.amount_paid)}</dd>
              </div>
            )}
            <div className="kv-item kv-item--wide">
              <dt>Link valid until</dt>
              <dd className="num">{formatDateTime(linkData.expires_at)}</dd>
            </div>
          </dl>

          <form className="form-stack" onSubmit={handlePayNow} noValidate>
            <div className="field">
              <label className="field__label" htmlFor="pay-amount">Payment amount (INR)</label>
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
                className={`field__helper ${amountError ? 'field__helper--error' : ''}`}
                role={amountError ? 'alert' : undefined}
              >
                {amountError || `Pay up to ${formatInr(linkData.amount_due)}. Partial payments keep this link active until paid.`}
              </span>
            </div>

            {errorMessage && (
              <div className="notice notice--error" role="alert">
                <span className="notice__icon"><AlertIcon size={16} /></span>
                <span>{errorMessage}</span>
              </div>
            )}

            <button
              type="submit"
              className="btn btn--full"
              disabled={initiating}
              aria-busy={initiating}
            >
              {initiating && <span className="spinner" aria-hidden="true" />}
              <span>{initiating ? 'Starting demo payment…' : 'Pay now (demo gateway)'}</span>
            </button>
          </form>

          <div className="optout-footer">
            {optOutMessage ? (
              <div className="notice notice--success" role="status">
                <span className="notice__icon"><CheckCircleIcon size={16} /></span>
                <span>{optOutMessage}</span>
              </div>
            ) : (
              <button
                type="button"
                className="optout-link"
                onClick={async () => {
                  if (optingOut || !token) return;
                  setOptingOut(true);
                  setOptOutError('');
                  try {
                    const res = await publicPayApi.optOut(token);
                    if (!mountedRef.current) return;
                    setOptOutMessage(
                      res?.message ||
                        'You will not receive more reminder messages. Your loan balance is unchanged and you can still pay with this link.',
                    );
                    setLinkData((prev) => (prev ? { ...prev, do_not_contact: true } : prev));
                  } catch (err) {
                    if (!mountedRef.current) return;
                    setOptOutError(err?.message || 'Unable to update reminder preference right now.');
                  } finally {
                    if (mountedRef.current) setOptingOut(false);
                  }
                }}
                disabled={optingOut}
              >
                {optingOut ? 'Updating preference…' : 'Stop reminder messages'}
              </button>
            )}
            {optOutError && (
              <div className="notice notice--error" role="alert">
                <span className="notice__icon"><AlertIcon size={16} /></span>
                <span>{optOutError}</span>
              </div>
            )}
          </div>
        </section>
      )}

      {phase === 'processing' && activePayment && (
        <section className="pay-panel" aria-labelledby="processing-title">
          <h1 id="processing-title" className="detail-title">Waiting for confirmation</h1>
          <div className="notice notice--warning" role="status">
            <span className="notice__icon"><ClockIcon size={16} /></span>
            <span>
              Your payment of {formatInr(activePayment.amount)} is initiated and waiting for gateway confirmation.
              Your account is not marked paid yet.
            </span>
          </div>

          <dl className="kv-list">
            <div className="kv-item kv-item--wide">
              <dt>Mock gateway reference</dt>
              <dd className="num">{activePayment.gateway_reference}</dd>
            </div>
          </dl>

          {errorMessage && (
            <div className="notice notice--error" role="alert">
              <span className="notice__icon"><AlertIcon size={16} /></span>
              <span>{errorMessage}</span>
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
              <span>Confirm (MOCK)</span>
            </button>
            <button
              type="button"
              className="btn btn--secondary btn--full"
              onClick={() => handleMockGateway('FAILED')}
              disabled={triggeringGateway}
            >
              Fail (MOCK)
            </button>
          </div>
        </section>
      )}

      {phase === 'confirmed' && confirmedState && (
        <section className="pay-panel" aria-labelledby="confirmed-title">
          <h1 id="confirmed-title" className="detail-title">Payment confirmed</h1>
          <div className="notice notice--success" role="status">
            <span className="notice__icon"><CheckCircleIcon size={16} /></span>
            <span>
              {Number(confirmedState.amount_due) === 0
                ? 'Your account is now marked Paid. Thank you.'
                : `Partial payment confirmed. Remaining balance: ${formatInr(confirmedState.amount_due)}.`}
            </span>
          </div>

          <ReceiptBox receipt={receipt} />

          {Number(confirmedState.amount_due) > 0 && (
            <button type="button" className="btn btn--secondary btn--full" onClick={handleTryAgain}>
              Pay remaining balance
            </button>
          )}
        </section>
      )}

      {phase === 'failed' && (
        <section className="pay-panel" aria-labelledby="failed-title">
          <h1 id="failed-title" className="detail-title">Payment failed</h1>
          <div className="notice notice--error" role="alert">
            <span className="notice__icon"><AlertIcon size={16} /></span>
            <span>{errorMessage || 'Payment failed. Your case status has not changed.'}</span>
          </div>
          <button type="button" className="btn btn--full" onClick={handleTryAgain}>
            Try again
          </button>
        </section>
      )}
    </main>
  );
}
