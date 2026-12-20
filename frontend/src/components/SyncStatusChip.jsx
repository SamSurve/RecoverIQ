import { Link } from 'react-router-dom';
import { useOffline } from '../context/OfflineContext';
import { useT } from '../i18n';
import { AlertIcon, CheckCircleIcon, ClockIcon, RefreshIcon, WifiOffIcon } from './Icons';

export function SyncStatusChip() {
  const { isOnline, isSyncing, pendingCount, rejectedCount } = useOffline();
  const { t } = useT();

  let toneClass = 'sync-chip--online';
  let Icon = CheckCircleIcon;
  let label = t('offline.online');
  let ariaLabel = t('offline.ariaOnline');

  if (isSyncing) {
    toneClass = 'sync-chip--syncing';
    Icon = RefreshIcon;
    label = pendingCount > 0 ? t('offline.syncingCount', { count: pendingCount }) : t('offline.syncing');
    ariaLabel = t('offline.ariaSyncing', { count: pendingCount });
  } else if (!isOnline) {
    toneClass = 'sync-chip--offline';
    Icon = WifiOffIcon;
    label = pendingCount > 0 ? t('offline.offlineCount', { count: pendingCount }) : t('offline.offline');
    ariaLabel =
      pendingCount > 0
        ? t('offline.ariaOfflineCount', { count: pendingCount })
        : t('offline.ariaOffline');
  } else if (rejectedCount > 0) {
    toneClass = 'sync-chip--error';
    Icon = AlertIcon;
    label = t('offline.rejectedCount', { count: rejectedCount });
    ariaLabel = t('offline.ariaRejected', { count: rejectedCount });
  } else if (pendingCount > 0) {
    toneClass = 'sync-chip--waiting';
    Icon = ClockIcon;
    label = t('offline.waitingCount', { count: pendingCount });
    ariaLabel = t('offline.ariaWaiting', { count: pendingCount });
  }

  return (
    <Link to="/agent/sync" className={`sync-chip ${toneClass}`} aria-label={ariaLabel}>
      <span className={isSyncing ? 'sync-chip__spin' : undefined} aria-hidden="true">
        <Icon size={14} />
      </span>
      <span className="num">{label}</span>
    </Link>
  );
}
