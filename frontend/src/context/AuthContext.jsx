import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { authApi, setUnauthorizedHandler } from '../api/client';
import {
  clearAllOfflineData,
  clearCaseCachesOnly,
  clearEncryptedSyncToken,
  ensureOwnerOrClear,
  readDecryptedSyncToken,
  saveEncryptedSyncToken,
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
  const [syncToken, setSyncToken] = useState(null);
  const [user, setUser] = useState(() => readStoredUser());
  const [initializing, setInitializing] = useState(() => Boolean(sessionStorage.getItem(TOKEN_KEY)));
  const [authNotice, setAuthNotice] = useState('');
  const [idleWarning, setIdleWarning] = useState(false);
  const [idleSecondsLeft, setIdleSecondsLeft] = useState(60);

  const lastActiveRef = useRef(Number(sessionStorage.getItem(LAST_ACTIVE_KEY)) || Date.now());
  const lastRefreshRef = useRef(Date.now());
  const tokenRef = useRef(token);
  const syncTokenRef = useRef(null);
  const idleWarningRef = useRef(false);

  useEffect(() => {
    tokenRef.current = token;
  }, [token]);

  useEffect(() => {
    syncTokenRef.current = syncToken;
  }, [syncToken]);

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
    if (wipeOutbox) {
      setSyncToken(null);
      syncTokenRef.current = null;
    }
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

  const clearSyncToken = useCallback(() => {
    setSyncToken(null);
    syncTokenRef.current = null;
    Promise.resolve(clearEncryptedSyncToken()).catch(() => {});
  }, []);

  const logout = useCallback(
    async (notice = '') => {
      const currentToken = tokenRef.current;
      const currentSyncToken = syncTokenRef.current;
      clearSession(notice, { wipeOutbox: true });
      if (currentToken || currentSyncToken) {
        try {
          if (currentToken) {
            await authApi.logout(currentToken, currentSyncToken);
          } else {
            await authApi.logout(currentSyncToken, null);
          }
        } catch (err) {
          if (currentToken && currentSyncToken && err?.status === 401) {
            try {
              await authApi.logout(currentSyncToken, null);
            } catch {
              // Local session and offline storage are already cleared; ignore offline errors.
            }
          }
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
    if (response.sync_token && response.user.role === 'AGENT') {
      setSyncToken(response.sync_token);
      syncTokenRef.current = response.sync_token;
      await saveEncryptedSyncToken(
        response.user.id,
        response.sync_token,
        response.sync_expires_in,
      );
    } else {
      setSyncToken(null);
      syncTokenRef.current = null;
      await clearEncryptedSyncToken().catch(() => {});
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
      const storedUser = readStoredUser();
      const finishIdleLogout = (storedSync) => {
        if (storedSync) {
          syncTokenRef.current = storedSync;
        }
        logout('You were signed out after 15 minutes of inactivity.');
        setInitializing(false);
      };
      if (storedUser?.role === 'AGENT') {
        readDecryptedSyncToken(storedUser.id)
          .catch(() => null)
          .then((storedSync) => {
            if (!cancelled) finishIdleLogout(storedSync);
          });
        return () => {
          cancelled = true;
        };
      }
      finishIdleLogout(null);
      return undefined;
    }

    authApi
      .me(savedToken)
      .then(async (profile) => {
        if (cancelled) return;
        sessionStorage.setItem(USER_KEY, JSON.stringify(profile));
        setUser(profile);
        if (profile?.role === 'AGENT') {
          const restoredSync = await readDecryptedSyncToken(profile.id).catch(() => null);
          if (!cancelled && restoredSync) {
            setSyncToken(restoredSync);
            syncTokenRef.current = restoredSync;
          }
        }
        setInitializing(false);
      })
      .catch(async (err) => {
        if (cancelled) return;
        // Network error (offline reload): preserve session & restore encrypted sync token so outbox syncs on reconnect.
        if (err?.status === 0 || (typeof navigator !== 'undefined' && navigator.onLine === false)) {
          const storedUser = readStoredUser();
          if (storedUser?.role === 'AGENT') {
            const restoredSync = await readDecryptedSyncToken(storedUser.id).catch(() => null);
            if (!cancelled && restoredSync) {
              setSyncToken(restoredSync);
              syncTokenRef.current = restoredSync;
            }
          }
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
      syncToken,
      clearSyncToken,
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
      syncToken,
      clearSyncToken,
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
