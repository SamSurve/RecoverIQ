import { Link } from 'react-router-dom';
import { useOffline } from '../context/OfflineContext';
import { AlertIcon, CheckCircleIcon, ClockIcon, RefreshIcon, WifiOffIcon } from './Icons';

export function SyncStatusChip() {
  const { isOnline, isSyncing, pendingCount, rejectedCount } = useOffline();

  let toneClass = 'sync-chip--online';
  let Icon = CheckCircleIcon;
  let label = 'Online';
  let ariaLabel = 'Connection status: Online. Open sync screen.';

  if (isSyncing) {
    toneClass = 'sync-chip--syncing';
    Icon = RefreshIcon;
    label = pendingCount > 0 ? `Syncing (${pendingCount})` : 'Syncing…';
    ariaLabel = `Syncing ${pendingCount} waiting actions. Open sync screen.`;
  } else if (!isOnline) {
    toneClass = 'sync-chip--offline';
    Icon = WifiOffIcon;
    label = pendingCount > 0 ? `Offline · ${pendingCount}` : 'Offline';
    ariaLabel =
      pendingCount > 0
        ? `Offline with ${pendingCount} waiting actions. Open sync screen.`
        : 'Offline. Open sync screen.';
  } else if (rejectedCount > 0) {
    toneClass = 'sync-chip--error';
    Icon = AlertIcon;
    label = `${rejectedCount} rejected`;
    ariaLabel = `${rejectedCount} actions rejected. Open sync screen to review.`;
  } else if (pendingCount > 0) {
    toneClass = 'sync-chip--waiting';
    Icon = ClockIcon;
    label = `${pendingCount} waiting`;
    ariaLabel = `${pendingCount} actions waiting to sync. Open sync screen.`;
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
