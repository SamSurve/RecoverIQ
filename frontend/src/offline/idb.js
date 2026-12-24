import { sanitizeCaseBundle, sanitizeWorklistItem, stripSensitiveKeys } from './privacy';

const DB_NAME = 'recoveriq-offline-v1';
const DB_VERSION = 2;

const STORE_WORKLIST = 'worklist';
const STORE_CASES = 'cases';
const STORE_OUTBOX = 'outbox';
const STORE_SYNC_LOG = 'sync_log';
const STORE_META = 'meta';
const ALL_STORES = [STORE_WORKLIST, STORE_CASES, STORE_OUTBOX, STORE_SYNC_LOG, STORE_META];

let dbPromise = null;
let memorySyncSession = null;

export function isIndexedDbAvailable() {
  return typeof globalThis !== 'undefined' && typeof globalThis.indexedDB !== 'undefined' && globalThis.indexedDB !== null;
}

function openDatabase() {
  if (!isIndexedDbAvailable()) {
    return Promise.reject(new Error('IndexedDB is not available in this browser.'));
  }
  if (dbPromise) return dbPromise;

  dbPromise = new Promise((resolve, reject) => {
    const request = globalThis.indexedDB.open(DB_NAME, DB_VERSION);

    request.onupgradeneeded = () => {
      const db = request.result;
      if (!db.objectStoreNames.contains(STORE_WORKLIST)) {
        db.createObjectStore(STORE_WORKLIST, { keyPath: 'owner_user_id' });
      }
      if (!db.objectStoreNames.contains(STORE_CASES)) {
        const cases = db.createObjectStore(STORE_CASES, { keyPath: 'key' });
        cases.createIndex('owner_user_id', 'owner_user_id', { unique: false });
      }
      if (!db.objectStoreNames.contains(STORE_OUTBOX)) {
        const outbox = db.createObjectStore(STORE_OUTBOX, { keyPath: 'client_action_id' });
        outbox.createIndex('owner_user_id', 'owner_user_id', { unique: false });
        outbox.createIndex('status', 'status', { unique: false });
      }
      if (!db.objectStoreNames.contains(STORE_SYNC_LOG)) {
        const log = db.createObjectStore(STORE_SYNC_LOG, { keyPath: 'client_action_id' });
        log.createIndex('owner_user_id', 'owner_user_id', { unique: false });
      }
      if (!db.objectStoreNames.contains(STORE_META)) {
        db.createObjectStore(STORE_META, { keyPath: 'key' });
      }
    };

    request.onsuccess = () => {
      const db = request.result;
      db.onversionchange = () => {
        db.close();
        dbPromise = null;
      };
      resolve(db);
    };

    request.onerror = () => {
      dbPromise = null;
      reject(request.error || new Error('Could not open offline storage.'));
    };
  });

  return dbPromise;
}

export function resetIndexedDbConnectionForTests() {
  dbPromise = null;
}

function runTx(storeNames, mode, executor) {
  return openDatabase().then(
    (db) =>
      new Promise((resolve, reject) => {
        const tx = db.transaction(storeNames, mode);
        let settled = false;
        let resultValue;

        const finish = (fn, val) => {
          if (settled) return;
          settled = true;
          fn(val);
        };

        tx.oncomplete = () => finish(resolve, resultValue);
        tx.onerror = () => finish(reject, tx.error || new Error('Offline storage write failed.'));
        tx.onabort = () => finish(reject, tx.error || new Error('Offline storage transaction aborted.'));

        try {
          const maybeResult = executor(tx, (val) => {
            resultValue = val;
          });
          if (maybeResult && typeof maybeResult.then === 'function') {
            maybeResult.catch((err) => finish(reject, err));
          }
        } catch (err) {
          finish(reject, err);
        }
      }),
  );
}

function reqToValue(request) {
  return new Promise((resolve, reject) => {
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error || new Error('Offline storage read failed.'));
  });
}

