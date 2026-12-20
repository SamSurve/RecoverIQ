import { pluralize } from '../utils/format';
import { AlertIcon } from './Icons';
import { ModalDialog } from './ModalDialog';

export function LogoutConfirmModal({ open, pendingCount, rejectedCount, onCancel, onConfirm }) {
  if (!open) return null;

  const parts = [];
  if (pendingCount > 0) {
    parts.push(`${pluralize(pendingCount, 'action')} waiting to sync`);
  }
  if (rejectedCount > 0) {
    parts.push(`${pluralize(rejectedCount, 'rejected action')} to review`);
  }
  const summaryText = parts.join(' and ');

  return (
    <ModalDialog
      open={open}
      title="Unsynced offline actions"
      description="Logging out clears the offline cache and outbox on this device for privacy."
      onClose={onCancel}
    >
      <div className="form-stack">
        <div className="notice notice--warning" role="alert">
          <span className="notice__icon">
            <AlertIcon size={16} />
          </span>
          <span>
            You have <strong className="num">{summaryText}</strong>. If you log out now, those
            local records will be permanently removed and will not sync.
          </span>
        </div>
        <div className="modal-actions">
          <button type="button" className="btn btn--secondary" onClick={onCancel}>
            Cancel
          </button>
          <button type="button" className="btn btn--danger" onClick={onConfirm}>
            Log out and clear
          </button>
        </div>
      </div>
    </ModalDialog>
  );
}
