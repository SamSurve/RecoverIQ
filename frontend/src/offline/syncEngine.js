import {
  confirmAndMoveToSyncLog,
  listOutboxItems,
  updateOutboxItem,
} from './idb';

export const BACKOFF_DELAYS_MS = [2000, 5000, 10000, 30000, 60000];
export const SYNC_BATCH_LIMIT = 50;

export function computeNextRetryDelay(attempts) {
  const index = Math.min(Math.max(0, Number(attempts || 1) - 1), BACKOFF_DELAYS_MS.length - 1);
  return BACKOFF_DELAYS_MS[index];
}

export async function syncPendingBatch({
  token,
  ownerUserId,
  apiSyncBatch,
  onUnauthorized,
  nowFn = () => new Date(),
}) {
  let applied = 0;
  let duplicateIgnored = 0;
  let rejected = 0;
  const affectedCaseIds = new Set();

  for (let round = 0; round < 20; round += 1) {
    const allItems = await listOutboxItems(ownerUserId);
    const pending = allItems.filter((item) => item.status === 'PENDING' || item.status === 'SYNCING');
    if (pending.length === 0) {
      return {
        applied,
        duplicateIgnored,
        rejected,
        affectedCaseIds: Array.from(affectedCaseIds),
        remainingPending: 0,
        pausedForAuth: false,
        networkFailed: false,
        nextRetryMs: null,
      };
    }

    const batch = pending.slice(0, SYNC_BATCH_LIMIT);
    const attemptIso = nowFn().toISOString();

    for (const item of batch) {
      await updateOutboxItem(item.client_action_id, {
        status: 'SYNCING',
        last_attempt_at: attemptIso,
      });
    }

    const wireActions = batch.map((item) => ({
      client_action_id: item.client_action_id,
      type: item.type,
      case_id: Number(item.case_id),
      payload: item.payload,
      captured_at: item.captured_at,
    }));

    let response;
    try {
      response = await apiSyncBatch(token, wireActions);
    } catch (err) {
      const isAuthFailure = err?.status === 401;
      let maxAttempts = 1;
      for (const item of batch) {
        const nextAttempts = isAuthFailure ? Number(item.attempts || 0) : Number(item.attempts || 0) + 1;
        if (nextAttempts > maxAttempts) maxAttempts = nextAttempts;
        const retryMs = isAuthFailure ? null : computeNextRetryDelay(nextAttempts);
        await updateOutboxItem(item.client_action_id, {
          status: 'PENDING',
          attempts: nextAttempts,
          error_message: isAuthFailure
            ? 'Session expired. Sign in again to sync.'
            : err?.message || 'Unable to reach server. Will retry automatically.',
          next_retry_at: retryMs ? new Date(nowFn().getTime() + retryMs).toISOString() : null,
        });
      }

      if (isAuthFailure && typeof onUnauthorized === 'function') {
        onUnauthorized();
      }

      return {
        applied,
        duplicateIgnored,
        rejected,
        affectedCaseIds: Array.from(affectedCaseIds),
        remainingPending: pending.length,
        pausedForAuth: isAuthFailure,
        networkFailed: !isAuthFailure,
        nextRetryMs: isAuthFailure ? null : computeNextRetryDelay(maxAttempts),
      };
    }

    const resultMap = new Map(
      (response?.results || []).map((entry) => [String(entry.client_action_id).toLowerCase(), entry]),
    );
    const syncedAt = nowFn().toISOString();

    for (const item of batch) {
      const res = resultMap.get(String(item.client_action_id).toLowerCase());
      if (!res) {
        // Defensive: never drop an item without an explicit server confirmation.
        const nextAttempts = Number(item.attempts || 0) + 1;
        await updateOutboxItem(item.client_action_id, {
          status: 'PENDING',
          attempts: nextAttempts,
          error_message: 'Server did not confirm this item. Retrying.',
          next_retry_at: new Date(nowFn().getTime() + computeNextRetryDelay(nextAttempts)).toISOString(),
        });
        continue;
      }

      if (res.status === 'APPLIED' || res.status === 'DUPLICATE_IGNORED') {
        await confirmAndMoveToSyncLog(item, {
          client_action_id: item.client_action_id,
          owner_user_id: Number(ownerUserId),
          type: item.type,
          case_id: Number(item.case_id),
          case_label: item.case_label,
          status: 'SYNCED',
          duplicate_ignored: res.status === 'DUPLICATE_IGNORED',
          entity_id: res.entity_id ?? null,
          case_status: res.case_status ?? null,
          captured_at: item.captured_at,
          server_time: res.server_time || syncedAt,
          synced_at: syncedAt,
          recorded_offline: Boolean(res.recorded_offline),
        });
        affectedCaseIds.add(Number(item.case_id));
        if (res.status === 'APPLIED') {
          applied += 1;
        } else {
          duplicateIgnored += 1;
        }
      } else {
        await updateOutboxItem(item.client_action_id, {
          status: 'REJECTED',
          reject_reason: res.reason || 'Rejected by server.',
          error_message: null,
          next_retry_at: null,
        });
        rejected += 1;
      }
    }

    if (pending.length <= SYNC_BATCH_LIMIT) break;
  }

  const remaining = (await listOutboxItems(ownerUserId)).filter(
    (item) => item.status === 'PENDING' || item.status === 'SYNCING',
  ).length;

  return {
    applied,
    duplicateIgnored,
    rejected,
    affectedCaseIds: Array.from(affectedCaseIds),
    remainingPending: remaining,
    pausedForAuth: false,
    networkFailed: false,
    nextRetryMs: null,
  };
}