export async function clearAllOfflineData() {
  memorySyncSession = null;
  if (!isIndexedDbAvailable()) return;
  await runTx(ALL_STORES, 'readwrite', (tx) => {
    ALL_STORES.forEach((name) => {
      tx.objectStore(name).clear();
    });
  });
}

function hasSubtleCrypto() {
  return (
    typeof globalThis !== 'undefined' &&
    typeof globalThis.crypto?.subtle?.generateKey === 'function' &&
    typeof globalThis.crypto?.subtle?.encrypt === 'function' &&
    typeof globalThis.crypto?.subtle?.decrypt === 'function'
  );
}

export async function clearEncryptedSyncToken() {
  memorySyncSession = null;
  if (!isIndexedDbAvailable()) return;
  await runTx([STORE_META], 'readwrite', (tx) => {
    tx.objectStore(STORE_META).delete('sync_token');
    tx.objectStore(STORE_META).delete('sync_key');
  });
}

export async function saveEncryptedSyncToken(ownerUserId, syncToken, expiresInSeconds) {
  const numericOwner = Number(ownerUserId);
  if (!syncToken || !Number.isFinite(numericOwner)) {
    await clearEncryptedSyncToken();
    return;
  }
  const expiresAt = Date.now() + Math.max(60, Number(expiresInSeconds || 8 * 3600)) * 1000;
  memorySyncSession = { owner_user_id: numericOwner, token: syncToken, expires_at: expiresAt };

  // Never store a plaintext sync token in IndexedDB, sessionStorage, or localStorage.
  if (!isIndexedDbAvailable() || !hasSubtleCrypto()) return;
  try {
    const key = await globalThis.crypto.subtle.generateKey(
      { name: 'AES-GCM', length: 256 },
      false, // non-extractable CryptoKey
      ['encrypt', 'decrypt'],
    );
    const iv = globalThis.crypto.getRandomValues(new Uint8Array(12));
    const encoded = new TextEncoder().encode(syncToken);
    const ciphertext = await globalThis.crypto.subtle.encrypt({ name: 'AES-GCM', iv }, key, encoded);

    await runTx([STORE_META], 'readwrite', (tx) => {
      const store = tx.objectStore(STORE_META);
      store.put({ key: 'sync_key', owner_user_id: numericOwner, crypto_key: key });
      store.put({
        key: 'sync_token',
        owner_user_id: numericOwner,
        iv,
        ciphertext,
        expires_at: expiresAt,
      });
    });
  } catch {
    // Fall back safely to memory-only sync token if Web Crypto fails.
  }
}

export async function readDecryptedSyncToken(ownerUserId) {
  const numericOwner = Number(ownerUserId);
  const now = Date.now();

  if (memorySyncSession) {
    if (memorySyncSession.owner_user_id === numericOwner && memorySyncSession.expires_at > now) {
      return memorySyncSession.token;
    }
    if (memorySyncSession.owner_user_id !== numericOwner || memorySyncSession.expires_at <= now) {
      memorySyncSession = null;
    }
  }

  if (!isIndexedDbAvailable() || !hasSubtleCrypto()) return null;
  try {
    const db = await openDatabase();
    const tx = db.transaction([STORE_META], 'readonly');
    const store = tx.objectStore(STORE_META);
    const [keyRec, tokRec] = await Promise.all([
      reqToValue(store.get('sync_key')),
      reqToValue(store.get('sync_token')),
    ]);
    if (!keyRec?.crypto_key || !tokRec?.ciphertext || !tokRec?.iv) return null;
    if (Number(tokRec.owner_user_id) !== numericOwner || Number(keyRec.owner_user_id) !== numericOwner) {
      return null;
    }
    if (Number(tokRec.expires_at || 0) <= now) {
      await clearEncryptedSyncToken();
      return null;
    }
    const plainBuf = await globalThis.crypto.subtle.decrypt(
      { name: 'AES-GCM', iv: tokRec.iv },
      keyRec.crypto_key,
      tokRec.ciphertext,
    );
    const token = new TextDecoder().decode(plainBuf);
    memorySyncSession = { owner_user_id: numericOwner, token, expires_at: Number(tokRec.expires_at) };
    return token;
  } catch {
    return null;
  }
}

