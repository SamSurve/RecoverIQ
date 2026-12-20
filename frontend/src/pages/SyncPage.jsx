import { Link } from 'react-router-dom';
import { OfflineBanner } from '../components/OfflineBanner';
import {
  AlertIcon,
  CheckCircleIcon,
  ClockIcon,
  RefreshIcon,
  TrashIcon,
  WifiIcon,
  WifiOffIcon,
} from '../components/Icons';
import { useOffline } from '../context/OfflineContext';
import { formatDateTime, pluralize } from '../utils/format';

const ACTION_TYPE_LABELS = {
  VISIT: 'Visit check-in',
  CALL: 'Call log',
  NOTE: 'Borrower note',
  PROMISE: 'Promise to pay',
};

function describePayload(item) {
  const payload = item?.payload || {};
  if (item.type === 'VISIT') return payload.outcome || 'Field check-in';
  if (item.type === 'CALL') return payload.outcome || 'Call logged';
  if (item.type === 'NOTE') return payload.language ? `Note (${payload.language})` : 'Borrower note';
  if (item.type === 'PROMISE') {
    return payload.promised_date ? `Due ${payload.promised_date}` : 'Promise recorded';
  }
  return item.type;
}

export function SyncPage() {
  const {
    isOnline,
    isSyncing,
    pendingItems,
    rejectedItems,
    syncedItems,
    pendingCount,
    rejectedCount,
    syncedCount,
    lastSyncedAt,
    lastSyncMessage,
    lastSyncTone,
    storageError,
    syncNow,
    dismissRejected,
    dismissSynced,
    clearSynced,
  } = useOffline();

  return (
    <>
      <section className="home-head" aria-label="Sync header">
        <div>
          <h1 className="home-title">Sync status</h1>
          <p className="home-subtitle">
            {isOnline
              ? isSyncing
                ? 'Syncing waiting actions…'
                : 'Connected to RecoverIQ'
              : 'Working offline on saved data'}
          </p>
        </div>
        <button
          type="button"
          className="btn"
          onClick={() => syncNow({ manual: true })}
          disabled={!isOnline || isSyncing}
          aria-busy={isSyncing}
        >
          <span className={isSyncing ? 'sync-chip__spin' : undefined} aria-hidden="true">
            <RefreshIcon size={16} />
          </span>
          <span>{isSyncing ? 'Syncing…' : 'Sync now'}</span>
        </button>
      </section>

      {!isOnline && (
        <OfflineBanner message="Needs a connection to sync. Queued actions stay safe on this device until you reconnect." />
      )}

      {storageError && (
        <div className="notice notice--error" role="alert">
          <span className="notice__icon"><AlertIcon size={16} /></span>
          <span>{storageError}</span>
        </div>
      )}

      {lastSyncMessage && (
        <div
          className={`notice ${
            lastSyncTone === 'success'
              ? 'notice--success'
              : lastSyncTone === 'error'
                ? 'notice--error'
                : 'notice--warning'
          }`}
          role={lastSyncTone === 'error' ? 'alert' : 'status'}
        >
          <span className="notice__icon">
            {lastSyncTone === 'success' ? (
              <CheckCircleIcon size={16} />
            ) : lastSyncTone === 'error' ? (
              <AlertIcon size={16} />
            ) : isOnline ? (
              <AlertIcon size={16} />
            ) : (
              <WifiOffIcon size={16} />
            )}
          </span>
          <span>{lastSyncMessage}</span>
        </div>
      )}

      <section className="summary-strip" aria-label="Sync counts">
        <div className="summary-stat">
          <span className="summary-stat__value num">{pendingCount}</span>
          <span className="summary-stat__label">Waiting</span>
        </div>
        <div className="summary-stat">
          <span className="summary-stat__value num">{rejectedCount}</span>
          <span className="summary-stat__label">Rejected</span>
        </div>
        <div className="summary-stat">
          <span className="summary-stat__value num">{syncedCount}</span>
          <span className="summary-stat__label">Synced</span>
        </div>
      </section>

      <div className="sync-meta-line">
        <span className="status-chip">
          {isOnline ? <WifiIcon size={12} /> : <WifiOffIcon size={12} />}
          <span>{isOnline ? 'Online' : 'Offline'}</span>
        </span>
        <span className="detail-sub num">
          {lastSyncedAt ? `Last synced: ${formatDateTime(lastSyncedAt)}` : 'Not synced yet this session'}
        </span>
      </div>

      <section className="detail-section" aria-labelledby="sync-pending-heading">
        <h2 id="sync-pending-heading" className="section-heading">
          Pending ({pendingCount})
        </h2>
        {pendingCount === 0 ? (
          <p className="home-subtitle">
            No actions waiting to sync. Visits, calls, notes, and promises saved offline appear here.
          </p>
        ) : (
          <ul className="sync-list" aria-label="Pending sync actions">
            {pendingItems.map((item) => (
              <li key={item.client_action_id} className="sync-item">
                <div className="sync-item__top">
                  <Link to={`/agent/cases/${item.case_id}`} className="sync-item__case">
                    {item.case_label}
                  </Link>
                  <span className="status-chip status-chip--warning">
                    <ClockIcon size={12} />
                    <span>{item.status === 'SYNCING' ? 'Syncing…' : 'Waiting to sync'}</span>
                  </span>
                </div>
                <p className="sync-item__meta">
                  {ACTION_TYPE_LABELS[item.type] || item.type}: {describePayload(item)}
                </p>
                <p className="timeline-item__time num">
                  Captured {formatDateTime(item.captured_at)}
                  {item.attempts > 0 ? ` · ${pluralize(item.attempts, 'retry', 'retries')}` : ''}
                </p>
                {item.error_message && (
                  <p className="sync-item__reason" role="status">{item.error_message}</p>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="detail-section" aria-labelledby="sync-rejected-heading">
        <h2 id="sync-rejected-heading" className="section-heading">
          Rejected ({rejectedCount})
        </h2>
        {rejectedCount === 0 ? (
          <p className="home-subtitle">No rejected actions to review.</p>
        ) : (
          <ul className="sync-list" aria-label="Rejected sync actions">
            {rejectedItems.map((item) => (
              <li key={item.client_action_id} className="sync-item sync-item--error">
                <div className="sync-item__top">
                  <Link to={`/agent/cases/${item.case_id}`} className="sync-item__case">
                    {item.case_label}
                  </Link>
                  <span className="status-chip status-chip--error">
                    <AlertIcon size={12} />
                    <span>Rejected</span>
                  </span>
                </div>
                <p className="sync-item__meta">
                  {ACTION_TYPE_LABELS[item.type] || item.type}: {describePayload(item)}
                </p>
                <p className="sync-item__reason" role="alert">
                  {item.reject_reason || 'Rejected by server.'}
                </p>
                <div className="sync-item__foot">
                  <span className="timeline-item__time num">
                    Captured {formatDateTime(item.captured_at)}
                  </span>
                  <button
                    type="button"
                    className="btn btn--quiet"
                    onClick={() => dismissRejected(item.client_action_id)}
                  >
                    <TrashIcon size={14} />
                    <span>Dismiss</span>
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="detail-section" aria-labelledby="sync-done-heading">
        <div className="sync-section-head">
          <h2 id="sync-done-heading" className="section-heading">
            Synced ({syncedCount})
          </h2>
          {syncedCount > 0 && (
            <button type="button" className="btn btn--quiet" onClick={clearSynced}>
              Clear history
            </button>
          )}
        </div>
        {syncedCount === 0 ? (
          <div className="empty-state">
            <h3 className="empty-state__title">No synced items yet</h3>
            <p className="empty-state__body">
              Once the server confirms your queued actions, they stay listed here for peace of mind.
            </p>
            <Link to="/agent" className="btn btn--secondary">
              Back to worklist
            </Link>
          </div>
        ) : (
          <ul className="sync-list" aria-label="Synced actions">
            {syncedItems.map((item) => (
              <li key={item.client_action_id} className="sync-item">
                <div className="sync-item__top">
                  <Link to={`/agent/cases/${item.case_id}`} className="sync-item__case">
                    {item.case_label}
                  </Link>
                  <span className="status-chip status-chip--success">
                    <CheckCircleIcon size={12} />
                    <span>
                      {item.duplicate_ignored ? 'Already synced' : 'Synced'}
                    </span>
                  </span>
                </div>
                <p className="sync-item__meta">
                  {ACTION_TYPE_LABELS[item.type] || item.type}
                  {item.recorded_offline ? ' · Recorded offline' : ''}
                </p>
                <div className="sync-item__foot">
                  <span className="timeline-item__time num">
                    Confirmed {formatDateTime(item.server_time || item.synced_at)}
                  </span>
                  <button
                    type="button"
                    className="btn btn--quiet"
                    onClick={() => dismissSynced(item.client_action_id)}
                  >
                    Dismiss
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}
