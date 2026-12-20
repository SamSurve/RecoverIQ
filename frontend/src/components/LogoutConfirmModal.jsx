import { useT } from '../i18n';
import { AlertIcon } from './Icons';
import { ModalDialog } from './ModalDialog';

export function LogoutConfirmModal({ open, pendingCount, rejectedCount, onCancel, onConfirm }) {
  const { t, lang } = useT();
  if (!open) return null;

  const parts = [];
  if (pendingCount > 0) {
    parts.push(t('logout.waitingPart', { countLabel: t('common.actionCount', { count: pendingCount }) }));
  }
  if (rejectedCount > 0) {
    parts.push(t('logout.rejectedPart', { countLabel: t('common.rejectedActionCount', { count: rejectedCount }) }));
  }
  const joiner = lang === 'hi' ? ' और ' : lang === 'mr' ? ' आणि ' : ' and ';
  const summaryText = parts.join(joiner);

  return (
    <ModalDialog
      open={open}
      title={t('logout.title')}
      description={t('logout.description')}
      onClose={onCancel}
    >
      <div className="form-stack">
        <div className="notice notice--warning" role="alert">
          <span className="notice__icon">
            <AlertIcon size={16} />
          </span>
          <span>{t('logout.body', { summary: summaryText })}</span>
        </div>
        <div className="modal-actions">
          <button type="button" className="btn btn--secondary" onClick={onCancel}>
            {t('common.cancel')}
          </button>
          <button type="button" className="btn btn--danger" onClick={onConfirm}>
            {t('logout.confirm')}
          </button>
        </div>
      </div>
    </ModalDialog>
  );
}