export async function clearCaseCachesOnly() {
  if (!isIndexedDbAvailable()) return;
  await runTx([STORE_WORKLIST, STORE_CASES, STORE_META], 'readwrite', (tx) => {
    tx.objectStore(STORE_WORKLIST).clear();
    tx.objectStore(STORE_CASES).clear();
    const metaStore = tx.objectStore(STORE_META);
    const req = metaStore.getAll();
    req.onsuccess = () => {
      (req.result || []).forEach((row) => {
        if (typeof row?.key === 'string' && row.key.startsWith('route_plan:')) {
          metaStore.delete(row.key);
        }
      });
    };
  });
}

export async function saveRoutePlanCache(ownerUserId, plan, savedAt) {
  if (!isIndexedDbAvailable() || !plan) return null;
  const numericOwner = Number(ownerUserId);
  const record = {
    key: `route_plan:${numericOwner}`,
    owner_user_id: numericOwner,
    saved_at: savedAt || new Date().toISOString(),
    plan: stripSensitiveKeys(plan),
  };
  await runTx([STORE_META], 'readwrite', (tx) => {
    tx.objectStore(STORE_META).put(record);
  });
  return record;
}

export async function getRoutePlanCache(ownerUserId) {
  if (!isIndexedDbAvailable()) return null;
  const numericOwner = Number(ownerUserId);
  const db = await openDatabase();
  const tx = db.transaction([STORE_META], 'readonly');
  const value = await reqToValue(tx.objectStore(STORE_META).get(`route_plan:${numericOwner}`));
  return value || null;
}

export async function ensureOwnerOrClear(ownerUserId) {
  if (!isIndexedDbAvailable()) return;
  const numericOwner = Number(ownerUserId);
  let foreignFound = false;

  await runTx(ALL_STORES, 'readonly', (tx) => {
    ALL_STORES.forEach((storeName) => {
      const req = tx.objectStore(storeName).getAll();
      req.onsuccess = () => {
        const rows = req.result || [];
        if (
          rows.some(
            (row) => row?.owner_user_id !== undefined && Number(row.owner_user_id) !== numericOwner,
          )
        ) {
          foreignFound = true;
        }
      };
    });
  });

  if (foreignFound) {
    await clearAllOfflineData();
  }
}

export async function saveWorklistCache(ownerUserId, { summary = null, items = [], savedAt } = {}) {
  if (!isIndexedDbAvailable()) return null;
  const record = {
    owner_user_id: Number(ownerUserId),
    saved_at: savedAt || new Date().toISOString(),
    summary: summary ? stripSensitiveKeys(summary) : null,
    items: Array.isArray(items) ? items.map((item) => sanitizeWorklistItem(item)) : [],
  };
  await runTx([STORE_WORKLIST], 'readwrite', (tx) => {
    tx.objectStore(STORE_WORKLIST).put(record);
  });
  return record;
}

export async function getWorklistCache(ownerUserId) {
  if (!isIndexedDbAvailable()) return null;
  const db = await openDatabase();
  const tx = db.transaction([STORE_WORKLIST], 'readonly');
  const value = await reqToValue(tx.objectStore(STORE_WORKLIST).get(Number(ownerUserId)));
  return value || null;
}

export async function saveCaseCache(ownerUserId, caseId, bundle, savedAt) {
  if (!isIndexedDbAvailable()) return null;
  const numericOwner = Number(ownerUserId);
  const numericCase = Number(caseId);
  const sanitized = sanitizeCaseBundle(numericOwner, bundle);
  const record = {
    key: `${numericOwner}:${numericCase}`,
    owner_user_id: numericOwner,
    case_id: numericCase,
    saved_at: savedAt || new Date().toISOString(),
    ...sanitized,
  };
  await runTx([STORE_CASES], 'readwrite', (tx) => {
    tx.objectStore(STORE_CASES).put(record);
  });
  return record;
}

