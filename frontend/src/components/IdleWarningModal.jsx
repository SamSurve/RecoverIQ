import { useAuth } from '../context/AuthContext';
import { useOffline } from '../context/OfflineContext';
import { formatDurationSeconds } from '../utils/format';
import { AlertIcon } from './Icons';
import { ModalDialog } from './ModalDialog';

export function IdleWarningModal() {
  const { idleWarning, idleSecondsLeft, staySignedIn, logout } = useAuth();
  const { hasUnsyncedItems, pendingCount, rejectedCount } = useOffline();

  if (!idleWarning) return null;

  return (
    <ModalDialog
      open={idleWarning}
      title="Session expiring soon"
      description="For security, inactive sessions automatically sign out after 15 minutes."
      onClose={staySignedIn}
    >
      <div className="form-stack">
        <div className="notice notice--warning" role="alert">
          <span className="notice__icon"><AlertIcon size={16} /></span>
          <span>
            You will be signed out in{' '}
            <strong className="num">{formatDurationSeconds(idleSecondsLeft)}</strong>.
            {hasUnsyncedItems && (
              <>
                {' '}Auto-logout will clear {pendingCount} waiting and {rejectedCount} rejected
                offline actions on this device.
              </>
            )}
          </span>
        </div>
        <div className="modal-actions">
          <button
            type="button"
            className="btn btn--secondary"
            onClick={() => logout('')}
          >
            Log out now
          </button>
          <button type="button" className="btn" onClick={staySignedIn}>
            Stay signed in
          </button>
        </div>
      </div>
    </ModalDialog>
  );
}
