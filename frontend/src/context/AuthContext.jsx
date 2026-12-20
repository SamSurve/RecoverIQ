import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { authApi, setUnauthorizedHandler } from '../api/client';
import {
  clearAllOfflineData,
  clearCaseCachesOnly,
  ensureOwnerOrClear,
} from '../offline/idb';

const TOKEN_KEY = 'recoveriq.token';
const USER_KEY = 'recoveriq.user';
const LAST_ACTIVE_KEY = 'recoveriq.lastActive';

export const IDLE_TIMEOUT_MS = 15 * 60 * 1000;
export const IDLE_WARNING_MS = 1 * 60 * 1000;
const REFRESH_INTERVAL_MS = 10 * 60 * 1000;
const CHECK_INTERVAL_MS = 10 * 1000;

export const AuthContext = createContext(null);

function readStoredUser() {
  try {
    const raw = sessionStorage.getItem(USER_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function clearStorage() {
  sessionStorage.removeItem(TOKEN_KEY);
  sessionStorage.removeItem(USER_KEY);
  sessionStorage.removeItem(LAST_ACTIVE_KEY);
}

export function AuthProvider({ children }) {
  const [token, setToken] = useState(() => sessionStorage.getItem(TOKEN_KEY));
  const [user, setUser] = useState(() => readStoredUser());
  const [initializing, setInitializing] = useState(() => Boolean(sessionStorage.getItem(TOKEN_KEY)));
  const [authNotice, setAuthNotice] = useState('');
  const [idleWarning, setIdleWarning] = useState(false);
  const [idleSecondsLeft, setIdleSecondsLeft] = useState(60);

  const lastActiveRef = useRef(Number(sessionStorage.getItem(LAST_ACTIVE_KEY)) || Date.now());
  const lastRefreshRef = useRef(Date.now());
  const tokenRef = useRef(token);
  const idleWarningRef = useRef(false);

  useEffect(() => {
    tokenRef.current = token;
  }, [token]);

  useEffect(() => {
    idleWarningRef.current = idleWarning;
  }, [idleWarning]);

  const clearSession = useCallback((notice = '', { wipeOutbox = true } = {}) => {
    clearStorage();
    setToken(null);
    setUser(null);
    setIdleWarning(false);
    setIdleSecondsLeft(60);
    setAuthNotice(notice);
    const cleanup = wipeOutbox ? clearAllOfflineData() : clearCaseCachesOnly();
    Promise.resolve(cleanup).catch(() => {});
    if (typeof window !== 'undefined') {
      window.dispatchEvent(
        new CustomEvent('recoveriq:session-ended', { detail: { wipeOutbox } }),
      );
    }
  }, []);

  const expireSessionPreserveOutbox = useCallback(
    (notice = 'Your session has expired. Sign in again to sync pending actions.') => {
      clearSession(notice, { wipeOutbox: false });
    },
    [clearSession],
  );

  const logout = useCallback(
    async (notice = '') => {
      const currentToken = tokenRef.current;
      clearSession(notice, { wipeOutbox: true });
      if (currentToken) {
        try {
          await authApi.logout(currentToken);
        } catch {
          // Local session and offline storage are already cleared; ignore offline logout errors.
        }
      }
    },
    [clearSession],
  );

  const login = useCallback(async (username, password) => {
    const response = await authApi.login(username, password);
    try {
      await ensureOwnerOrClear(response.user.id);
    } catch {
      // Non-fatal if browser blocks IndexedDB.
    }
    const now = Date.now();
    sessionStorage.setItem(TOKEN_KEY, response.access_token);
    sessionStorage.setItem(USER_KEY, JSON.stringify(response.user));
    sessionStorage.setItem(LAST_ACTIVE_KEY, String(now));
    lastActiveRef.current = now;
    lastRefreshRef.current = now;
    setToken(response.access_token);
    setUser(response.user);
    setAuthNotice('');
    return response.user;
  }, []);

  useEffect(() => {
    setUnauthorizedHandler((msg) => clearSession(msg, { wipeOutbox: false }));
    return () => setUnauthorizedHandler(null);
  }, [clearSession]);

  // Verify any persisted sessionStorage token once on app load (keep session when offline).
  useEffect(() => {
    let cancelled = false;
    const savedToken = sessionStorage.getItem(TOKEN_KEY);
    if (!savedToken) {
      setInitializing(false);
      return undefined;
    }

    const savedLastActive = Number(sessionStorage.getItem(LAST_ACTIVE_KEY)) || 0;
    if (savedLastActive && Date.now() - savedLastActive >= IDLE_TIMEOUT_MS) {
      logout('You were signed out after 15 minutes of inactivity.');
      setInitializing(false);
      return undefined;
    }

    authApi
      .me(savedToken)
      .then((profile) => {
        if (cancelled) return;
        sessionStorage.setItem(USER_KEY, JSON.stringify(profile));
        setUser(profile);
        setInitializing(false);
      })
      .catch((err) => {
        if (cancelled) return;
        // Network error (offline reload): preserve session so cached worklist & outbox stay usable.
        if (err?.status === 0 || (typeof navigator !== 'undefined' && navigator.onLine === false)) {
          setInitializing(false);
          return;
        }
        clearSession('Your session has expired. Please sign in again.', { wipeOutbox: false });
        setInitializing(false);
      });

    return () => {
      cancelled = true;
    };
  }, [clearSession, logout]);

  const staySignedIn = useCallback(async () => {
    const now = Date.now();
    lastActiveRef.current = now;
    sessionStorage.setItem(LAST_ACTIVE_KEY, String(now));
    setIdleWarning(false);
    setIdleSecondsLeft(60);
    const activeToken = tokenRef.current;
    if (!activeToken) return;
    if (typeof navigator !== 'undefined' && navigator.onLine === false) return;
    try {
      const refreshed = await authApi.refresh(activeToken);
      sessionStorage.setItem(TOKEN_KEY, refreshed.access_token);
      lastRefreshRef.current = now;
      setToken(refreshed.access_token);
    } catch (err) {
      if (err?.status === 0) return;
      clearSession('Your session has expired. Please sign in again.', { wipeOutbox: false });
    }
  }, [clearSession]);

  // Track user activity, refresh active tokens, show 1-min warning, and logout after 15 min idle.
  useEffect(() => {
    if (!token) return undefined;

    const markActive = () => {
      if (idleWarningRef.current) return;
      const now = Date.now();
      lastActiveRef.current = now;
      sessionStorage.setItem(LAST_ACTIVE_KEY, String(now));
    };

    const events = ['pointerdown', 'keydown', 'scroll', 'touchstart', 'click'];
    events.forEach((evt) => window.addEventListener(evt, markActive, { passive: true }));

    const timer = window.setInterval(async () => {
      const now = Date.now();
      const idleFor = now - lastActiveRef.current;
      if (idleFor >= IDLE_TIMEOUT_MS) {
        await logout('You were signed out after 15 minutes of inactivity.');
        return;
      }

      if (idleFor >= IDLE_TIMEOUT_MS - IDLE_WARNING_MS) {
        setIdleWarning(true);
        setIdleSecondsLeft(Math.max(1, Math.ceil((IDLE_TIMEOUT_MS - idleFor) / 1000)));
      } else if (idleWarningRef.current) {
        setIdleWarning(false);
      }

      if (now - lastRefreshRef.current >= REFRESH_INTERVAL_MS && idleFor < REFRESH_INTERVAL_MS) {
        const activeToken = tokenRef.current;
        if (!activeToken) return;
        if (typeof navigator !== 'undefined' && navigator.onLine === false) return;
        try {
          const refreshed = await authApi.refresh(activeToken);
          sessionStorage.setItem(TOKEN_KEY, refreshed.access_token);
          lastRefreshRef.current = now;
          setToken(refreshed.access_token);
        } catch (err) {
          if (err?.status === 0) return;
          clearSession('Your session has expired. Please sign in again.', { wipeOutbox: false });
        }
      }
    }, CHECK_INTERVAL_MS);

    return () => {
      events.forEach((evt) => window.removeEventListener(evt, markActive));
      window.clearInterval(timer);
    };
  }, [token, logout, clearSession]);

  // Tick second-by-second countdown while the 1-minute idle warning is displayed.
  useEffect(() => {
    if (!idleWarning || !token) return undefined;
    const ticker = window.setInterval(() => {
      const idleFor = Date.now() - lastActiveRef.current;
      const remaining = Math.ceil((IDLE_TIMEOUT_MS - idleFor) / 1000);
      if (remaining <= 0) {
        logout('You were signed out after 15 minutes of inactivity.');
      } else {
        setIdleSecondsLeft(remaining);
      }
    }, 1000);
    return () => window.clearInterval(ticker);
  }, [idleWarning, token, logout]);

  const value = useMemo(
    () => ({
      token,
      user,
      initializing,
      authNotice,
      idleWarning,
      idleSecondsLeft,
      staySignedIn,
      clearAuthNotice: () => setAuthNotice(''),
      login,
      logout,
      expireSessionPreserveOutbox,
      isAuthenticated: Boolean(token && user),
    }),
    [
      token,
      user,
      initializing,
      authNotice,
      idleWarning,
      idleSecondsLeft,
      staySignedIn,
      login,
      logout,
      expireSessionPreserveOutbox,
    ],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used inside AuthProvider.');
  }
  return ctx;
}
