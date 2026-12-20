import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react';
import { agentApi } from '../api/client';
import {
  addOutboxItem,
  clearSyncLog,
  isIndexedDbAvailable,
  listOutboxItems,
  listSyncLog,
  removeOutboxItem,
  removeSyncLogEntry,
} from '../offline/idb';
import { generateClientActionId } from '../offline/privacy';
import { BACKOFF_DELAYS_MS, syncPendingBatch } from '../offline/syncEngine';
import { useAuth } from './AuthContext';

export const OfflineContext = createContext(null);

function readInitialOnline() {
  if (typeof navigator === 'undefined') return true;
  return navigator.onLine !== false;
}

export function OfflineProvider({ children }) {
  const { token, syncToken, clearSyncToken, user, isAuthenticated, expireSessionPreserveOutbox } = useAuth();
  const isAgent = Boolean(isAuthenticated && user?.role === 'AGENT');

  const [isOnline, setIsOnline] = useState(readInitialOnline);
  const [outboxItems, setOutboxItems] = useState([]);
  const [syncedItems, setSyncedItems] = useState([]);
  const [isSyncing, setIsSyncing] = useState(false);
  const [lastSyncedAt, setLastSyncedAt] = useState(null);
  const [lastSyncMessage, setLastSyncMessage] = useState('');
  const [lastSyncTone, setLastSyncTone] = useState('warning');
  const [storageError, setStorageError] = useState('');
  const [syncVersion, setSyncVersion] = useState(0);

  const syncInFlightRef = useRef(false);
  const retryTimerRef = useRef(null);
  const tokenRef = useRef(token);
  const syncTokenRef = useRef(syncToken);
  const userRef = useRef(user);
  const onlineRef = useRef(isOnline);

  useEffect(() => {
    tokenRef.current = token;
    syncTokenRef.current = syncToken;
    userRef.current = user;
  }, [token, syncToken, user]);

  useEffect(() => {
    onlineRef.current = isOnline;
  }, [isOnline]);

  const clearRetryTimer = useCallback(() => {
    if (retryTimerRef.current !== null) {
      window.clearTimeout(retryTimerRef.current);
      retryTimerRef.current = null;
    }
  }, []);

  const refreshState = useCallback(async () => {
    const activeUser = userRef.current;
    if (!activeUser || activeUser.role !== 'AGENT') {
      setOutboxItems([]);
      setSyncedItems([]);
      return { outbox: [], synced: [] };
    }
    if (!isIndexedDbAvailable()) {
      return { outbox: [], synced: [] };
    }
    try {
      const [outbox, synced] = await Promise.all([
        listOutboxItems(activeUser.id),
        listSyncLog(activeUser.id),
      ]);
      setOutboxItems(outbox);
      setSyncedItems(synced);
      setStorageError('');
      return { outbox, synced };
    } catch (err) {
      setStorageError(err?.message || 'Offline storage is unavailable in this browser.');
      return { outbox: [], synced: [] };
    }
  }, []);

  const syncNow = useCallback(
    async ({ manual = false } = {}) => {
      const activeToken = syncTokenRef.current || tokenRef.current;
      const activeUser = userRef.current;
      if (!activeToken || !activeUser || activeUser.role !== 'AGENT') return null;
      if (!onlineRef.current) {
        if (manual) {
          setLastSyncTone('warning');
          setLastSyncMessage('Needs a connection to sync waiting actions.');
        }
        return null;
      }
      if (syncInFlightRef.current) return null;

      clearRetryTimer();
      syncInFlightRef.current = true;
      setIsSyncing(true);
      if (manual) setLastSyncMessage('');

      try {
        const result = await syncPendingBatch({
          token: activeToken,
          ownerUserId: activeUser.id,
          apiSyncBatch: (tok, actions) => agentApi.syncBatch(tok, actions),
          onUnauthorized: () => {
            if (typeof clearSyncToken === 'function') {
              clearSyncToken();
            }
            if (typeof expireSessionPreserveOutbox === 'function') {
              expireSessionPreserveOutbox(
                'Your session expired. Sign in again to sync pending actions.',
              );
            }
          },
        });

        const { outbox: refreshedOutbox } = await refreshState();
        const totalRejectedNow = refreshedOutbox.filter(
          (item) => item.status === 'REJECTED',
        ).length;

        if (result.applied > 0 || result.duplicateIgnored > 0) {
          setLastSyncedAt(new Date().toISOString());
          setSyncVersion((v) => v + 1);
        }

        if (result.networkFailed && result.nextRetryMs && onlineRef.current) {
          setLastSyncTone('warning');
          setLastSyncMessage('Connection interrupted. Retrying automatically.');
          retryTimerRef.current = window.setTimeout(() => {
            syncNow({ manual: false });
          }, result.nextRetryMs);
        } else if (result.rejected > 0) {
          setLastSyncTone('error');
          setLastSyncMessage(
            `${result.rejected} ${result.rejected === 1 ? 'action was' : 'actions were'} rejected. Review in Sync.`,
          );
        } else if (result.applied > 0 || result.duplicateIgnored > 0) {
          const totalConfirmed = result.applied + result.duplicateIgnored;
          setLastSyncTone('success');
          setLastSyncMessage(
            `Synced ${totalConfirmed} ${totalConfirmed === 1 ? 'action' : 'actions'}.`,
          );
        } else if (manual && result.remainingPending === 0) {
          if (totalRejectedNow > 0) {
            setLastSyncTone('warning');
            setLastSyncMessage('Nothing pending to sync. Review rejected actions below.');
          } else {
            setLastSyncTone('success');
            setLastSyncMessage('Everything is up to date.');
          }
        }
        return result;
      } finally {
        syncInFlightRef.current = false;
        setIsSyncing(false);
      }
    },
    [clearRetryTimer, clearSyncToken, expireSessionPreserveOutbox, refreshState],
  );

  // Track browser online/offline transitions and trigger sync automatically on reconnect.
  useEffect(() => {
    const handleOnline = () => {
      onlineRef.current = true;
      setIsOnline(true);
      setLastSyncMessage('');
      if (userRef.current?.role === 'AGENT' && (syncTokenRef.current || tokenRef.current)) {
        syncNow({ manual: false });
      }
    };
    const handleOffline = () => {
      onlineRef.current = false;
      setIsOnline(false);
      clearRetryTimer();
    };
    const handleSessionEnded = () => {
      clearRetryTimer();
      setOutboxItems([]);
      setSyncedItems([]);
      setLastSyncedAt(null);
      setLastSyncMessage('');
    };

    window.addEventListener('online', handleOnline);
    window.addEventListener('offline', handleOffline);
    window.addEventListener('recoveriq:session-ended', handleSessionEnded);
    return () => {
      window.removeEventListener('online', handleOnline);
      window.removeEventListener('offline', handleOffline);
      window.removeEventListener('recoveriq:session-ended', handleSessionEnded);
      clearRetryTimer();
    };
  }, [clearRetryTimer, syncNow]);

  // Load agent outbox/history when authenticated; auto-sync pending items if online.
  useEffect(() => {
    if (!isAgent) {
      clearRetryTimer();
      setOutboxItems([]);
      setSyncedItems([]);
      return;
    }
    refreshState().then(({ outbox }) => {
      const hasPending = outbox.some(
        (item) => item.status === 'PENDING' || item.status === 'SYNCING',
      );
      if (hasPending && onlineRef.current) {
        syncNow({ manual: false });
      }
    });
  }, [isAgent, user?.id, refreshState, syncNow, clearRetryTimer]);

  const queueAction = useCallback(
    async ({ type, caseId, caseLabel, payload, capturedAt, clientActionId }) => {
      const activeUser = userRef.current;
      if (!activeUser || activeUser.role !== 'AGENT') {
        throw new Error('Offline actions are available only for field agents.');
      }
      const item = await addOutboxItem({
        client_action_id: clientActionId || generateClientActionId(),
        owner_user_id: activeUser.id,
        type,
        case_id: Number(caseId),
        case_label: caseLabel || `CASE-${String(caseId).padStart(4, '0')}`,
        payload,
        captured_at: capturedAt || new Date().toISOString(),
        status: 'PENDING',
        attempts: 0,
      });
      await refreshState();
      // If browser still reports online (e.g. brief server outage on submit), schedule automatic retry.
      if (onlineRef.current && !syncInFlightRef.current && retryTimerRef.current === null) {
        retryTimerRef.current = window.setTimeout(() => {
          retryTimerRef.current = null;
          syncNow({ manual: false });
        }, BACKOFF_DELAYS_MS[0]);
      }
      return item;
    },
    [refreshState, syncNow],
  );

  const dismissRejected = useCallback(
    async (clientActionId) => {
      await removeOutboxItem(clientActionId);
      await refreshState();
    },
    [refreshState],
  );

  const dismissSynced = useCallback(
    async (clientActionId) => {
      await removeSyncLogEntry(clientActionId);
      await refreshState();
    },
    [refreshState],
  );

  const clearSynced = useCallback(async () => {
    if (!userRef.current) return;
    await clearSyncLog(userRef.current.id);
    await refreshState();
  }, [refreshState]);

  const pendingItems = useMemo(
    () => outboxItems.filter((item) => item.status === 'PENDING' || item.status === 'SYNCING'),
    [outboxItems],
  );
  const rejectedItems = useMemo(
    () => outboxItems.filter((item) => item.status === 'REJECTED'),
    [outboxItems],
  );

  const syncStatus = !isOnline ? 'OFFLINE' : isSyncing ? 'SYNCING' : 'ONLINE';

  const value = useMemo(
    () => ({
      isOnline,
      isSyncing,
      syncStatus,
      outboxItems,
      pendingItems,
      rejectedItems,
      syncedItems,
      pendingCount: pendingItems.length,
      rejectedCount: rejectedItems.length,
      syncedCount: syncedItems.length,
      hasUnsyncedItems: pendingItems.length > 0 || rejectedItems.length > 0,
      lastSyncedAt,
      lastSyncMessage,
      lastSyncTone,
      storageError,
      syncVersion,
      syncNow,
      queueAction,
      dismissRejected,
      dismissSynced,
      clearSynced,
      refreshState,
    }),
    [
      isOnline,
      isSyncing,
      syncStatus,
      outboxItems,
      pendingItems,
      rejectedItems,
      syncedItems,
      lastSyncedAt,
      lastSyncMessage,
      lastSyncTone,
      storageError,
      syncVersion,
      syncNow,
      queueAction,
      dismissRejected,
      dismissSynced,
      clearSynced,
      refreshState,
    ],
  );

  return <OfflineContext.Provider value={value}>{children}</OfflineContext.Provider>;
}

const DEFAULT_OFFLINE_STATE = {
  isOnline: true,
  isSyncing: false,
  syncStatus: 'ONLINE',
  outboxItems: [],
  pendingItems: [],
  rejectedItems: [],
  syncedItems: [],
  pendingCount: 0,
  rejectedCount: 0,
  syncedCount: 0,
  hasUnsyncedItems: false,
  lastSyncedAt: null,
  lastSyncMessage: '',
  lastSyncTone: 'warning',
  storageError: '',
  syncVersion: 0,
  syncNow: async () => null,
  queueAction: async () => {
    throw new Error('Offline sync context is unavailable.');
  },
  dismissRejected: async () => {},
  dismissSynced: async () => {},
  clearSynced: async () => {},
  refreshState: async () => ({ outbox: [], synced: [] }),
};

export function useOffline() {
  const ctx = useContext(OfflineContext);
  if (!ctx) {
    return {
      ...DEFAULT_OFFLINE_STATE,
      isOnline: typeof navigator === 'undefined' ? true : navigator.onLine !== false,
      syncStatus:
        typeof navigator !== 'undefined' && navigator.onLine === false ? 'OFFLINE' : 'ONLINE',
    };
  }
  return ctx;
}
