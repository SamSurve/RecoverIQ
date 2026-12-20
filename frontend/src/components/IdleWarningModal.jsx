import { useAuth } from '../context/AuthContext';
import { useOffline } from '../context/OfflineContext';
import { useT } from '../i18n';
import { formatDurationSeconds } from '../utils/format';
import { AlertIcon } from './Icons';
import { ModalDialog } from './ModalDialog';

export function IdleWarningModal() {
  const { idleWarning, idleSecondsLeft, staySignedIn, logout } = useAuth();
  const { hasUnsyncedItems, pendingCount, rejectedCount } = useOffline();
  const { t } = useT();

  if (!idleWarning) return null;

  return (
    <ModalDialog
      open={idleWarning}
      title={t('idle.title')}
      description={t('idle.description')}
      onClose={staySignedIn}
    >
      <div className="form-stack">
        <div className="notice notice--warning" role="alert">
          <span className="notice__icon"><AlertIcon size={16} /></span>
          <span>
            {t('idle.bodyPrefix')}{' '}
            <strong className="num">{formatDurationSeconds(idleSecondsLeft)}</strong>
            {t('idle.bodySuffix')}
            {hasUnsyncedItems && (
              <>
                {' '}
                {t('idle.unsyncedNote', { pending: pendingCount, rejected: rejectedCount })}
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
            {t('common.logOutNow')}
          </button>
          <button type="button" className="btn" onClick={staySignedIn}>
            {t('common.staySignedIn')}
          </button>
        </div>
      </div>
    </ModalDialog>
  );
}
