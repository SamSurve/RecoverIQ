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
import { useT } from '../i18n';
import { formatDateTime } from '../utils/format';

const ACTION_TYPE_KEYS = {
  VISIT: 'sync.typeVisit',
  CALL: 'sync.typeCall',
  NOTE: 'sync.typeNote',
  PROMISE: 'sync.typePromise',
};

function describePayload(item, t) {
  const payload = item?.payload || {};
  if (item.type === 'VISIT') return payload.outcome || t('sync.descVisit');
  if (item.type === 'CALL') return payload.outcome || t('sync.descCall');
  if (item.type === 'NOTE') return payload.language ? t('sync.descNoteLang', { lang: payload.language }) : t('sync.typeNote');
  if (item.type === 'PROMISE') {
    return payload.promised_date ? t('sync.descPromiseDue', { date: payload.promised_date }) : t('sync.descPromise');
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
  const { t, lang } = useT();

  return (
    <>
      <section className="home-head" aria-label={t('sync.headerAria')}>
        <div>
          <h1 className="home-title">{t('sync.title')}</h1>
          <p className="home-subtitle">
            {isOnline
              ? isSyncing
                ? t('sync.subtitleSyncing')
                : t('sync.subtitleOnline')
              : t('sync.subtitleOffline')}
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
          <span>{isSyncing ? t('sync.syncing') : t('sync.syncNow')}</span>
        </button>
      </section>

      {!isOnline && (
        <OfflineBanner message={t('sync.offlineBanner')} />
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

      <section className="summary-strip" aria-label={t('sync.countsAria')}>
        <div className="summary-stat">
          <span className="summary-stat__value num">{pendingCount}</span>
          <span className="summary-stat__label">{t('sync.waiting')}</span>
        </div>
        <div className="summary-stat">
          <span className="summary-stat__value num">{rejectedCount}</span>
          <span className="summary-stat__label">{t('sync.rejected')}</span>
        </div>
        <div className="summary-stat">
          <span className="summary-stat__value num">{syncedCount}</span>
          <span className="summary-stat__label">{t('sync.synced')}</span>
        </div>
      </section>

      <div className="sync-meta-line">
        <span className="status-chip">
          {isOnline ? <WifiIcon size={12} /> : <WifiOffIcon size={12} />}
          <span>{isOnline ? t('offline.online') : t('offline.offline')}</span>
        </span>
        <span className="detail-sub num">
          {lastSyncedAt ? t('sync.lastSynced', { time: formatDateTime(lastSyncedAt, lang) }) : t('sync.notSyncedYet')}
        </span>
      </div>

      <section className="detail-section" aria-labelledby="sync-pending-heading">
        <h2 id="sync-pending-heading" className="section-heading">
          {t('sync.pendingHeading', { count: pendingCount })}
        </h2>
        {pendingCount === 0 ? (
          <p className="home-subtitle">
            {t('sync.noPending')}
          </p>
        ) : (
          <ul className="sync-list" aria-label={t('sync.pendingAria')}>
            {pendingItems.map((item) => (
              <li key={item.client_action_id} className="sync-item">
                <div className="sync-item__top">
                  <Link to={`/agent/cases/${item.case_id}`} className="sync-item__case">
                    {item.case_label}
                  </Link>
                  <span className="status-chip status-chip--warning">
                    <ClockIcon size={12} />
                    <span>{item.status === 'SYNCING' ? t('sync.syncing') : t('sync.waitingToSync')}</span>
                  </span>
                </div>
                <p className="sync-item__meta">
                  {ACTION_TYPE_KEYS[item.type] ? t(ACTION_TYPE_KEYS[item.type]) : item.type}: {describePayload(item, t)}
                </p>
                <p className="timeline-item__time num">
                  {t('sync.captured', { time: formatDateTime(item.captured_at, lang) })}
                  {item.attempts > 0 ? ` (${t('sync.retryCount', { count: item.attempts })})` : ''}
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
          {t('sync.rejectedHeading', { count: rejectedCount })}
        </h2>
        {rejectedCount === 0 ? (
          <p className="home-subtitle">{t('sync.noRejected')}</p>
        ) : (
          <ul className="sync-list" aria-label={t('sync.rejectedAria')}>
            {rejectedItems.map((item) => (
              <li key={item.client_action_id} className="sync-item sync-item--error">
                <div className="sync-item__top">
                  <Link to={`/agent/cases/${item.case_id}`} className="sync-item__case">
                    {item.case_label}
                  </Link>
                  <span className="status-chip status-chip--error">
                    <AlertIcon size={12} />
                    <span>{t('sync.rejected')}</span>
                  </span>
                </div>
                <p className="sync-item__meta">
                  {ACTION_TYPE_KEYS[item.type] ? t(ACTION_TYPE_KEYS[item.type]) : item.type}: {describePayload(item, t)}
                </p>
                <p className="sync-item__reason" role="alert">
                  {item.reject_reason || t('sync.rejectedByServer')}
                </p>
                <div className="sync-item__foot">
                  <span className="timeline-item__time num">
                    {t('sync.captured', { time: formatDateTime(item.captured_at, lang) })}
                  </span>
                  <button
                    type="button"
                    className="btn btn--quiet"
                    onClick={() => dismissRejected(item.client_action_id)}
                  >
                    <TrashIcon size={14} />
                    <span>{t('sync.dismiss')}</span>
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
            {t('sync.syncedHeading', { count: syncedCount })}
          </h2>
          {syncedCount > 0 && (
            <button type="button" className="btn btn--quiet" onClick={clearSynced}>
              {t('sync.clearHistory')}
            </button>
          )}
        </div>
        {syncedCount === 0 ? (
          <div className="empty-state">
            <h3 className="empty-state__title">{t('sync.noSyncedTitle')}</h3>
            <p className="empty-state__body">
              {t('sync.noSyncedBody')}
            </p>
            <Link to="/agent" className="btn btn--secondary">
              {t('sync.backToWorklist')}
            </Link>
          </div>
        ) : (
          <ul className="sync-list" aria-label={t('sync.syncedAria')}>
            {syncedItems.map((item) => (
              <li key={item.client_action_id} className="sync-item">
                <div className="sync-item__top">
                  <Link to={`/agent/cases/${item.case_id}`} className="sync-item__case">
                    {item.case_label}
                  </Link>
                  <span className="status-chip status-chip--success">
                    <CheckCircleIcon size={12} />
                    <span>
                      {item.duplicate_ignored ? t('sync.alreadySynced') : t('sync.synced')}
                    </span>
                  </span>
                </div>
                <p className="sync-item__meta">
                  {ACTION_TYPE_KEYS[item.type] ? t(ACTION_TYPE_KEYS[item.type]) : item.type}
                  {item.recorded_offline ? `, ${t('sync.recordedOffline')}` : ''}
                </p>
                <div className="sync-item__foot">
                  <span className="timeline-item__time num">
                    {t('sync.confirmedAt', { time: formatDateTime(item.server_time || item.synced_at, lang) })}
                  </span>
                  <button
                    type="button"
                    className="btn btn--quiet"
                    onClick={() => dismissSynced(item.client_action_id)}
                  >
                    {t('sync.dismiss')}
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
