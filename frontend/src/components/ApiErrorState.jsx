import { useT } from '../i18n';
import { AlertIcon, RefreshIcon } from './Icons';

export function ApiErrorState({ title, message, onRetry }) {
  const { t } = useT();
  return (
    <section className="empty-state" role="alert">
      <div className="notice notice--error notice--full">
        <span className="notice__icon"><AlertIcon size={16} /></span>
        <div className="notice__body">
          <strong className="empty-state__title">{title || t('common.unableToLoad')}</strong>
          <p className="empty-state__body">
            {message || t('common.defaultError')}
          </p>
        </div>
      </div>
      {typeof onRetry === 'function' && (
        <button type="button" className="btn btn--secondary" onClick={onRetry}>
          <RefreshIcon size={16} />
          <span>{t('common.retry')}</span>
        </button>
      )}
    </section>
  );
}
