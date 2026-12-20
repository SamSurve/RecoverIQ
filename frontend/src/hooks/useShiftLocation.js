import { useCallback, useEffect, useRef, useState } from 'react';
import { agentApi } from '../api/client';

export const PING_INTERVAL_MS = 30 * 1000;

function gpsErrorMessage(error) {
  if (!error) return 'Could not read GPS location. Tap Retry to try again.';
  if (error.code === 1) {
    return 'Location permission was denied. Allow location access in your browser settings and tap Retry.';
  }
  if (error.code === 2) {
    return 'GPS location is unavailable right now. Move to an open area and tap Retry.';
  }
  if (error.code === 3) {
    return 'GPS request timed out. Tap Retry to try again.';
  }
  return 'Could not capture your GPS position. Tap Retry to try again.';
}

export function useShiftLocation(token, { isOnline = true } = {}) {
  const [shift, setShift] = useState(null);
  const [loadingShift, setLoadingShift] = useState(true);
  const [toggling, setToggling] = useState(false);
  const [gpsError, setGpsError] = useState('');
  const [shiftError, setShiftError] = useState('');
  const [lastPingAt, setLastPingAt] = useState(null);

  const timerRef = useRef(null);
  const activeRef = useRef(false);
  const tokenRef = useRef(token);
  const onlineRef = useRef(isOnline);

  useEffect(() => {
    tokenRef.current = token;
  }, [token]);

  useEffect(() => {
    onlineRef.current = isOnline;
  }, [isOnline]);

  const stopTimer = useCallback(() => {
    if (timerRef.current !== null) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }
  }, []);

  const sendPing = useCallback(() => {
    if (!activeRef.current || !tokenRef.current || !onlineRef.current) return;
    if (typeof document !== 'undefined' && document.visibilityState === 'hidden') return;
    if (!navigator.geolocation) {
      setGpsError('This browser does not support GPS location sharing.');
      return;
    }

    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        if (!activeRef.current || !tokenRef.current) return;
        setGpsError('');
        try {
          const res = await agentApi.sendLocation(tokenRef.current, {
            latitude: pos.coords.latitude,
            longitude: pos.coords.longitude,
            accuracy_m: Number.isFinite(pos.coords.accuracy) ? pos.coords.accuracy : null,
          });
          if (res?.recorded_at) {
            setLastPingAt(res.recorded_at);
          } else {
            setLastPingAt(new Date().toISOString());
          }
        } catch (err) {
          if (err.status === 409) {
            activeRef.current = false;
            setShift(null);
            stopTimer();
          } else {
            setGpsError(err.message || 'Could not send location update.');
          }
        }
      },
      (geoErr) => {
        if (!activeRef.current) return;
        setGpsError(gpsErrorMessage(geoErr));
      },
      { enableHighAccuracy: true, timeout: 10000, maximumAge: 0 },
    );
  }, [stopTimer]);

  const startSender = useCallback(() => {
    stopTimer();
    if (!activeRef.current || !tokenRef.current) return;
    if (typeof document !== 'undefined' && document.visibilityState === 'hidden') return;
    sendPing();
    timerRef.current = window.setInterval(() => {
      sendPing();
    }, PING_INTERVAL_MS);
  }, [sendPing, stopTimer]);

  useEffect(() => {
    activeRef.current = Boolean(shift?.active);
    if (shift?.active && token && isOnline) {
      startSender();
    } else {
      stopTimer();
    }
    return stopTimer;
  }, [shift, token, isOnline, startSender, stopTimer]);

  // Restore active shift on load; stop sending if token clears.
  useEffect(() => {
    let cancelled = false;
    if (!token) {
      activeRef.current = false;
      setShift(null);
      setLoadingShift(false);
      stopTimer();
      return undefined;
    }
    if (!isOnline) {
      setLoadingShift(false);
      stopTimer();
      return undefined;
    }

    setLoadingShift(true);
    agentApi
      .getActiveShift(token)
      .then((res) => {
        if (cancelled) return;
        setShift(res?.active ? res.shift : null);
      })
      .catch(() => {
        if (!cancelled) setShift(null);
      })
      .finally(() => {
        if (!cancelled) setLoadingShift(false);
      });

    return () => {
      cancelled = true;
    };
  }, [token, isOnline, stopTimer]);

  // Pause pings when page is hidden; resume when visible while shift is active.
  useEffect(() => {
    const onVisibility = () => {
      if (document.visibilityState === 'hidden') {
        stopTimer();
      } else if (activeRef.current && tokenRef.current) {
        startSender();
      }
    };
    const onSessionEnded = () => {
      activeRef.current = false;
      setShift(null);
      stopTimer();
    };
    document.addEventListener('visibilitychange', onVisibility);
    window.addEventListener('recoveriq:session-ended', onSessionEnded);
    return () => {
      document.removeEventListener('visibilitychange', onVisibility);
      window.removeEventListener('recoveriq:session-ended', onSessionEnded);
    };
  }, [startSender, stopTimer]);

  const startShift = async () => {
    if (!token || toggling) return;
    if (!onlineRef.current) {
      setShiftError('Needs a connection to start shift location sharing.');
      return;
    }
    setToggling(true);
    setShiftError('');
    setGpsError('');
    try {
      const started = await agentApi.startShift(token);
      activeRef.current = Boolean(started?.active);
      setShift(started);
    } catch (err) {
      setShiftError(err.message || 'Could not start shift.');
    } finally {
      setToggling(false);
    }
  };

  const endShift = async () => {
    if (!token || toggling) return;
    if (!onlineRef.current) {
      setShiftError('Needs a connection to end your active shift.');
      return;
    }
    setToggling(true);
    setShiftError('');
    stopTimer();
    try {
      await agentApi.endShift(token);
      activeRef.current = false;
      setShift(null);
      setGpsError('');
    } catch (err) {
      setShiftError(err.message || 'Could not end shift.');
    } finally {
      setToggling(false);
    }
  };

  return {
    shift,
    isShiftActive: Boolean(shift?.active),
    loadingShift,
    toggling,
    gpsError,
    shiftError,
    lastPingAt,
    startShift,
    endShift,
    retryPing: sendPing,
  };
}