export async function getCaseCache(ownerUserId, caseId) {
  if (!isIndexedDbAvailable()) return null;
  const db = await openDatabase();
  const tx = db.transaction([STORE_CASES], 'readonly');
  const value = await reqToValue(
    tx.objectStore(STORE_CASES).get(`${Number(ownerUserId)}:${Number(caseId)}`),
  );
  return value || null;
}

export async function addOutboxItem(item) {
  const cleanItem = {
    ...item,
    owner_user_id: Number(item.owner_user_id),
    case_id: Number(item.case_id),
    payload: stripSensitiveKeys(item.payload || {}),
    status: item.status || 'PENDING',
    attempts: Number(item.attempts || 0),
    last_attempt_at: item.last_attempt_at || null,
    next_retry_at: item.next_retry_at || null,
    error_message: item.error_message || null,
    reject_reason: item.reject_reason || null,
  };
  await runTx([STORE_OUTBOX], 'readwrite', (tx) => {
    tx.objectStore(STORE_OUTBOX).put(cleanItem);
  });
  return cleanItem;
}

export async function updateOutboxItem(clientActionId, patch) {
  await runTx([STORE_OUTBOX], 'readwrite', (tx, setResult) => {
    const store = tx.objectStore(STORE_OUTBOX);
    const req = store.get(clientActionId);
    req.onsuccess = () => {
      if (!req.result) {
        setResult(null);
        return;
      }
      const next = { ...req.result, ...patch };
      store.put(next);
      setResult(next);
    };
  });
}

export async function removeOutboxItem(clientActionId) {
  await runTx([STORE_OUTBOX], 'readwrite', (tx) => {
    tx.objectStore(STORE_OUTBOX).delete(clientActionId);
  });
}

export async function confirmAndMoveToSyncLog(outboxItem, logEntry) {
  // Single readwrite transaction so confirmation is recorded before pending item is deleted.
  await runTx([STORE_OUTBOX, STORE_SYNC_LOG], 'readwrite', (tx) => {
    tx.objectStore(STORE_SYNC_LOG).put(stripSensitiveKeys(logEntry));
    tx.objectStore(STORE_OUTBOX).delete(outboxItem.client_action_id);
  });
}

export async function listOutboxItems(ownerUserId) {
  if (!isIndexedDbAvailable()) return [];
  const db = await openDatabase();
  const tx = db.transaction([STORE_OUTBOX], 'readonly');
  const all = await reqToValue(tx.objectStore(STORE_OUTBOX).getAll());
  const numericOwner = Number(ownerUserId);
  return (all || [])
    .filter((item) => Number(item?.owner_user_id) === numericOwner)
    .sort((a, b) => String(a.captured_at || '').localeCompare(String(b.captured_at || '')));
}

export async function listSyncLog(ownerUserId) {
  if (!isIndexedDbAvailable()) return [];
  const db = await openDatabase();
  const tx = db.transaction([STORE_SYNC_LOG], 'readonly');
  const all = await reqToValue(tx.objectStore(STORE_SYNC_LOG).getAll());
  const numericOwner = Number(ownerUserId);
  return (all || [])
    .filter((item) => Number(item?.owner_user_id) === numericOwner)
    .sort((a, b) => String(b.synced_at || b.server_time || '').localeCompare(String(a.synced_at || a.server_time || '')));
}

export async function removeSyncLogEntry(clientActionId) {
  await runTx([STORE_SYNC_LOG], 'readwrite', (tx) => {
    tx.objectStore(STORE_SYNC_LOG).delete(clientActionId);
  });
}

export async function clearSyncLog(ownerUserId) {
  if (!isIndexedDbAvailable()) return;
  const numericOwner = Number(ownerUserId);
  await runTx([STORE_SYNC_LOG], 'readwrite', (tx) => {
    const store = tx.objectStore(STORE_SYNC_LOG);
    const req = store.getAll();
    req.onsuccess = () => {
      (req.result || []).forEach((row) => {
        if (Number(row?.owner_user_id) === numericOwner) {
          store.delete(row.client_action_id);
        }
      });
    };
  });
}
